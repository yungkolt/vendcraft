import pytest
from pydantic import ValidationError

from vendcraft_api.auth import Action, Principal, Role
from vendcraft_api.config import Settings


def principal(*roles: Role, client: str | None = None) -> Principal:
    return Principal(id="someone", roles=frozenset(roles), client=client)


def test_agents_can_only_read_propose_and_cancel() -> None:
    agent = principal(Role.AGENT, client="mcp-client")
    assert agent.permissions == {Action.READ, Action.CREATE_ORDER, Action.CANCEL_ORDER}


@pytest.mark.parametrize("extra", [Role.APPROVER, Role.ADMIN, Role.OPERATOR])
def test_agent_role_caps_every_other_role(extra: Role) -> None:
    # A token that is both an agent and an approver must still never approve.
    agent = principal(Role.AGENT, extra, client="mcp-client")
    assert not agent.can(Action.DECIDE_ORDER)
    assert not agent.can(Action.MANAGE_TENANTS)
    assert not agent.can(Action.ACCEPT_RISK)


def test_operators_propose_but_dont_approve() -> None:
    operator = principal(Role.OPERATOR)
    assert operator.can(Action.CREATE_ORDER)
    assert not operator.can(Action.DECIDE_ORDER)


def test_approvers_decide_but_dont_propose() -> None:
    approver = principal(Role.APPROVER)
    assert approver.can(Action.DECIDE_ORDER)
    assert not approver.can(Action.CREATE_ORDER)


def test_admins_manage_tenants_but_dont_approve() -> None:
    admin = principal(Role.ADMIN)
    assert admin.can(Action.MANAGE_TENANTS)
    assert not admin.can(Action.DECIDE_ORDER)


def test_roles_combine_for_humans() -> None:
    both = principal(Role.OPERATOR, Role.APPROVER)
    assert both.can(Action.CREATE_ORDER)
    assert both.can(Action.DECIDE_ORDER)


def test_no_roles_means_no_permissions() -> None:
    assert principal().permissions == frozenset()


def test_dev_auth_is_refused_in_the_cloud() -> None:
    with pytest.raises(ValidationError, match="not allowed in cloud"):
        Settings(env="cloud", auth_mode="dev")
    Settings(env="cloud", auth_mode="entra")  # fine


def test_entra_mode_fails_closed_until_token_validation_exists() -> None:
    from .conftest import make_client

    client = make_client(env="cloud", auth_mode="entra")
    headers = {"X-Vendcraft-User": "admin", "X-Vendcraft-Roles": "Vendcraft.Admin"}
    assert client.get("/api/v1/tenants", headers=headers).status_code == 401
