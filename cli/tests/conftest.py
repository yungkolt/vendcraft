import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

Handler = Callable[[httpx.Request], httpx.Response]


class FakeApi:
    """Routes requests to handlers by (method, path) and records what was sent."""

    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], Handler] = {}
        self.requests: list[httpx.Request] = []

    def on(self, method: str, path: str, status: int = 200, body: Any = None) -> None:
        self.routes[(method, path)] = lambda _req: httpx.Response(status, json=body)

    def on_handler(self, method: str, path: str, handler: Handler) -> None:
        self.routes[(method, path)] = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        handler = self.routes.get((request.method, request.url.path))
        if handler is None:
            return httpx.Response(404, json={"detail": "no such route in FakeApi"})
        return handler(request)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def last_json(self) -> Any:
        return json.loads(self.requests[-1].content)


@pytest.fixture
def fake() -> FakeApi:
    return FakeApi()


ORDER = {
    "id": "0b0e4a2c-1111-4c3e-8a56-000000000001",
    "product_id": "sandbox-lz",
    "product_version": "1.0.0",
    "tenant_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "subscription_id": None,
    "inputs": {"environment": "dev"},
    "state": "PLANNING",
    "origin": "operator",
    "origin_client": None,
    "created_by": "ops@contoso.example",
    "finding_id": None,
    "reverts_order_id": None,
    "expires_at": None,
    "watch_until": None,
    "created_at": "2026-12-01T08:00:00+00:00",
    "updated_at": "2026-12-01T08:00:00+00:00",
}


def event(
    event_id: int, from_state: str | None, to_state: str, actor: str = "worker"
) -> dict[str, Any]:
    return {
        "id": event_id,
        "order_id": ORDER["id"],
        "from_state": from_state,
        "to_state": to_state,
        "actor": actor,
        "message": "",
        "payload": {},
        "created_at": "2026-12-01T08:00:00+00:00",
    }
