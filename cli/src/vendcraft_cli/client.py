"""Typed HTTP client for the Vendcraft API.

Used by the ``vendcraft`` CLI and, later, the MCP server, so every client
talks to the API the same way and gets the same guardrails.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_API_URL = "http://localhost:8000"

JSON = dict[str, Any]


class ApiError(Exception):
    """The API answered with an error. ``detail`` is its explanation."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(f"{status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


class ConnectionFailedError(Exception):
    """The API could not be reached."""


@dataclass(frozen=True)
class Identity:
    """Who the client acts as.

    Until Entra sign-in exists (Phase 8), the API's dev mode reads these as
    headers. ``token`` is sent as a bearer token when set.
    """

    user: str | None = None
    roles: tuple[str, ...] = ()
    client: str | None = "vendcraft-cli"
    token: str | None = None

    def headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.user:
            headers["X-Vendcraft-User"] = self.user
        if self.roles:
            headers["X-Vendcraft-Roles"] = ",".join(self.roles)
        if self.client:
            headers["X-Vendcraft-Client"] = self.client
        return headers


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text or response.reason_phrase
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, list):  # FastAPI validation errors
        return "; ".join(
            f"{'.'.join(str(p) for p in item.get('loc', [])[1:])}: {item.get('msg')}"
            for item in detail
        )
    return str(detail) if detail else response.reason_phrase


def parse_sse(lines: Iterator[str]) -> Iterator[tuple[str, str, str]]:
    """Parse Server-Sent Events into ``(event, id, data)`` tuples."""
    event, event_id = "message", ""
    data: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r")
        if not line:
            if data or event != "message":
                yield event, event_id, "\n".join(data)
            event, event_id, data = "message", "", []
            continue
        if line.startswith(":"):
            continue  # comment / keep-alive
        name, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if name == "event":
            event = value
        elif name == "id":
            event_id = value
        elif name == "data":
            data.append(value)


