import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from vendcraft_api.auth import Action, Principal, require
from vendcraft_api.db import get_session
from vendcraft_api.domain.states import FindingState, Severity
from vendcraft_api.models import Finding
from vendcraft_api.schemas import AcceptRisk, FindingOut
from vendcraft_api.services.findings import transition_finding

router = APIRouter(prefix="/api/v1/findings", tags=["findings"])

# Most severe first, consistently across pages.
_SEVERITY_RANK = case(
    {s.value: rank for rank, s in enumerate(reversed(Severity))}, value=Finding.severity
)


@router.get("", response_model=list[FindingOut], summary="List findings")
def list_findings(
    tenant_id: uuid.UUID | None = None,
    severity: list[Severity] | None = Query(default=None),
    state: list[FindingState] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> list[Finding]:
    query = select(Finding)
    if tenant_id is not None:
        query = query.where(Finding.tenant_id == tenant_id)
    if severity:
        query = query.where(Finding.severity.in_([s.value for s in severity]))
    if state:
        query = query.where(Finding.state.in_([s.value for s in state]))
    query = query.order_by(_SEVERITY_RANK, Finding.last_seen_at.desc(), Finding.id)
    return list(session.scalars(query.limit(limit).offset(offset)))


@router.get("/{finding_id}", response_model=FindingOut, summary="Get a finding")
def get_finding(
    finding_id: uuid.UUID,
    _: Principal = require(Action.READ),
    session: Session = Depends(get_session),
) -> Finding:
    finding = session.get(Finding, finding_id)
    if finding is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "finding not found")
    return finding


@router.post(
    "/{finding_id}/accept-risk",
    response_model=FindingOut,
    summary="Accept the risk of a finding until a date",
    description="Needs a reason and a future expiry. Agents can't accept risk.",
)
def accept_risk(
    finding_id: uuid.UUID,
    body: AcceptRisk,
    principal: Principal = require(Action.ACCEPT_RISK),
    session: Session = Depends(get_session),
) -> Finding:
    finding = transition_finding(
        session,
        finding_id,
        FindingState.ACCEPTED_RISK,
        actor=principal.id,
        reason=body.reason,
        expires_at=body.expires_at,
    )
    session.commit()
    session.refresh(finding)
    return finding
