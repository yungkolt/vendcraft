"""State machines for orders and findings.

These are pure data + functions with no database or framework imports, so the
rules can be read in one place and tested exhaustively. The names match the
shared vocabulary in CONTRIBUTING.md and must stay identical everywhere.

Order lifecycle (ADR 0004, ADR 0005):

    DRAFT → PLANNING → PLANNED → POLICY_CHECK → COST_CHECK
          → [AWAITING_APPROVAL] → APPLYING → VALIDATING → [WATCHING] → DISPENSED

    failures:  PLAN_FAILED | POLICY_FAILED | APPLY_FAILED | VALIDATION_FAILED
    stopped:   REJECTED | CANCELLED
    rollback:  … → ROLLING_BACK → REVERTED   (or ROLLBACK_FAILED → retry)
    day-2:     DISPENSED → DRIFTED | EXPIRING → DESTROYING → DESTROYED

A cost check that exceeds the tenant's budget is a gate failure and ends in
POLICY_FAILED: the budget is a policy like any other.
"""

from collections.abc import Mapping
from enum import StrEnum


class OrderState(StrEnum):
    DRAFT = "DRAFT"
    PLANNING = "PLANNING"
    PLANNED = "PLANNED"
    POLICY_CHECK = "POLICY_CHECK"
    COST_CHECK = "COST_CHECK"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPLYING = "APPLYING"
    VALIDATING = "VALIDATING"
    WATCHING = "WATCHING"
    DISPENSED = "DISPENSED"
    PLAN_FAILED = "PLAN_FAILED"
    POLICY_FAILED = "POLICY_FAILED"
    APPLY_FAILED = "APPLY_FAILED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    ROLLING_BACK = "ROLLING_BACK"
    ROLLBACK_FAILED = "ROLLBACK_FAILED"
    REVERTED = "REVERTED"
    DRIFTED = "DRIFTED"
    EXPIRING = "EXPIRING"
    DESTROYING = "DESTROYING"
    DESTROYED = "DESTROYED"


class OrderOrigin(StrEnum):
    OPERATOR = "operator"
    AGENT = "agent"
    SCHEDULE = "schedule"
    REVERT = "revert"
    AUTO_ROLLBACK = "auto_rollback"


class FindingState(StrEnum):
    OPEN = "OPEN"
    FIX_PROPOSED = "FIX_PROPOSED"
    FIX_IN_PROGRESS = "FIX_IN_PROGRESS"
    RESOLVED = "RESOLVED"
    ACCEPTED_RISK = "ACCEPTED_RISK"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


_O = OrderState

# Every state that hasn't started changing anything can still be cancelled.
_CANCELLABLE = frozenset(
    {_O.DRAFT, _O.PLANNING, _O.PLANNED, _O.POLICY_CHECK, _O.COST_CHECK, _O.AWAITING_APPROVAL}
)

