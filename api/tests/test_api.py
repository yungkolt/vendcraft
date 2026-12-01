"""HTTP API against a real Postgres: endpoints, role rules and guardrails."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from vendcraft_api.domain.states import OrderState
from vendcraft_api.models import Finding, Product, ProductVersion, Tenant
from vendcraft_api.services.orders import transition_order

pytestmark = pytest.mark.integration


def who(user: str, *roles: str, client: str | None = None) -> dict[str, str]:
    headers = {"X-Vendcraft-User": user, "X-Vendcraft-Roles": ",".join(roles)}
    if client:
        headers["X-Vendcraft-Client"] = client
    return headers


OPERATOR = who("ops@contoso.example", "Vendcraft.Operator")
APPROVER = who("lead@contoso.example", "Vendcraft.Approver")
ADMIN = who("admin@contoso.example", "Vendcraft.Admin")
AGENT = who("agent-1", "Vendcraft.Agent", client="mcp-test-client")
OTHER_AGENT = who("agent-2", "Vendcraft.Agent", client="another-client")


@pytest.fixture
def tenant(db_session: Session) -> Tenant:
    t = Tenant(display_name="Contoso", entra_tenant_id=uuid.uuid4())
    db_session.add(t)
    db_session.flush()
    return t


@pytest.fixture
def product(db_session: Session) -> Product:
    p = Product(
        id=f"sandbox-lz-{uuid.uuid4().hex[:6]}", name="Sandbox", pillar="azure", tier="standard"
    )
    db_session.add(p)
    db_session.flush()
    manifest = {
        "inputs": [
            {"name": "environment"},
            {"name": "address_space", "default": "10.50.0.0/24"},
        ]
    }
    db_session.add(ProductVersion(product_id=p.id, version="1.0.0", manifest=manifest))
    db_session.flush()
    return p


def order_body(tenant: Tenant, product: Product, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "product_id": product.id,
        "tenant_id": str(tenant.id),
        "inputs": {"environment": "dev"},
    }
    body.update(overrides)
    return body


def propose(
    api: TestClient, tenant: Tenant, product: Product, headers: dict[str, str], **kw: Any
) -> dict[str, Any]:
    response = api.post("/api/v1/orders", json=order_body(tenant, product, **kw), headers=headers)
    assert response.status_code == 201, response.text
    order: dict[str, Any] = response.json()
    return order


def to_awaiting_approval(db_session: Session, order_id: str) -> None:
    for state in (
        OrderState.PLANNED,
        OrderState.POLICY_CHECK,
        OrderState.COST_CHECK,
        OrderState.AWAITING_APPROVAL,
    ):
        transition_order(db_session, uuid.UUID(order_id), state, actor="worker")


# ---- authentication ------------------------------------------------------------------


def test_requests_without_identity_are_rejected(api: TestClient) -> None:
    assert api.get("/api/v1/tenants").status_code == 401


def test_agents_must_identify_their_client(api: TestClient) -> None:
    response = api.get("/api/v1/tenants", headers=who("agent-1", "Vendcraft.Agent"))
    assert response.status_code == 401
    assert "client" in response.json()["detail"]


def test_unknown_roles_are_rejected(api: TestClient) -> None:
    assert api.get("/api/v1/tenants", headers=who("x", "GlobalAdmin")).status_code == 401


# ---- tenants ---------------------------------------------------------------------------


def test_only_admins_add_tenants(api: TestClient) -> None:
    body = {"display_name": "Fabrikam", "entra_tenant_id": str(uuid.uuid4())}
    assert api.post("/api/v1/tenants", json=body, headers=OPERATOR).status_code == 403
    assert api.post("/api/v1/tenants", json=body, headers=AGENT).status_code == 403
    created = api.post("/api/v1/tenants", json=body, headers=ADMIN)
    assert created.status_code == 201
    assert created.json()["default_region"] == "westus3"


def test_clients_cannot_grant_themselves_consent(api: TestClient) -> None:
    body = {
        "display_name": "Fabrikam",
        "entra_tenant_id": str(uuid.uuid4()),
        "consent_level": "operator",
    }
    created = api.post("/api/v1/tenants", json=body, headers=ADMIN).json()
    assert created["consent_level"] == "none"


def test_duplicate_tenant_is_a_conflict(api: TestClient, tenant: Tenant) -> None:
    body = {"display_name": "Again", "entra_tenant_id": str(tenant.entra_tenant_id)}
    assert api.post("/api/v1/tenants", json=body, headers=ADMIN).status_code == 409


# ---- proposing orders ----------------------------------------------------------------


def test_operator_order_is_submitted_for_planning(
    api: TestClient, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, OPERATOR)
    assert (order["state"], order["origin"], order["product_version"]) == (
        "PLANNING",
        "operator",
        "1.0.0",
    )
    events = api.get(f"/api/v1/orders/{order['id']}/events", headers=OPERATOR).json()
    assert [e["to_state"] for e in events] == ["DRAFT", "PLANNING"]


def test_agent_orders_record_the_agent_and_client(
    api: TestClient, tenant: Tenant, product: Product
) -> None:
    # Even if an agent tries to claim another origin, it's recorded as an agent.
    order = propose(api, tenant, product, AGENT, origin="revert")
    assert (order["origin"], order["origin_client"], order["created_by"]) == (
        "agent",
        "mcp-test-client",
        "agent-1",
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"inputs": {"environment": "dev", "public_ip": True}}, "not declared"),
        ({"inputs": {}}, "missing required inputs: environment"),
        ({"product_id": "does-not-exist"}, "unknown product"),
        ({"version": "9.9.9"}, "unknown product"),
        ({"tenant_id": str(uuid.uuid4())}, "unknown tenant"),
        ({"finding_id": str(uuid.uuid4())}, "finding not found"),
    ],
)
def test_invalid_orders_are_rejected(
    api: TestClient, tenant: Tenant, product: Product, overrides: dict[str, Any], message: str
) -> None:
    response = api.post(
        "/api/v1/orders", json=order_body(tenant, product, **overrides), headers=OPERATOR
    )
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_approvers_cannot_propose(api: TestClient, tenant: Tenant, product: Product) -> None:
    response = api.post("/api/v1/orders", json=order_body(tenant, product), headers=APPROVER)
    assert response.status_code == 403


def test_idempotent_retry(api: TestClient, tenant: Tenant, product: Product) -> None:
    headers = {**OPERATOR, "Idempotency-Key": "retry-1"}
    first = api.post("/api/v1/orders", json=order_body(tenant, product), headers=headers)
    again = api.post("/api/v1/orders", json=order_body(tenant, product), headers=headers)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]

    different = order_body(tenant, product, inputs={"environment": "test"})
    assert api.post("/api/v1/orders", json=different, headers=headers).status_code == 409


# ---- approving -------------------------------------------------------------------------


def test_agents_can_never_approve(
    api: TestClient, db_session: Session, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, OPERATOR)
    to_awaiting_approval(db_session, order["id"])
    sneaky = who("agent-1", "Vendcraft.Agent", "Vendcraft.Approver", client="mcp-test-client")
    for headers in (AGENT, sneaky):
        response = api.post(f"/api/v1/orders/{order['id']}/approve", json={}, headers=headers)
        assert response.status_code == 403
    assert api.get(f"/api/v1/orders/{order['id']}", headers=OPERATOR).json()["state"] == (
        "AWAITING_APPROVAL"
    )


def test_nobody_approves_their_own_order(
    api: TestClient, db_session: Session, tenant: Tenant, product: Product
) -> None:
    both = who("lead@contoso.example", "Vendcraft.Operator", "Vendcraft.Approver")
    order = propose(api, tenant, product, both)
    to_awaiting_approval(db_session, order["id"])
    response = api.post(f"/api/v1/orders/{order['id']}/approve", json={}, headers=both)
    assert response.status_code == 403
    assert "two-person" in response.json()["detail"]


def test_approver_approves_an_agent_order(
    api: TestClient, db_session: Session, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, AGENT)
    to_awaiting_approval(db_session, order["id"])
    response = api.post(
        f"/api/v1/orders/{order['id']}/approve", json={"reason": "looks good"}, headers=APPROVER
    )
    assert response.status_code == 200
    assert response.json()["state"] == "APPLYING"
    last = api.get(f"/api/v1/orders/{order['id']}/events", headers=APPROVER).json()[-1]
    assert (last["actor"], last["payload"]["decision"]) == ("lead@contoso.example", "approved")


def test_approving_in_the_wrong_state_is_a_conflict(
    api: TestClient, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, OPERATOR)  # still PLANNING
    response = api.post(f"/api/v1/orders/{order['id']}/approve", json={}, headers=APPROVER)
    assert response.status_code == 409


def test_rejection_needs_a_reason(
    api: TestClient, db_session: Session, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, AGENT)
    to_awaiting_approval(db_session, order["id"])
    url = f"/api/v1/orders/{order['id']}/reject"
    assert api.post(url, json={"reason": ""}, headers=APPROVER).status_code == 422
    rejected = api.post(url, json={"reason": "opens RDP to the internet"}, headers=APPROVER)
    assert rejected.json()["state"] == "REJECTED"


# ---- cancelling ----------------------------------------------------------------------


def test_agents_cancel_only_their_own_orders(
    api: TestClient, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, AGENT)
    url = f"/api/v1/orders/{order['id']}/cancel"
    assert api.post(url, json={}, headers=OTHER_AGENT).status_code == 403
    assert api.post(url, json={}, headers=AGENT).json()["state"] == "CANCELLED"


def test_cannot_cancel_once_applying(
    api: TestClient, db_session: Session, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, AGENT)
    to_awaiting_approval(db_session, order["id"])
    api.post(f"/api/v1/orders/{order['id']}/approve", json={}, headers=APPROVER)
    response = api.post(f"/api/v1/orders/{order['id']}/cancel", json={}, headers=OPERATOR)
    assert response.status_code == 409


# ---- live events ---------------------------------------------------------------------


def _sse_events(body: str) -> list[tuple[str, str]]:
    events = []
    for block in body.strip().split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in block.splitlines() if ": " in line and line[0] != ":"
        )
        if "event" in fields:
            events.append((fields["event"], fields.get("id", "")))
    return events


def test_event_stream_replays_history_and_ends_on_terminal_state(
    api: TestClient, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, OPERATOR)
    api.post(f"/api/v1/orders/{order['id']}/cancel", json={}, headers=OPERATOR)

    response = api.get(f"/api/v1/orders/{order['id']}/events/stream", headers=OPERATOR)
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _sse_events(response.text)
    assert [name for name, _ in events] == ["order_event"] * 3 + ["end"]

    resumed = api.get(
        f"/api/v1/orders/{order['id']}/events/stream",
        headers={**OPERATOR, "Last-Event-ID": events[1][1]},
    )
    assert [name for name, _ in _sse_events(resumed.text)] == ["order_event", "end"]


def test_event_stream_stops_at_the_time_limit(
    api: TestClient, tenant: Tenant, product: Product
) -> None:
    order = propose(api, tenant, product, OPERATOR)  # PLANNING: not terminal
    response = api.get(f"/api/v1/orders/{order['id']}/events/stream", headers=OPERATOR)
    names = [name for name, _ in _sse_events(response.text)]
    assert names == ["order_event", "order_event"]  # history, then closed for reconnect


# ---- findings --------------------------------------------------------------------------


@pytest.fixture
def findings(db_session: Session, tenant: Tenant) -> list[Finding]:
    rows = [
        Finding(tenant_id=tenant.id, source="maester", check_id=f"MT.{n}", title=t, severity=s)
        for n, (t, s) in enumerate(
            [("Low thing", "low"), ("Critical thing", "critical"), ("Medium", "medium")]
        )
    ]
    db_session.add_all(rows)
    db_session.flush()
    return rows


def test_findings_are_listed_most_severe_first(
    api: TestClient, tenant: Tenant, findings: list[Finding]
) -> None:
    listed = api.get(f"/api/v1/findings?tenant_id={tenant.id}", headers=AGENT).json()
    assert [f["severity"] for f in listed] == ["critical", "medium", "low"]
    high_only = api.get(
        f"/api/v1/findings?tenant_id={tenant.id}&severity=critical", headers=AGENT
    ).json()
    assert len(high_only) == 1


def test_agents_cannot_accept_risk(api: TestClient, findings: list[Finding]) -> None:
    body = {"reason": "trust me", "expires_at": (datetime.now(UTC) + timedelta(days=7)).isoformat()}
    response = api.post(f"/api/v1/findings/{findings[0].id}/accept-risk", json=body, headers=AGENT)
    assert response.status_code == 403


def test_operator_accepts_risk_until_a_date(api: TestClient, findings: list[Finding]) -> None:
    url = f"/api/v1/findings/{findings[0].id}/accept-risk"
    past = {"reason": "ERP needs it", "expires_at": "2020-01-01T00:00:00Z"}
    assert api.post(url, json=past, headers=OPERATOR).status_code == 422

    future = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    accepted = api.post(
        url, json={"reason": "ERP needs it", "expires_at": future}, headers=OPERATOR
    )
    assert accepted.status_code == 200
    assert (accepted.json()["state"], accepted.json()["accepted_by"]) == (
        "ACCEPTED_RISK",
        "ops@contoso.example",
    )


def test_catalog_lists_products_with_versions(api: TestClient, product: Product) -> None:
    detail = api.get(f"/api/v1/products/{product.id}", headers=AGENT).json()
    assert [v["version"] for v in detail["versions"]] == ["1.0.0"]
    assert api.get("/api/v1/products/nope", headers=AGENT).status_code == 404


def test_admin_updates_tenant_but_not_its_consent(api: TestClient, tenant: Tenant) -> None:
    url = f"/api/v1/tenants/{tenant.id}"
    body = {"default_region": "westus2", "consent_level": "operator"}
    assert api.patch(url, json=body, headers=OPERATOR).status_code == 403
    updated = api.patch(url, json=body, headers=ADMIN).json()
    assert (updated["default_region"], updated["consent_level"]) == ("westus2", "none")
    assert api.get(url, headers=AGENT).json()["default_region"] == "westus2"
    assert api.get(f"/api/v1/tenants/{uuid.uuid4()}", headers=AGENT).status_code == 404
