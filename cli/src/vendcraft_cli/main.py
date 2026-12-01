"""``vendcraft`` — command-line client for the Vendcraft API.

Configuration comes from options or environment variables:

    VENDCRAFT_API_URL   API base URL (default http://localhost:8000)
    VENDCRAFT_USER      who you are (dev auth, until Entra sign-in in Phase 8)
    VENDCRAFT_ROLES     comma-separated roles, e.g. Vendcraft.Operator
    VENDCRAFT_CLIENT    client name sent with requests (agents must send one)

Exit codes: 0 ok, 1 unexpected error, 2 usage error, 3 not allowed (401/403),
4 conflict (409, e.g. wrong order state), 5 not found, 6 invalid request (422),
7 API unreachable.
"""

import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from vendcraft_cli import __version__
from vendcraft_cli.client import (
    DEFAULT_API_URL,
    ApiError,
    ConnectionFailedError,
    Identity,
    VendcraftClient,
)

app = typer.Typer(
    help="Scan, recommend and change Azure / Entra tenants through Vendcraft's guardrails.",
    no_args_is_help=True,
)
tenants_app = typer.Typer(help="Managed tenants.", no_args_is_help=True)
products_app = typer.Typer(help="Catalog products.", no_args_is_help=True)
findings_app = typer.Typer(help="Scanner findings.", no_args_is_help=True)
orders_app = typer.Typer(help="Propose, follow and decide orders.", no_args_is_help=True)
app.add_typer(tenants_app, name="tenants")
app.add_typer(products_app, name="products")
app.add_typer(findings_app, name="findings")
app.add_typer(orders_app, name="orders")

console = Console()
err = Console(stderr=True)


