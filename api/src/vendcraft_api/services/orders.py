"""Order lifecycle operations.

Every state change goes through :func:`transition_order`, which locks the
order row, checks the transition against the state machine, and appends an
``OrderEvent`` in the same transaction. There is no other supported way to
change ``Order.state``.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from vendcraft_api.domain.states import OrderOrigin, OrderState, check_order_transition
from vendcraft_api.models import Order, OrderEvent


class OrderNotFoundError(LookupError):
    pass


class IdempotencyConflictError(ValueError):
    """The same Idempotency-Key was reused with a different request."""


@dataclass(frozen=True)
class NewOrder:
    product_version_id: uuid.UUID
    tenant_id: uuid.UUID
    origin: OrderOrigin
    created_by: str
    inputs: dict[str, Any]
    subscription_id: str | None = None
    origin_client: str | None = None
    finding_id: uuid.UUID | None = None
    reverts_order_id: uuid.UUID | None = None
    expires_at: datetime | None = None
    idempotency_key: str | None = None

    def matches(self, order: Order) -> bool:
        return (
            order.product_version_id == self.product_version_id
            and order.tenant_id == self.tenant_id
            and order.subscription_id == self.subscription_id
            and order.inputs == self.inputs
            and order.finding_id == self.finding_id
        )


def create_order(session: Session, new: NewOrder) -> tuple[Order, bool]:
    """Create an order in DRAFT. Returns ``(order, created)``.

    With an idempotency key, retrying the same request returns the original
    order (``created=False``); reusing the key for a different request raises
    :class:`IdempotencyConflictError`.
    """
    if new.idempotency_key is not None:
        existing = session.scalars(
            select(Order).where(
                Order.created_by == new.created_by,
                Order.idempotency_key == new.idempotency_key,
            )
        ).first()
        if existing is not None:
            if not new.matches(existing):
                raise IdempotencyConflictError(
                    "Idempotency-Key was already used for a different order"
                )
            return existing, False

    order = Order(
        product_version_id=new.product_version_id,
        tenant_id=new.tenant_id,
        subscription_id=new.subscription_id,
        inputs=new.inputs,
        state=OrderState.DRAFT.value,
        origin=new.origin.value,
        origin_client=new.origin_client,
        created_by=new.created_by,
        idempotency_key=new.idempotency_key,
        finding_id=new.finding_id,
        reverts_order_id=new.reverts_order_id,
        expires_at=new.expires_at,
    )
    session.add(order)
    session.flush()
    session.add(
        OrderEvent(
            order_id=order.id,
            from_state=None,
            to_state=OrderState.DRAFT.value,
            actor=new.created_by,
            message="order created",
            payload={"origin": new.origin.value, "origin_client": new.origin_client},
        )
    )
    session.flush()
    return order, True


def transition_order(
    session: Session,
    order_id: uuid.UUID,
    target: OrderState,
    *,
    actor: str,
    message: str = "",
    payload: dict[str, Any] | None = None,
) -> OrderEvent:
    """Move an order to ``target`` and record why. Raises ``IllegalTransitionError``."""
    order = session.scalars(
        select(Order).where(Order.id == order_id).with_for_update(of=Order)
    ).first()
    if order is None:
        raise OrderNotFoundError(str(order_id))

    current = OrderState(order.state)
    check_order_transition(current, target)

    order.state = target.value
    event = OrderEvent(
        order_id=order.id,
        from_state=current.value,
        to_state=target.value,
        actor=actor,
        message=message,
        payload=payload or {},
    )
    session.add(event)
    session.flush()
    return event


def order_history(session: Session, order_id: uuid.UUID) -> list[OrderEvent]:
    return list(
        session.scalars(
            select(OrderEvent).where(OrderEvent.order_id == order_id).order_by(OrderEvent.id)
        )
    )
