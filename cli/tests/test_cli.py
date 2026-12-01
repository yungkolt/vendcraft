import json
from datetime import UTC, datetime, timedelta

import pytest
import typer
from typer.testing import CliRunner

from vendcraft_cli import main
from vendcraft_cli.client import Identity, VendcraftClient

from .conftest import ORDER, FakeApi, event

runner = CliRunner()


@pytest.fixture(autouse=True)
def use_fake(fake: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    def make(api_url: str, identity: Identity) -> VendcraftClient:
        return VendcraftClient(base_url=api_url, identity=identity, transport=fake.transport)

    monkeypatch.setattr(main, "make_client", make)
    for var in ("VENDCRAFT_API_URL", "VENDCRAFT_USER", "VENDCRAFT_ROLES", "VENDCRAFT_CLIENT"):
        monkeypatch.delenv(var, raising=False)


def run(*args: str) -> tuple[int, str]:
    result = runner.invoke(main.app, list(args))
    return result.exit_code, result.output


HEALTHY = {
    "status": "ok",
    "version": "0.1.0",
    "environment": "local",
    "components": {
        "api": {"status": "ok", "detail": None},
        "database": {"status": "ok", "detail": None},
        "worker": {"status": "ok", "detail": "worker-local-1"},
    },
}


def test_health_ok(fake: FakeApi) -> None:
    fake.on("GET", "/healthz", body=HEALTHY)
    code, out = run("health")
    assert code == 0
    assert "worker-local-1" in out


def test_health_degraded_exits_nonzero(fake: FakeApi) -> None:
    degraded = {**HEALTHY, "status": "degraded"}
    fake.on("GET", "/healthz", body=degraded)
    assert run("health")[0] == 1


def test_identity_options_are_sent(fake: FakeApi) -> None:
    fake.on("GET", "/api/v1/tenants", body=[])
    code, _ = run(
        "--user", "ops@contoso.example", "--roles", "Vendcraft.Operator", "tenants", "list"
    )
    assert code == 0
    assert fake.requests[-1].headers["X-Vendcraft-Roles"] == "Vendcraft.Operator"


def test_json_output_is_machine_readable(fake: FakeApi) -> None:
    fake.on("GET", "/api/v1/orders", body=[ORDER])
    code, out = run("--json", "orders", "list")
    assert code == 0
    assert json.loads(out)[0]["id"] == ORDER["id"]


@pytest.mark.parametrize(
    ("status", "exit_code"), [(401, 3), (403, 3), (409, 4), (404, 5), (422, 6), (500, 1)]
)
def test_api_errors_map_to_exit_codes(fake: FakeApi, status: int, exit_code: int) -> None:
    fake.on("POST", f"/api/v1/orders/{ORDER['id']}/approve", status, {"detail": "nope"})
    code, out = run("orders", "approve", ORDER["id"])
    assert code == exit_code
    assert "nope" in out


def test_unreachable_api_exits_7(fake: FakeApi) -> None:
    import httpx

    def boom(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    fake.on_handler("GET", "/healthz", boom)
    code, out = run("health")
    assert code == 7
    assert "make up" in out


def test_propose_parses_typed_inputs(fake: FakeApi) -> None:
    fake.on("POST", "/api/v1/orders", 201, ORDER)
    code, out = run(
        "orders",
        "propose",
        "--product",
        "sandbox-lz",
        "--tenant",
        ORDER["tenant_id"],
        "-i",
        "environment=dev",
        "-i",
        "vm_count=2",
        "-i",
        'zones=["1","2"]',
        "--idempotency-key",
        "retry-1",
    )
    assert code == 0, out
    assert fake.last_json()["inputs"] == {"environment": "dev", "vm_count": 2, "zones": ["1", "2"]}
    assert fake.requests[-1].headers["Idempotency-Key"] == "retry-1"


def test_propose_rejects_malformed_input() -> None:
    code, _ = run("orders", "propose", "--product", "p", "--tenant", "t", "-i", "novalue")
    assert code == 2


def test_orders_show_prints_history(fake: FakeApi) -> None:
    fake.on("GET", f"/api/v1/orders/{ORDER['id']}", body=ORDER)
    fake.on(
        "GET",
        f"/api/v1/orders/{ORDER['id']}/events",
        body=[event(1, None, "DRAFT", "ops"), event(2, "DRAFT", "PLANNING", "ops")],
    )
    code, out = run("orders", "show", ORDER["id"])
    assert code == 0
    assert "DRAFT → PLANNING" in out


def test_accept_risk_sends_expiry(fake: FakeApi) -> None:
    finding = {
        "id": "f1",
        "title": "Legacy auth",
        "accepted_by": "ops",
        "accepted_risk_expires_at": "2027-01-01T00:00:00+00:00",
    }
    fake.on("POST", "/api/v1/findings/f1/accept-risk", body=finding)
    code, _ = run("findings", "accept-risk", "f1", "--reason", "ERP", "--expires", "30d")
    assert code == 0
    sent = datetime.fromisoformat(fake.last_json()["expires_at"])
    assert timedelta(days=29) < sent - datetime.now(UTC) <= timedelta(days=30)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12h", datetime(2026, 12, 1, 12, tzinfo=UTC)),
        ("2d", datetime(2026, 12, 3, tzinfo=UTC)),
        ("1w", datetime(2026, 12, 8, tzinfo=UTC)),
        ("2027-01-15", datetime(2027, 1, 15, tzinfo=UTC)),
    ],
)
def test_parse_expiry(value: str, expected: datetime) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    assert datetime.fromisoformat(main.parse_expiry(value, now)) == expected


def test_parse_expiry_rejects_garbage() -> None:
    with pytest.raises(typer.BadParameter):
        main.parse_expiry("soon")


def test_falls_back_to_ascii_on_legacy_consoles(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "_can_print", lambda _text: False)
    assert main.symbols() == ("*", "->", "-")
    monkeypatch.setattr(main, "_can_print", lambda _text: True)
    assert main.symbols()[1] == "→"