def _can_print(text: str) -> bool:
    encoding = getattr(console.file, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


# Older Windows consoles (cp1252) can't print these; fall back to ASCII.
def symbols() -> tuple[str, str, str]:
    """(status dot, arrow, empty marker)."""
    fancy = ("●", "→", "·")
    return fancy if _can_print("".join(fancy)) else ("*", "->", "-")


EXIT_CODES = {401: 3, 403: 3, 409: 4, 404: 5, 422: 6}

SEVERITY_STYLE = {
    "critical": "bold red",
    "high": "red",
    "medium": "yellow",
    "low": "cyan",
    "info": "dim",
}
STATE_STYLE = {
    "DISPENSED": "green",
    "REVERTED": "cyan",
    "AWAITING_APPROVAL": "yellow",
    "WATCHING": "yellow",
    "ROLLING_BACK": "magenta",
    "ROLLBACK_FAILED": "bold red",
    "PLAN_FAILED": "red",
    "POLICY_FAILED": "red",
    "APPLY_FAILED": "red",
    "VALIDATION_FAILED": "red",
    "REJECTED": "red",
    "CANCELLED": "dim",
}


@dataclass
class Context:
    client_factory: Callable[[], VendcraftClient]
    as_json: bool


# Tests replace this to inject a fake transport.
def make_client(api_url: str, identity: Identity) -> VendcraftClient:
    return VendcraftClient(base_url=api_url, identity=identity)


@app.callback()
def main(
    ctx: typer.Context,
    api_url: str = typer.Option(DEFAULT_API_URL, envvar="VENDCRAFT_API_URL", help="API URL."),
    user: str | None = typer.Option(None, envvar="VENDCRAFT_USER", help="Who you are."),
    roles: str = typer.Option("", envvar="VENDCRAFT_ROLES", help="Comma-separated roles."),
    client_name: str = typer.Option(
        "vendcraft-cli", "--client", envvar="VENDCRAFT_CLIENT", help="Client name."
    ),
    as_json: bool = typer.Option(False, "--json", help="Print raw JSON (for scripts)."),
) -> None:
    identity = Identity(
        user=user,
        roles=tuple(r.strip() for r in roles.split(",") if r.strip()),
        client=client_name,
    )
    ctx.obj = Context(lambda: make_client(api_url, identity), as_json)


@contextmanager
def api(ctx: typer.Context) -> Iterator[VendcraftClient]:
    """Open a client and turn API errors into clear messages and exit codes."""
    state: Context = ctx.obj
    client = state.client_factory()
    try:
        yield client
    except ApiError as exc:
        err.print(f"[red]Error {exc.status_code}:[/red] {exc.detail}")
        raise typer.Exit(EXIT_CODES.get(exc.status_code, 1)) from None
    except ConnectionFailedError as exc:
        err.print(f"[red]{exc}[/red]\nIs the stack running? Try [bold]make up[/bold].")
        raise typer.Exit(7) from None
    finally:
        client.close()


def emit(ctx: typer.Context, data: Any, render: Callable[[], None]) -> None:
    if ctx.obj.as_json:
        console.print_json(json.dumps(data, default=str))
    else:
        render()


def short(value: str | None) -> str:
    return (value or "")[:8]


def when(value: str | None) -> str:
    if not value:
        return ""
    return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M")


def styled(value: str, styles: dict[str, str]) -> str:
    style = styles.get(value)
    return f"[{style}]{value}[/{style}]" if style else value


# ---- helpers for option parsing -------------------------------------------------


_DURATION = re.compile(r"^(\d+)([hdw])$")


def parse_expiry(value: str, now: datetime | None = None) -> str:
    """Accept '30d', '12h', '2w' or an ISO date/time; return ISO 8601 UTC."""
    match = _DURATION.match(value.strip())
    base = now or datetime.now(UTC)
    if match:
        amount, unit = int(match.group(1)), match.group(2)
        delta = {"h": timedelta(hours=amount), "d": timedelta(days=amount)}.get(
            unit, timedelta(weeks=amount)
        )
        return (base + delta).isoformat()
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise typer.BadParameter("use a duration like 30d / 12h / 2w, or an ISO date") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.isoformat()


def parse_inputs(pairs: list[str]) -> dict[str, Any]:
    """``key=value`` pairs; values that parse as JSON (numbers, true, lists) keep their type."""
    inputs: dict[str, Any] = {}
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        if not sep or not key:
            raise typer.BadParameter(f"expected key=value, got '{pair}'")
        try:
            inputs[key] = json.loads(raw)
        except json.JSONDecodeError:
            inputs[key] = raw
    return inputs


# ---- top level --------------------------------------------------------------------


@app.command()
def version() -> None:
    """Show the CLI version."""
    console.print(f"vendcraft {__version__}")


@app.command()
def health(ctx: typer.Context) -> None:
    """Show API, database and worker status."""
    with api(ctx) as client:
        data = client.health()

    def render() -> None:
        console.print(f"Vendcraft API v{data['version']} ({data['environment']})")
        for name, component in data["components"].items():
            ok = component["status"] == "ok"
            dot = symbols()[0]
            mark = f"[green]{dot}[/green]" if ok else f"[red]{dot}[/red]"
            console.print(f"  {mark} {name:<9} {component['status']}  {component['detail'] or ''}")

    emit(ctx, data, render)
    if data["status"] != "ok":
        raise typer.Exit(1)


# ---- tenants ------------------------------------------------------------------------


@tenants_app.command("list")
def tenants_list(ctx: typer.Context) -> None:
    """List tenants."""
    with api(ctx) as client:
        rows = client.list_tenants()

    def render() -> None:
        table = Table("ID", "Name", "Entra tenant", "Region", "Consent", "Subscriptions")
        for t in rows:
            table.add_row(
                short(t["id"]),
                t["display_name"],
                t["entra_tenant_id"],
                t["default_region"],
                t["consent_level"],
                str(len(t["subscriptions"])),
            )
        console.print(table)

    emit(ctx, rows, render)


@tenants_app.command("add")
def tenants_add(
    ctx: typer.Context,
    name: str = typer.Option(..., help="Display name, e.g. Contoso."),
    entra_id: str = typer.Option(..., help="Microsoft Entra tenant ID (GUID)."),
    region: str = typer.Option("westus3", help="Default Azure region."),
    subscription: list[str] = typer.Option([], help="Azure subscription ID (repeatable)."),
) -> None:
    """Add a tenant (Admin). Consent is verified separately, never set here."""
    with api(ctx) as client:
        tenant = client.create_tenant(name, entra_id, region, subscription)
    emit(
        ctx,
        tenant,
        lambda: console.print(
            f"Added [bold]{tenant['display_name']}[/bold] ({tenant['id']}), "
            f"consent: {tenant['consent_level']}"
        ),
    )


@tenants_app.command("show")
def tenants_show(ctx: typer.Context, tenant_id: str) -> None:
    """Show one tenant."""
    with api(ctx) as client:
        tenant = client.get_tenant(tenant_id)
    emit(ctx, tenant, lambda: console.print_json(json.dumps(tenant)))


# ---- products -----------------------------------------------------------------------


@products_app.command("list")
def products_list(ctx: typer.Context) -> None:
    """List catalog products."""
    with api(ctx) as client:
        rows = client.list_products()

    def render() -> None:
        table = Table("ID", "Name", "Pillar", "Tier", "Description")
        for p in rows:
            table.add_row(p["id"], p["name"], p["pillar"], p["tier"], p["description"])
        console.print(table)
        if not rows:
            console.print("[dim]The catalog is empty; products arrive in Phase 5.[/dim]")

    emit(ctx, rows, render)


@products_app.command("show")
def products_show(ctx: typer.Context, product_id: str) -> None:
    """Show a product and its versions."""
    with api(ctx) as client:
        product = client.get_product(product_id)
    emit(ctx, product, lambda: console.print_json(json.dumps(product)))


# ---- findings -----------------------------------------------------------------------


@findings_app.command("list")
def findings_list(
    ctx: typer.Context,
    tenant: str | None = typer.Option(None, help="Tenant ID."),
    severity: list[str] = typer.Option([], help="Filter by severity (repeatable)."),
    state: list[str] = typer.Option([], help="Filter by state (repeatable)."),
    limit: int = typer.Option(100, min=1, max=500),
) -> None:
    """List findings, most severe first."""
    with api(ctx) as client:
        rows = client.list_findings(tenant, severity, state, limit)

    def render() -> None:
        table = Table("ID", "Severity", "State", "Source", "Check", "Title", "Resource")
        for f in rows:
            table.add_row(
                short(f["id"]),
                styled(f["severity"], SEVERITY_STYLE),
                f["state"],
                f["source"],
                f["check_id"],
                f["title"],
                f["resource_ref"] or "(tenant)",
            )
        console.print(table)

    emit(ctx, rows, render)


@findings_app.command("show")
def findings_show(ctx: typer.Context, finding_id: str) -> None:
    """Show one finding with its evidence."""
    with api(ctx) as client:
        finding = client.get_finding(finding_id)
    emit(ctx, finding, lambda: console.print_json(json.dumps(finding)))


@findings_app.command("accept-risk")
def findings_accept_risk(
    ctx: typer.Context,
    finding_id: str,
    reason: str = typer.Option(..., help="Why this risk is acceptable for now."),
    expires: str = typer.Option(..., help="30d, 12h, 2w or an ISO date."),
) -> None:
    """Accept a finding's risk until a date (Operator / Admin; never agents)."""
    expires_at = parse_expiry(expires)
    with api(ctx) as client:
        finding = client.accept_risk(finding_id, reason, expires_at)
    emit(
        ctx,
        finding,
        lambda: console.print(
            f"Accepted until {when(finding['accepted_risk_expires_at'])} "
            f"by {finding['accepted_by']}: {finding['title']}"
        ),
    )


# ---- orders -------------------------------------------------------------------------


def _order_table(rows: list[dict[str, Any]]) -> Table:
    table = Table("ID", "State", "Product", "Tenant", "Origin", "Created by", "Created")
    for o in rows:
        origin = o["origin"] + (f" ({o['origin_client']})" if o.get("origin_client") else "")
        table.add_row(
            short(o["id"]),
            styled(o["state"], STATE_STYLE),
            f"{o['product_id']}@{o['product_version']}",
            short(o["tenant_id"]),
            origin,
            o["created_by"],
            when(o["created_at"]),
        )
    return table


@orders_app.command("list")
def orders_list(
    ctx: typer.Context,
    tenant: str | None = typer.Option(None, help="Tenant ID."),
    state: list[str] = typer.Option([], help="Filter by state (repeatable)."),
    limit: int = typer.Option(100, min=1, max=500),
) -> None:
    """List orders, newest first."""
    with api(ctx) as client:
        rows = client.list_orders(tenant, state, limit)
    emit(ctx, rows, lambda: console.print(_order_table(rows)))


@orders_app.command("show")
def orders_show(ctx: typer.Context, order_id: str) -> None:
    """Show an order and its history."""
    with api(ctx) as client:
        order = client.get_order(order_id)
        events = client.order_events(order_id)

    def render() -> None:
        console.print(_order_table([order]))
        for event in events:
            _print_event(event)

    emit(ctx, {"order": order, "events": events}, render)


@orders_app.command("propose")
def orders_propose(
    ctx: typer.Context,
    product: str = typer.Option(..., help="Product ID."),
    tenant: str = typer.Option(..., help="Tenant ID."),
    input_: list[str] = typer.Option([], "--input", "-i", help="key=value (repeatable)."),
    version: str | None = typer.Option(None, help="Product version (default: newest)."),
    subscription: str | None = typer.Option(None, help="Azure subscription ID."),
    finding: str | None = typer.Option(None, help="Finding this order fixes."),
    idempotency_key: str | None = typer.Option(None, help="Makes retries safe."),
    watch: bool = typer.Option(False, help="Follow the order live after proposing."),
) -> None:
    """Propose an order. It is planned and checked before anything changes."""
    inputs = parse_inputs(input_)
    with api(ctx) as client:
        order = client.propose_order(
            product, tenant, inputs, version, subscription, finding, idempotency_key
        )
        emit(
            ctx,
            order,
            lambda: console.print(
                f"Proposed order [bold]{order['id']}[/bold]: {styled(order['state'], STATE_STYLE)}"
            ),
        )
        if watch:
            for event in client.watch_order(order["id"]):
                _print_event(event)


@orders_app.command("approve")
def orders_approve(
    ctx: typer.Context, order_id: str, reason: str = typer.Option("", help="Optional note.")
) -> None:
    """Approve an order (Approvers; not your own order)."""
    with api(ctx) as client:
        order = client.approve_order(order_id, reason)
    emit(ctx, order, lambda: console.print(f"Approved: {styled(order['state'], STATE_STYLE)}"))


@orders_app.command("reject")
def orders_reject(
    ctx: typer.Context, order_id: str, reason: str = typer.Option(..., help="Why.")
) -> None:
    """Reject an order (Approvers). A reason is required."""
    with api(ctx) as client:
        order = client.reject_order(order_id, reason)
    emit(ctx, order, lambda: console.print(f"Rejected: {styled(order['state'], STATE_STYLE)}"))


@orders_app.command("cancel")
def orders_cancel(
    ctx: typer.Context, order_id: str, reason: str = typer.Option("", help="Optional note.")
) -> None:
    """Cancel an order before anything changes in the tenant."""
    with api(ctx) as client:
        order = client.cancel_order(order_id, reason)
    emit(ctx, order, lambda: console.print(f"Cancelled: {styled(order['state'], STATE_STYLE)}"))


def _print_event(event: dict[str, Any]) -> None:
    stamp = datetime.fromisoformat(event["created_at"]).astimezone().strftime("%H:%M:%S")
    _, arrow, empty = symbols()
    from_state = event["from_state"] or empty
    to_state = styled(event["to_state"] or "", STATE_STYLE)
    message = f"  {event['message']}" if event["message"] else ""
    console.print(
        f"{stamp}  {from_state} {arrow} {to_state}  [dim]by {event['actor']}[/dim]{message}"
    )


@orders_app.command("watch")
def orders_watch(ctx: typer.Context, order_id: str) -> None:
    """Follow an order live until it finishes."""
    with api(ctx) as client:
        for event in client.watch_order(order_id):
            if ctx.obj.as_json:
                console.print_json(json.dumps(event))
            else:
                _print_event(event)