_BASE_ORDER_TRANSITIONS: Mapping[OrderState, frozenset[OrderState]] = {
    _O.DRAFT: frozenset({_O.PLANNING}),
    _O.PLANNING: frozenset({_O.PLANNED, _O.PLAN_FAILED}),
    _O.PLANNED: frozenset({_O.POLICY_CHECK}),
    _O.POLICY_CHECK: frozenset({_O.COST_CHECK, _O.POLICY_FAILED}),
    # No approval needed → straight to APPLYING. Over budget → POLICY_FAILED.
    _O.COST_CHECK: frozenset({_O.AWAITING_APPROVAL, _O.APPLYING, _O.POLICY_FAILED}),
    _O.AWAITING_APPROVAL: frozenset({_O.APPLYING, _O.REJECTED}),
    _O.APPLYING: frozenset({_O.VALIDATING, _O.APPLY_FAILED}),
    # Products with a watch window go to WATCHING (ADR 0005).
    _O.VALIDATING: frozenset({_O.WATCHING, _O.DISPENSED, _O.VALIDATION_FAILED}),
    _O.WATCHING: frozenset({_O.DISPENSED, _O.ROLLING_BACK}),
    _O.DISPENSED: frozenset({_O.DRIFTED, _O.EXPIRING, _O.DESTROYING, _O.ROLLING_BACK}),
    # A partly applied or badly behaving change can be undone or torn down.
    _O.APPLY_FAILED: frozenset({_O.ROLLING_BACK, _O.DESTROYING}),
    _O.VALIDATION_FAILED: frozenset({_O.ROLLING_BACK, _O.DESTROYING}),
    _O.ROLLING_BACK: frozenset({_O.REVERTED, _O.ROLLBACK_FAILED}),
    # A failed rollback needs a human; they can retry it or tear the change down.
    _O.ROLLBACK_FAILED: frozenset({_O.ROLLING_BACK, _O.DESTROYING}),
    # Drift is reconciled (back to DISPENSED), undone, or the item expires.
    _O.DRIFTED: frozenset({_O.DISPENSED, _O.ROLLING_BACK, _O.EXPIRING, _O.DESTROYING}),
    # Expiry can be extended (back to DISPENSED) during the grace period.
    _O.EXPIRING: frozenset({_O.DISPENSED, _O.DESTROYING}),
    _O.DESTROYING: frozenset({_O.DESTROYED, _O.APPLY_FAILED}),
    # Terminal states: start a new order instead.
    _O.PLAN_FAILED: frozenset(),
    _O.POLICY_FAILED: frozenset(),
    _O.REJECTED: frozenset(),
    _O.CANCELLED: frozenset(),
    _O.REVERTED: frozenset(),
    _O.DESTROYED: frozenset(),
}

ORDER_TRANSITIONS: Mapping[OrderState, frozenset[OrderState]] = {
    state: targets | ({_O.CANCELLED} if state in _CANCELLABLE else frozenset())
    for state, targets in _BASE_ORDER_TRANSITIONS.items()
}

TERMINAL_ORDER_STATES = frozenset(s for s, t in ORDER_TRANSITIONS.items() if not t)

# States in which a change exists (or may exist) in the tenant.
ORDER_STATES_WITH_LIVE_CHANGES = frozenset(
    {
        _O.APPLYING,
        _O.VALIDATING,
        _O.WATCHING,
        _O.DISPENSED,
        _O.APPLY_FAILED,
        _O.VALIDATION_FAILED,
        _O.ROLLING_BACK,
        _O.ROLLBACK_FAILED,
        _O.DRIFTED,
        _O.EXPIRING,
        _O.DESTROYING,
    }
)

_F = FindingState

FINDING_TRANSITIONS: Mapping[FindingState, frozenset[FindingState]] = {
    # A rescan can resolve a finding at any time (someone fixed it by hand).
    _F.OPEN: frozenset({_F.FIX_PROPOSED, _F.ACCEPTED_RISK, _F.NOT_APPLICABLE, _F.RESOLVED}),
    # The fix order was rejected/cancelled → OPEN again.
    _F.FIX_PROPOSED: frozenset({_F.FIX_IN_PROGRESS, _F.OPEN, _F.RESOLVED}),
    _F.FIX_IN_PROGRESS: frozenset({_F.RESOLVED, _F.OPEN}),
    # Reappearing on a later scan is a regression.
    _F.RESOLVED: frozenset({_F.OPEN}),
    # Accepted risk expires or is revoked → OPEN.
    _F.ACCEPTED_RISK: frozenset({_F.OPEN, _F.RESOLVED}),
    _F.NOT_APPLICABLE: frozenset({_F.OPEN}),
}


class IllegalTransitionError(ValueError):
    def __init__(self, kind: str, current: str, target: str) -> None:
        super().__init__(f"{kind} cannot move from {current} to {target}")
        self.kind = kind
        self.current = current
        self.target = target


def can_transition_order(current: OrderState, target: OrderState) -> bool:
    return target in ORDER_TRANSITIONS[current]


def check_order_transition(current: OrderState, target: OrderState) -> None:
    if not can_transition_order(current, target):
        raise IllegalTransitionError("order", current, target)


def can_transition_finding(current: FindingState, target: FindingState) -> bool:
    return target in FINDING_TRANSITIONS[current]


def check_finding_transition(current: FindingState, target: FindingState) -> None:
    if not can_transition_finding(current, target):
        raise IllegalTransitionError("finding", current, target)
