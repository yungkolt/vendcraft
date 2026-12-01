"""Orders: propose, read, follow live, approve / reject / cancel.

Guardrails enforced here (see auth.py for the role rules):

* The caller never chooses an order's origin. Agents' orders are recorded as
  ``agent`` with their client name; revert orders come only from the Undo
  and rollback flows (Phase 6, Phase 10), never from this endpoint.
* Approving requires the Approver role, and nobody approves their own order,
  except revert orders (ADR 0004).
* Agents can cancel only orders they created.
"""

import json
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from vendcraft_api.auth import Action, Principal, require
from vendcraft_api.config import Settings, get_settings
from vendcraft_api.db import get_session, get_sessionmaker
from vendcraft_api.domain.states import (
    TERMINAL_ORDER_STATES,
    OrderOrigin,
    OrderState,
)
from vendcraft_api.models import Finding, Order, OrderEvent, ProductVersion, Tenant
from vendcraft_api.schemas import Decision, OrderCreate, OrderEventOut, OrderOut, Rejection
from vendcraft_api.services.orders import (
    IdempotencyConflictError,
    NewOrder,
    create_order,
    order_history,
    transition_order,
)

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])

SessionFactory = Callable[[], AbstractContextManager[Session]]


def get_session_factory() -> SessionFactory:
    """Sessions for long-lived responses (streams) that outlive the request's own session."""
    return get_sessionmaker()


def _get_order(session: Session, order_id: uuid.UUID) -> Order:
    order = session.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found")
    return order


def _resolve_version(session: Session, product_id: str, version: str | None) -> ProductVersion:
    query = select(ProductVersion).where(ProductVersion.product_id == product_id)
    if version is not None:
        query = query.where(ProductVersion.version == version)
    found = session.scalars(query.order_by(ProductVersion.created_at.desc())).first()
    if found is None:
        what = f"{product_id}@{version}" if version else product_id
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"unknown product '{what}'")
    return found


def _check_inputs(manifest: dict[str, Any], inputs: dict[str, Any]) -> None:
    """Reject inputs the manifest doesn't declare, and missing required inputs.

    Full type validation against the manifest's JSON Schema arrives with the
    catalog (Phase 5).
    """
    declared = {i["name"]: i for i in manifest.get("inputs", []) if "name" in i}
    unknown = sorted(set(inputs) - set(declared))
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"inputs not declared by this product: {', '.join(unknown)}",
        )
    missing = sorted(
        name
        for name, spec in declared.items()
        if "default" not in spec and not spec.get("optional", False) and name not in inputs
    )
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"missing required inputs: {', '.join(missing)}"
        )


# ---- propose and read -------------------------------------------------------------


