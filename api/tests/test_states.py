"""Exhaustive tests for the order and finding state machines."""

from collections import deque
from itertools import pairwise, product

import pytest

from vendcraft_api.domain.states import (
    FINDING_TRANSITIONS,
    ORDER_STATES_WITH_LIVE_CHANGES,
    ORDER_TRANSITIONS,
    TERMINAL_ORDER_STATES,
    FindingState,
    IllegalTransitionError,
    OrderState,
    can_transition_order,
    check_finding_transition,
    check_order_transition,
)

OS = OrderState
FS = FindingState


def reachable(start: OrderState) -> set[OrderState]:
    seen = {start}
    queue = deque([start])
    while queue:
        for nxt in ORDER_TRANSITIONS[queue.popleft()]:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


# ---- structure ---------------------------------------------------------------


def test_every_order_state_has_a_rule() -> None:
    assert set(ORDER_TRANSITIONS) == set(OrderState)


def test_every_finding_state_has_a_rule() -> None:
    assert set(FINDING_TRANSITIONS) == set(FindingState)


def test_every_order_state_is_reachable_from_draft() -> None:
    assert reachable(OS.DRAFT) == set(OrderState)


def test_terminal_states() -> None:
    assert {
        OS.PLAN_FAILED,
        OS.POLICY_FAILED,
        OS.REJECTED,
        OS.CANCELLED,
        OS.REVERTED,
        OS.DESTROYED,
    } == TERMINAL_ORDER_STATES


def test_no_self_transitions() -> None:
    for state, targets in ORDER_TRANSITIONS.items():
        assert state not in targets
    for fstate, ftargets in FINDING_TRANSITIONS.items():
        assert fstate not in ftargets


def test_every_non_terminal_order_state_can_reach_a_terminal_state() -> None:
    for state in set(OrderState) - TERMINAL_ORDER_STATES:
        assert reachable(state) & TERMINAL_ORDER_STATES, state


# ---- the guardrails, stated as tests ------------------------------------------


@pytest.mark.parametrize(
    "state",
    [OS.DRAFT, OS.PLANNING, OS.PLANNED, OS.POLICY_CHECK, OS.COST_CHECK, OS.AWAITING_APPROVAL],
)
def test_cancellable_before_anything_changes(state: OrderState) -> None:
    assert can_transition_order(state, OS.CANCELLED)


@pytest.mark.parametrize("state", sorted(ORDER_STATES_WITH_LIVE_CHANGES))
def test_cannot_cancel_once_changes_may_exist(state: OrderState) -> None:
    # Once something may have changed in the tenant, the way out is rollback or
    # destroy, never a silent "cancel" that leaves changes behind.
    assert not can_transition_order(state, OS.CANCELLED)


def test_apply_is_only_reachable_through_the_gates() -> None:
    sources = {s for s, targets in ORDER_TRANSITIONS.items() if OS.APPLYING in targets}
    assert sources == {OS.COST_CHECK, OS.AWAITING_APPROVAL}


def test_rejected_orders_never_apply() -> None:
    assert OS.APPLYING not in reachable(OS.REJECTED)


def test_policy_failure_is_final() -> None:
    assert reachable(OS.POLICY_FAILED) == {OS.POLICY_FAILED}


def test_watching_can_roll_back_or_settle() -> None:
    assert ORDER_TRANSITIONS[OS.WATCHING] == {OS.DISPENSED, OS.ROLLING_BACK}


@pytest.mark.parametrize(
    "state",
    [OS.WATCHING, OS.DISPENSED, OS.DRIFTED, OS.APPLY_FAILED, OS.VALIDATION_FAILED],
)
def test_live_changes_can_be_undone(state: OrderState) -> None:
    assert can_transition_order(state, OS.ROLLING_BACK)


def test_failed_rollback_needs_a_human_not_a_dead_end() -> None:
    assert ORDER_TRANSITIONS[OS.ROLLBACK_FAILED] == {OS.ROLLING_BACK, OS.DESTROYING}


def test_happy_paths() -> None:
    with_approval_and_watch = [
        OS.DRAFT,
        OS.PLANNING,
        OS.PLANNED,
        OS.POLICY_CHECK,
        OS.COST_CHECK,
        OS.AWAITING_APPROVAL,
        OS.APPLYING,
        OS.VALIDATING,
        OS.WATCHING,
        OS.DISPENSED,
    ]
    for current, target in pairwise(with_approval_and_watch):
        check_order_transition(current, target)
    check_order_transition(OS.COST_CHECK, OS.APPLYING)  # no approval needed
    check_order_transition(OS.VALIDATING, OS.DISPENSED)  # no watch window


def test_auto_rollback_path() -> None:
    for current, target in [
        (OS.WATCHING, OS.ROLLING_BACK),
        (OS.ROLLING_BACK, OS.REVERTED),
    ]:
        check_order_transition(current, target)


# ---- illegal transitions -----------------------------------------------------


def test_every_unlisted_order_transition_is_rejected() -> None:
    for current, target in product(OrderState, OrderState):
        allowed = target in ORDER_TRANSITIONS[current]
        if allowed:
            check_order_transition(current, target)
        else:
            with pytest.raises(IllegalTransitionError):
                check_order_transition(current, target)


def test_every_unlisted_finding_transition_is_rejected() -> None:
    for current, target in product(FindingState, FindingState):
        if target in FINDING_TRANSITIONS[current]:
            check_finding_transition(current, target)
        else:
            with pytest.raises(IllegalTransitionError):
                check_finding_transition(current, target)


def test_error_message_names_both_states() -> None:
    with pytest.raises(IllegalTransitionError, match="DRAFT to APPLYING"):
        check_order_transition(OS.DRAFT, OS.APPLYING)


# ---- findings ----------------------------------------------------------------


def test_any_finding_can_be_resolved_by_a_rescan_except_terminal_dismissals() -> None:
    for state in [FS.OPEN, FS.FIX_PROPOSED, FS.FIX_IN_PROGRESS, FS.ACCEPTED_RISK]:
        check_finding_transition(state, FS.RESOLVED)


def test_resolved_finding_can_regress() -> None:
    check_finding_transition(FS.RESOLVED, FS.OPEN)


def test_accepted_risk_can_lapse() -> None:
    check_finding_transition(FS.ACCEPTED_RISK, FS.OPEN)
