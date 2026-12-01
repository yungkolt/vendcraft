"""Finding lifecycle operations. All state changes go through :func:`transition_finding`."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from vendcraft_api.domain.states import FindingState, check_finding_transition
from vendcraft_api.models import Finding


class FindingNotFoundError(LookupError):
    pass


class AcceptedRiskError(ValueError):
    """Accepting a risk needs an owner, a reason and a future expiry."""


def transition_finding(
    session: Session,
    finding_id: uuid.UUID,
    target: FindingState,
    *,
    actor: str,
    reason: str | None = None,
    expires_at: datetime | None = None,
    now: datetime | None = None,
) -> Finding:
    finding = session.scalars(
        select(Finding).where(Finding.id == finding_id).with_for_update()
    ).first()
    if finding is None:
        raise FindingNotFoundError(str(finding_id))

    check_finding_transition(FindingState(finding.state), target)

    if target is FindingState.ACCEPTED_RISK:
        current_time = now or datetime.now(UTC)
        if not reason or not reason.strip():
            raise AcceptedRiskError("a reason is required to accept a risk")
        if expires_at is None or expires_at <= current_time:
            raise AcceptedRiskError("accepted risk needs an expiry in the future")
        finding.accepted_risk_reason = reason.strip()
        finding.accepted_risk_expires_at = expires_at
        finding.accepted_by = actor
    elif finding.state == FindingState.ACCEPTED_RISK.value:
        # Leaving ACCEPTED_RISK clears the exception so it can't be reused silently.
        finding.accepted_risk_reason = None
        finding.accepted_risk_expires_at = None
        finding.accepted_by = None

    finding.state = target.value
    session.flush()
    return finding
