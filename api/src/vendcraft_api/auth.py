"""Who is calling, and what they may do.

Roles map to Entra app roles (Phase 8). Until then, ``auth_mode="dev"`` reads
the caller from request headers so the API and its rules can be built and
tested; that mode is refused at startup when ``env=cloud``.

The rules that make Vendcraft safe for agents live here and are enforced on
every request, whatever client is calling:

* An **agent** may read and *propose*. It can cancel only its own orders. It
  can never approve, reject, manage tenants or accept risk.
* The agent role **caps** a caller: a principal holding ``Vendcraft.Agent``
  gets only agent permissions, even if it also holds other roles.
* **Two-person rule:** nobody approves their own order, except revert orders
  (ADR 0004: undoing a change must be fast in an incident).
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from fastapi import Depends, Header, HTTPException, status

from vendcraft_api.config import Settings, get_settings


class Role(StrEnum):
    OPERATOR = "Vendcraft.Operator"
    APPROVER = "Vendcraft.Approver"
    ADMIN = "Vendcraft.Admin"
    AGENT = "Vendcraft.Agent"


class Action(StrEnum):
    READ = "read"
    CREATE_ORDER = "create_order"
    CANCEL_ORDER = "cancel_order"
    DECIDE_ORDER = "decide_order"  # approve or reject
    ACCEPT_RISK = "accept_risk"
    MANAGE_TENANTS = "manage_tenants"


ROLE_PERMISSIONS: dict[Role, frozenset[Action]] = {
    Role.AGENT: frozenset({Action.READ, Action.CREATE_ORDER, Action.CANCEL_ORDER}),
    Role.OPERATOR: frozenset(
        {Action.READ, Action.CREATE_ORDER, Action.CANCEL_ORDER, Action.ACCEPT_RISK}
    ),
    Role.APPROVER: frozenset({Action.READ, Action.DECIDE_ORDER}),
    Role.ADMIN: frozenset(
        {
            Action.READ,
            Action.CREATE_ORDER,
            Action.CANCEL_ORDER,
            Action.ACCEPT_RISK,
            Action.MANAGE_TENANTS,
        }
    ),
}


@dataclass(frozen=True)
class Principal:
    id: str
    roles: frozenset[Role] = field(default_factory=frozenset)
    # The MCP client or tool name, required for agents.
    client: str | None = None

    @property
    def is_agent(self) -> bool:
        return Role.AGENT in self.roles

    @property
    def permissions(self) -> frozenset[Action]:
        if self.is_agent:
            return ROLE_PERMISSIONS[Role.AGENT]
        granted: set[Action] = set()
        for role in self.roles:
            granted |= ROLE_PERMISSIONS[role]
        return frozenset(granted)

    def can(self, action: Action) -> bool:
        return action in self.permissions


def _parse_roles(raw: str) -> frozenset[Role]:
    roles: set[Role] = set()
    for part in raw.split(","):
        name = part.strip()
        if not name:
            continue
        try:
            roles.add(Role(name))
        except ValueError:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"unknown role '{name}'") from None
    return frozenset(roles)


def get_principal(
    settings: Settings = Depends(get_settings),
    x_vendcraft_user: str | None = Header(default=None),
    x_vendcraft_roles: str = Header(default=""),
    x_vendcraft_client: str | None = Header(default=None),
) -> Principal:
    if settings.auth_mode != "dev":
        # Entra token validation lands in Phase 8; fail closed until then.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required")
    if not x_vendcraft_user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "X-Vendcraft-User header required")
    principal = Principal(
        id=x_vendcraft_user.strip(),
        roles=_parse_roles(x_vendcraft_roles),
        client=(x_vendcraft_client or "").strip() or None,
    )
    if principal.is_agent and not principal.client:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "agents must identify their client (X-Vendcraft-Client)"
        )
    return principal


def require(action: Action) -> Any:  # FastAPI Depends marker
    """Dependency that returns the caller if they may perform ``action``, else 403."""

    def _check(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.can(action):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"{'agents' if principal.is_agent else 'your roles'} may not {action.value}",
            )
        return principal

    return Depends(_check)