@dataclass
class VendcraftClient:
    base_url: str = DEFAULT_API_URL
    identity: Identity = field(default_factory=Identity)
    timeout: float = 30.0
    transport: httpx.BaseTransport | None = None

    def __post_init__(self) -> None:
        self._http = httpx.Client(
            base_url=self.base_url.rstrip("/"),
            headers=self.identity.headers(),
            timeout=self.timeout,
            transport=self.transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "VendcraftClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ---- plumbing --------------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        clean = {k: v for k, v in (params or {}).items() if v not in (None, [], "")}
        try:
            response = self._http.request(
                method, path, json=json_body, params=clean, headers=headers
            )
        except httpx.TransportError as exc:
            raise ConnectionFailedError(f"cannot reach {self.base_url}: {exc}") from exc
        if response.is_error:
            raise ApiError(response.status_code, _detail(response))
        return response.json()

    # ---- system ----------------------------------------------------------------------

    def health(self) -> JSON:
        result: JSON = self._request("GET", "/healthz")
        return result

    # ---- tenants ---------------------------------------------------------------------

    def list_tenants(self) -> list[JSON]:
        result: list[JSON] = self._request("GET", "/api/v1/tenants")
        return result

    def get_tenant(self, tenant_id: str) -> JSON:
        result: JSON = self._request("GET", f"/api/v1/tenants/{tenant_id}")
        return result

    def create_tenant(
        self,
        display_name: str,
        entra_tenant_id: str,
        default_region: str = "westus3",
        subscriptions: list[str] | None = None,
    ) -> JSON:
        body = {
            "display_name": display_name,
            "entra_tenant_id": entra_tenant_id,
            "default_region": default_region,
            "subscriptions": subscriptions or [],
        }
        result: JSON = self._request("POST", "/api/v1/tenants", json_body=body)
        return result

    # ---- catalog ---------------------------------------------------------------------

    def list_products(self) -> list[JSON]:
        result: list[JSON] = self._request("GET", "/api/v1/products")
        return result

    def get_product(self, product_id: str) -> JSON:
        result: JSON = self._request("GET", f"/api/v1/products/{product_id}")
        return result

    # ---- findings --------------------------------------------------------------------

    def list_findings(
        self,
        tenant_id: str | None = None,
        severity: list[str] | None = None,
        state: list[str] | None = None,
        limit: int = 100,
    ) -> list[JSON]:
        params = {"tenant_id": tenant_id, "severity": severity, "state": state, "limit": limit}
        result: list[JSON] = self._request("GET", "/api/v1/findings", params=params)
        return result

    def get_finding(self, finding_id: str) -> JSON:
        result: JSON = self._request("GET", f"/api/v1/findings/{finding_id}")
        return result

    def accept_risk(self, finding_id: str, reason: str, expires_at: str) -> JSON:
        body = {"reason": reason, "expires_at": expires_at}
        result: JSON = self._request(
            "POST", f"/api/v1/findings/{finding_id}/accept-risk", json_body=body
        )
        return result

    # ---- orders ----------------------------------------------------------------------

    def list_orders(
        self, tenant_id: str | None = None, state: list[str] | None = None, limit: int = 100
    ) -> list[JSON]:
        params = {"tenant_id": tenant_id, "state": state, "limit": limit}
        result: list[JSON] = self._request("GET", "/api/v1/orders", params=params)
        return result

    def get_order(self, order_id: str) -> JSON:
        result: JSON = self._request("GET", f"/api/v1/orders/{order_id}")
        return result

    def order_events(self, order_id: str) -> list[JSON]:
        result: list[JSON] = self._request("GET", f"/api/v1/orders/{order_id}/events")
        return result

    def propose_order(
        self,
        product_id: str,
        tenant_id: str,
        inputs: dict[str, Any] | None = None,
        version: str | None = None,
        subscription_id: str | None = None,
        finding_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> JSON:
        body = {
            "product_id": product_id,
            "tenant_id": tenant_id,
            "inputs": inputs or {},
            "version": version,
            "subscription_id": subscription_id,
            "finding_id": finding_id,
        }
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        result: JSON = self._request("POST", "/api/v1/orders", json_body=body, headers=headers)
        return result

    def approve_order(self, order_id: str, reason: str = "") -> JSON:
        result: JSON = self._request(
            "POST", f"/api/v1/orders/{order_id}/approve", json_body={"reason": reason}
        )
        return result

    def reject_order(self, order_id: str, reason: str) -> JSON:
        result: JSON = self._request(
            "POST", f"/api/v1/orders/{order_id}/reject", json_body={"reason": reason}
        )
        return result

    def cancel_order(self, order_id: str, reason: str = "") -> JSON:
        result: JSON = self._request(
            "POST", f"/api/v1/orders/{order_id}/cancel", json_body={"reason": reason}
        )
        return result

    def watch_order(self, order_id: str, last_event_id: str | None = None) -> Iterator[JSON]:
        """Yield order events live until the order reaches a terminal state.

        Reconnects with ``Last-Event-ID`` when the server closes a long stream.
        """
        last = last_event_id
        while True:
            headers = {"Accept": "text/event-stream"}
            if last:
                headers["Last-Event-ID"] = last
            try:
                with self._http.stream(
                    "GET",
                    f"/api/v1/orders/{order_id}/events/stream",
                    headers=headers,
                    timeout=httpx.Timeout(self.timeout, read=None),
                ) as response:
                    if response.is_error:
                        response.read()
                        raise ApiError(response.status_code, _detail(response))
                    for event, event_id, data in parse_sse(response.iter_lines()):
                        if event == "end":
                            return
                        if event == "order_event":
                            last = event_id or last
                            parsed: JSON = json.loads(data)
                            yield parsed
            except httpx.TransportError as exc:
                raise ConnectionFailedError(f"lost connection to {self.base_url}: {exc}") from exc
