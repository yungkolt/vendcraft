import json

import httpx
import pytest

from vendcraft_cli.client import (
    ApiError,
    ConnectionFailedError,
    Identity,
    VendcraftClient,
    parse_sse,
)

from .conftest import ORDER, FakeApi, event


def client_for(fake: FakeApi, identity: Identity | None = None) -> VendcraftClient:
    return VendcraftClient(identity=identity or Identity(), transport=fake.transport)


def test_identity_is_sent_as_headers(fake: FakeApi) -> None:
    fake.on("GET", "/api/v1/tenants", body=[])
    identity = Identity(user="ops@contoso.example", roles=("Vendcraft.Operator",), client="cli")
    client_for(fake, identity).list_tenants()
    headers = fake.requests[-1].headers
    assert headers["X-Vendcraft-User"] == "ops@contoso.example"
    assert headers["X-Vendcraft-Roles"] == "Vendcraft.Operator"
    assert headers["X-Vendcraft-Client"] == "cli"
    assert "Authorization" not in headers


def test_token_is_sent_as_bearer() -> None:
    assert Identity(token="abc").headers()["Authorization"] == "Bearer abc"


def test_errors_carry_status_and_detail(fake: FakeApi) -> None:
    fake.on("POST", f"/api/v1/orders/{ORDER['id']}/approve", 403, {"detail": "agents may not"})
    with pytest.raises(ApiError) as caught:
        client_for(fake).approve_order(ORDER["id"])
    assert (caught.value.status_code, caught.value.detail) == (403, "agents may not")


def test_validation_errors_are_flattened(fake: FakeApi) -> None:
    detail = [{"loc": ["body", "reason"], "msg": "String should have at least 3 characters"}]
    fake.on("POST", f"/api/v1/orders/{ORDER['id']}/reject", 422, {"detail": detail})
    with pytest.raises(ApiError, match="reason: String should have at least 3 characters"):
        client_for(fake).reject_order(ORDER["id"], "x")


def test_unreachable_api_is_reported(fake: FakeApi) -> None:
    def boom(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    fake.on_handler("GET", "/healthz", boom)
    with pytest.raises(ConnectionFailedError, match="cannot reach"):
        client_for(fake).health()


def test_propose_sends_idempotency_key_and_body(fake: FakeApi) -> None:
    fake.on("POST", "/api/v1/orders", 201, ORDER)
    client_for(fake).propose_order(
        "sandbox-lz", ORDER["tenant_id"], {"environment": "dev"}, idempotency_key="k1"
    )
    sent = fake.requests[-1]
    assert sent.headers["Idempotency-Key"] == "k1"
    assert fake.last_json()["inputs"] == {"environment": "dev"}


def test_list_filters_drop_empty_values(fake: FakeApi) -> None:
    fake.on("GET", "/api/v1/findings", body=[])
    client_for(fake).list_findings(tenant_id=None, severity=["high", "critical"], state=[])
    params = fake.requests[-1].url.params
    assert params.get_list("severity") == ["high", "critical"]
    assert "state" not in params
    assert "tenant_id" not in params


def test_parse_sse() -> None:
    lines = iter(
        [
            "retry: 3000",
            "",
            "id: 7",
            "event: order_event",
            'data: {"a": 1}',
            "",
            ": keep-alive",
            "",
            "event: end",
            "data: {}",
            "",
        ]
    )
    assert list(parse_sse(lines)) == [("order_event", "7", '{"a": 1}'), ("end", "", "{}")]


def _stream(*blocks: str) -> str:
    return "".join(blocks)


def test_watch_yields_events_until_end(fake: FakeApi) -> None:
    body = _stream(
        f"id: 1\nevent: order_event\ndata: {json.dumps(event(1, None, 'DRAFT'))}\n\n",
        f"id: 2\nevent: order_event\ndata: {json.dumps(event(2, 'DRAFT', 'PLANNING'))}\n\n",
        "event: end\ndata: {}\n\n",
    )
    fake.on_handler(
        "GET",
        f"/api/v1/orders/{ORDER['id']}/events/stream",
        lambda _r: httpx.Response(200, text=body, headers={"content-type": "text/event-stream"}),
    )
    states = [e["to_state"] for e in client_for(fake).watch_order(ORDER["id"])]
    assert states == ["DRAFT", "PLANNING"]


def test_watch_reconnects_with_last_event_id(fake: FakeApi) -> None:
    calls: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers.get("Last-Event-ID"))
        if len(calls) == 1:  # server closes a long stream without "end"
            text = f"id: 5\nevent: order_event\ndata: {json.dumps(event(5, 'A', 'B'))}\n\n"
        else:
            text = "event: end\ndata: {}\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})

    fake.on_handler("GET", f"/api/v1/orders/{ORDER['id']}/events/stream", handler)
    assert len(list(client_for(fake).watch_order(ORDER["id"]))) == 1
    assert calls == [None, "5"]
