"""Local-only diagnostics: enqueue a ping job and read it back.

Proves the API → Postgres queue → worker → Postgres round trip in Phase 1.
These routes return 404 outside ``VENDCRAFT_ENV=local`` because they are not
authenticated yet (operator auth arrives in Phase 8).
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vendcraft_api.config import Settings, get_settings
from vendcraft_api.db import get_session
from vendcraft_api.models import Job

PING_JOB_KIND = "diagnostics.ping"


def require_diagnostics(settings: Settings = Depends(get_settings)) -> None:  # noqa: B008
    if not settings.diagnostics_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)


router = APIRouter(
    prefix="/api/v1/diagnostics",
    tags=["diagnostics"],
    dependencies=[Depends(require_diagnostics)],
)


class JobOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    attempts: int
    result: dict[str, Any] | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_job(cls, job: Job) -> "JobOut":
        return cls(
            id=job.id,
            kind=job.kind,
            status=job.status,
            attempts=job.attempts,
            result=job.result,
            last_error=job.last_error,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


@router.post(
    "/ping",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobOut,
    summary="Enqueue a ping job for the worker",
)
def enqueue_ping(session: Session = Depends(get_session)) -> JobOut:  # noqa: B008
    job = Job(kind=PING_JOB_KIND, payload={})
    session.add(job)
    session.commit()
    session.refresh(job)
    return JobOut.from_job(job)


@router.get("/jobs/{job_id}", response_model=JobOut, summary="Read a job's status")
def get_job(job_id: uuid.UUID, session: Session = Depends(get_session)) -> JobOut:  # noqa: B008
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found")
    return JobOut.from_job(job)
