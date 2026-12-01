"""Order and finding lifecycle against a real Postgres: services, constraints and triggers."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from vendcraft_api.domain.states import (
    FindingState,
    IllegalTransitionError,
    OrderOrigin,
    OrderState,
)
from vendcraft_api.models import Finding, Order, Product, ProductVersion, Tenant
from vendcraft_api.services.findings import AcceptedRiskError, transition_finding
from vendcraft_api.services.orders import (
    IdempotencyConflictError,
    NewOrder,
    create_order,
    order_history,
    transition_order,
)

pytestmark = pytest.mark.integration

OPERATOR = "ops@contoso.example"


@pytest.fixture
def tenant(db_session: Session) -> Tenant:
    t = Tenant(display_name="Contoso", entra_tenant_id=uuid.uuid4())
    db_session.add(t)
    db_session.flush()
    return t


@pytest.fixture
def version(db_session: Session) -> ProductVersion:
    product = Product(
        id=f"sandbox-lz-{uuid.uuid4().hex[:6]}", name="Sandbox", pillar="azure", tier="standard"
    )
    db_session.add(product)
    db_session.flush()
    v = ProductVersion(product_id=product.id, version="1.0.0", manifest={"id": product.id})
    db_session.add(v)
    db_session.flush()
    return v


def new_order(tenant: Tenant, version: ProductVersion, **overrides: object) -> NewOrder:
    fields: dict[str, object] = {
        "product_version_id": version.id,
        "tenant_id": tenant.id,
        "origin": OrderOrigin.OPERATOR,
        "created_by": OPERATOR,
        "inputs": {"environment": "dev"},
    }
    fields.update(overrides)
    return NewOrder(**fields)  # type: ignore[arg-type]


def walk(session: Session, order: Order, *states: OrderState) -> None:
    for state in states:
        transition_order(session, order.id, state, actor=OPERATOR)


# ---- orders --------------------------------------------------------------------


def test_new_order_starts_in_draft_with_a_creation_event(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    order, created = create_order(db_session, new_order(tenant, version))
    assert created
    assert order.state == "DRAFT"
    [event] = order_history(db_session, order.id)
    assert (event.from_state, event.to_state, event.actor) == (None, "DRAFT", OPERATOR)


def test_full_lifecycle_records_every_step(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    order, _ = create_order(db_session, new_order(tenant, version))
    path = [
        OrderState.PLANNING,
        OrderState.PLANNED,
        OrderState.POLICY_CHECK,
        OrderState.COST_CHECK,
        OrderState.AWAITING_APPROVAL,
        OrderState.APPLYING,
        OrderState.VALIDATING,
        OrderState.WATCHING,
        OrderState.ROLLING_BACK,
        OrderState.REVERTED,
    ]
    walk(db_session, order, *path)
    db_session.refresh(order)
    assert order.state == "REVERTED"
    history = [e.to_state for e in order_history(db_session, order.id)]
    assert history == ["DRAFT", *[s.value for s in path]]


def test_illegal_transition_changes_nothing(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    order, _ = create_order(db_session, new_order(tenant, version))
    with pytest.raises(IllegalTransitionError):
        transition_order(db_session, order.id, OrderState.APPLYING, actor=OPERATOR)
    db_session.refresh(order)
    assert order.state == "DRAFT"
    assert len(order_history(db_session, order.id)) == 1


def test_idempotent_retry_returns_the_same_order(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    first, created_first = create_order(
        db_session, new_order(tenant, version, idempotency_key="k1")
    )
    again, created_again = create_order(
        db_session, new_order(tenant, version, idempotency_key="k1")
    )
    assert created_first
    assert not created_again
    assert again.id == first.id


def test_idempotency_key_reused_for_a_different_order_is_rejected(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    create_order(db_session, new_order(tenant, version, idempotency_key="k2"))
    with pytest.raises(IdempotencyConflictError):
        create_order(db_session, new_order(tenant, version, idempotency_key="k2", inputs={"x": 1}))


# ---- guardrails enforced by the database ------------------------------------------


def test_order_events_cannot_be_edited_or_deleted(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    order, _ = create_order(db_session, new_order(tenant, version))
    for statement in (
        "UPDATE order_events SET actor = 'someone-else' WHERE order_id = :id",
        "DELETE FROM order_events WHERE order_id = :id",
    ):
        with pytest.raises(DBAPIError, match="append-only"), db_session.begin_nested():
            db_session.execute(text(statement), {"id": order.id})


def test_receipts_cannot_be_truncated(db_session: Session) -> None:
    with pytest.raises(DBAPIError, match="append-only"), db_session.begin_nested():
        db_session.execute(text("TRUNCATE receipts"))


def test_agent_orders_must_name_their_client(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    with pytest.raises(IntegrityError, match="agent_names_client"), db_session.begin_nested():
        create_order(db_session, new_order(tenant, version, origin=OrderOrigin.AGENT))


def test_revert_orders_must_reference_their_target(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    with pytest.raises(IntegrityError, match="revert_has_target"), db_session.begin_nested():
        create_order(db_session, new_order(tenant, version, origin=OrderOrigin.AUTO_ROLLBACK))


def test_revert_order_links_to_original(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    original, _ = create_order(db_session, new_order(tenant, version))
    revert, _ = create_order(
        db_session,
        new_order(tenant, version, origin=OrderOrigin.REVERT, reverts_order_id=original.id),
    )
    assert revert.reverts_order_id == original.id


def test_unknown_state_is_rejected_by_the_database(
    db_session: Session, tenant: Tenant, version: ProductVersion
) -> None:
    order, _ = create_order(db_session, new_order(tenant, version))
    with pytest.raises(IntegrityError, match="state_valid"), db_session.begin_nested():
        db_session.execute(
            text("UPDATE orders SET state = 'YOLO' WHERE id = :id"), {"id": order.id}
        )


# ---- findings -----------------------------------------------------------------------


@pytest.fixture
def finding(db_session: Session, tenant: Tenant) -> Finding:
    f = Finding(
        tenant_id=tenant.id,
        source="maester",
        check_id="MT.1001",
        title="Legacy authentication is not blocked",
        severity="high",
    )
    db_session.add(f)
    db_session.flush()
    return f


def test_accepting_risk_requires_reason_and_future_expiry(
    db_session: Session, finding: Finding
) -> None:
    with pytest.raises(AcceptedRiskError):
        transition_finding(db_session, finding.id, FindingState.ACCEPTED_RISK, actor=OPERATOR)
    with pytest.raises(AcceptedRiskError):
        transition_finding(
            db_session,
            finding.id,
            FindingState.ACCEPTED_RISK,
            actor=OPERATOR,
            reason="line-of-business app needs it",
            expires_at=datetime.now(UTC) - timedelta(days=1),
        )


def test_accepted_risk_is_owned_and_cleared_when_it_lapses(
    db_session: Session, finding: Finding
) -> None:
    expiry = datetime.now(UTC) + timedelta(days=30)
    transition_finding(
        db_session,
        finding.id,
        FindingState.ACCEPTED_RISK,
        actor=OPERATOR,
        reason="ERP needs legacy auth until migration",
        expires_at=expiry,
    )
    db_session.refresh(finding)
    assert (finding.state, finding.accepted_by) == ("ACCEPTED_RISK", OPERATOR)

    transition_finding(db_session, finding.id, FindingState.OPEN, actor="schedule")
    db_session.refresh(finding)
    assert finding.state == "OPEN"
    assert finding.accepted_by is None
    assert finding.accepted_risk_reason is None


def test_accepted_risk_without_owner_is_rejected_by_the_database(
    db_session: Session, finding: Finding
) -> None:
    with pytest.raises(IntegrityError, match="accepted_risk_is_owned"), db_session.begin_nested():
        db_session.execute(
            text("UPDATE findings SET state = 'ACCEPTED_RISK' WHERE id = :id"), {"id": finding.id}
        )


def test_findings_are_unique_per_tenant_source_check_and_resource(
    db_session: Session, tenant: Tenant, finding: Finding
) -> None:
    duplicate = Finding(
        tenant_id=tenant.id,
        source="maester",
        check_id="MT.1001",
        title="dup",
        severity="high",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError, match="uq_findings_key"), db_session.begin_nested():
        db_session.flush()