@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Propose an order",
    description=(
        "Creates the order and submits it for planning. Send an `Idempotency-Key` header "
        "to make retries safe: the same key and body return the original order (200)."
    ),
    responses={200: {"description": "Idempotent retry: the original order"}},
)
def propose_order(
    body: OrderCreate,
    principal: Principal = require(Action.CREATE_ORDER),
    session: Session = Depends(get_session),
    idempotency_key: str | None = Header(default=None, max_length=200),
) -> Any:
    if session.get(Tenant, body.tenant_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unknown tenant")
    if body.finding_id is not None:
        finding = session.get(Finding, body.finding_id)
        if finding is None or finding.tenant_id != body.tenant_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "finding not found in this tenant"
            )
    version = _resolve_version(session, body.product_id, body.version)
    _check_inputs(version.manifest, body.inputs)

    origin = OrderOrigin.AGENT if principal.is_agent else OrderOrigin.OPERATOR
    try:
        order, created = create_order(
            session,
            NewOrder(
                product_version_id=version.id,
                tenant_id=body.tenant_id,
                origin=origin,
                created_by=principal.id,
                origin_client=principal.client if principal.is_agent else None,
                inputs=body.inputs,
                subscription_id=body.subscription_id,
                finding_id=body.finding_id,
                expires_at=body.expires_at,
                idempotency_key=idempotency_key,
            ),
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None

    if created:
        # Submitted for planning. The worker picks it up from here (Phase 6).
        transition_order(
            session, order.id, OrderState.PLANNING, actor=principal.id, message="submitted"
        )
        session.commit()
        session.refresh(order)
        return order

    session.rollback()
    return JSONResponse(OrderOut.model_validate(order).model_dump(mode="json"), status_code=200)


@router.get("", response_model=list[OrderOut], summary="List orders")
def list_orders(
    tenant_id: uuid.UUID | None = None,
    state: list[OrderState] | None = Query(default=None),
    origin: OrderOrigin | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> list[Order]:
    query = select(Order)
    if tenant_id is not None:
        query = query.where(Order.tenant_id == tenant_id)
    if state:
        query = query.where(Order.state.in_([s.value for s in state]))
    if origin is not None:
        query = query.where(Order.origin == origin.value)
    query = query.order_by(Order.created_at.desc(), Order.id).limit(limit).offset(offset)
    return list(session.scalars(query).unique())


@router.get("/{order_id}", response_model=OrderOut, summary="Get an order")
def get_order(
    order_id: uuid.UUID,
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> Order:
    return _get_order(session, order_id)


@router.get("/{order_id}/events", response_model=list[OrderEventOut], summary="Order history")
def get_order_events(
    order_id: uuid.UUID,
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> list[OrderEvent]:
    _get_order(session, order_id)
    return order_history(session, order_id)


# ---- live stream (Server-Sent Events) --------------------------------------------


def _sse(event: OrderEvent) -> str:
    data = OrderEventOut.model_validate(event).model_dump(mode="json")
    return f"id: {event.id}\nevent: order_event\ndata: {json.dumps(data)}\n\n"


def stream_events(
    factory: SessionFactory,
    order_id: uuid.UUID,
    after_id: int,
    poll_seconds: float,
    max_seconds: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[str]:
    """Yield events newer than ``after_id`` until the order is terminal or time runs out.

    Polling keeps this simple and works through any proxy; Postgres
    LISTEN/NOTIFY can replace it if event volume grows.
    """
    deadline = clock() + max_seconds
    last_id = after_id
    yield "retry: 3000\n\n"
    while True:
        with factory() as session:
            events = list(
                session.scalars(
                    select(OrderEvent)
                    .where(OrderEvent.order_id == order_id, OrderEvent.id > last_id)
                    .order_by(OrderEvent.id)
                )
            )
            state = session.scalars(select(Order.state).where(Order.id == order_id)).first()
        for event in events:
            last_id = event.id
            yield _sse(event)
        if state is None or OrderState(state) in TERMINAL_ORDER_STATES:
            yield "event: end\ndata: {}\n\n"
            return
        if clock() >= deadline:
            return  # the client reconnects with Last-Event-ID
        yield ": keep-alive\n\n"
        sleep(poll_seconds)


@router.get(
    "/{order_id}/events/stream",
    summary="Follow an order live (Server-Sent Events)",
    description=(
        "Streams `order_event` messages as the order changes and ends with an `end` "
        "event when it reaches a terminal state. Reconnect with `Last-Event-ID` to resume."
    ),
    response_class=StreamingResponse,
)
def stream_order_events(
    order_id: uuid.UUID,
    request: Request,
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
    factory: SessionFactory = Depends(get_session_factory),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    _get_order(session, order_id)
    raw_last = request.headers.get("last-event-id", "0")
    after_id = int(raw_last) if raw_last.isdigit() else 0
    return StreamingResponse(
        stream_events(
            factory,
            order_id,
            after_id,
            settings.event_stream_poll_seconds,
            settings.event_stream_max_seconds,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---- decisions --------------------------------------------------------------------


@router.post("/{order_id}/approve", response_model=OrderOut, summary="Approve an order")
def approve_order(
    order_id: uuid.UUID,
    body: Decision,
    principal: Principal = require(Action.DECIDE_ORDER),
    session: Session = Depends(get_session),
) -> Order:
    order = _get_order(session, order_id)
    is_revert = order.origin in (OrderOrigin.REVERT.value, OrderOrigin.AUTO_ROLLBACK.value)
    if order.created_by == principal.id and not is_revert:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "you can't approve your own order (two-person rule)"
        )
    transition_order(
        session,
        order_id,
        OrderState.APPLYING,
        actor=principal.id,
        message=body.reason or "approved",
        payload={"decision": "approved"},
    )
    session.commit()
    session.refresh(order)
    return order


@router.post("/{order_id}/reject", response_model=OrderOut, summary="Reject an order")
def reject_order(
    order_id: uuid.UUID,
    body: Rejection,
    principal: Principal = require(Action.DECIDE_ORDER),
    session: Session = Depends(get_session),
) -> Order:
    order = _get_order(session, order_id)
    transition_order(
        session,
        order_id,
        OrderState.REJECTED,
        actor=principal.id,
        message=body.reason,
        payload={"decision": "rejected"},
    )
    session.commit()
    session.refresh(order)
    return order


@router.post("/{order_id}/cancel", response_model=OrderOut, summary="Cancel an order")
def cancel_order(
    order_id: uuid.UUID,
    body: Decision,
    principal: Principal = require(Action.CANCEL_ORDER),
    session: Session = Depends(get_session),
) -> Order:
    order = _get_order(session, order_id)
    if principal.is_agent and order.created_by != principal.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "agents can only cancel their own orders")
    transition_order(
        session, order_id, OrderState.CANCELLED, actor=principal.id, message=body.reason
    )
    session.commit()
    session.refresh(order)
    return order
