"""Postgres-backed job queue.

Workers claim jobs with ``SELECT ... FOR UPDATE SKIP LOCKED`` so several
workers can poll the same table without ever picking up the same job, and
without blocking each other. The schema is owned by the API's Alembic
migrations; this module only issues SQL against it.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import Engine, bindparam, text
from sqlalchemy.dialects.postgresql import JSONB


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int

    @property
    def is_last_attempt(self) -> bool:
        return self.attempts >= self.max_attempts


class JobQueue(Protocol):
    def claim(self, worker_id: str) -> ClaimedJob | None: ...

    def complete(self, job_id: uuid.UUID, result: dict[str, Any]) -> None: ...

    def fail(self, job: ClaimedJob, error: str, *, retry_in_seconds: int | None) -> None: ...

    def requeue_stale(self, lock_timeout_seconds: int) -> int: ...

    def heartbeat(
        self, worker_id: str, hostname: str, version: str, started_at: datetime
    ) -> None: ...


_CLAIM_SQL = text(
    """
    UPDATE jobs
       SET status = 'running',
           attempts = attempts + 1,
           locked_at = now(),
           locked_by = :worker_id,
           updated_at = now()
     WHERE id = (
            SELECT id FROM jobs
             WHERE status = 'queued' AND run_after <= now()
             ORDER BY created_at
             FOR UPDATE SKIP LOCKED
             LIMIT 1
           )
    RETURNING id, kind, payload, attempts, max_attempts
    """
)

_COMPLETE_SQL = text(
    """
    UPDATE jobs
       SET status = 'succeeded', result = :result, last_error = NULL,
           locked_at = NULL, locked_by = NULL, updated_at = now()
     WHERE id = :job_id
    """
).bindparams(bindparam("result", type_=JSONB))

_RETRY_SQL = text(
    """
    UPDATE jobs
       SET status = 'queued', last_error = :error,
           run_after = now() + make_interval(secs => :delay),
           locked_at = NULL, locked_by = NULL, updated_at = now()
     WHERE id = :job_id
    """
)

_FAIL_SQL = text(
    """
    UPDATE jobs
       SET status = 'failed', last_error = :error,
           locked_at = NULL, locked_by = NULL, updated_at = now()
     WHERE id = :job_id
    """
)

_REQUEUE_STALE_SQL = text(
    """
    UPDATE jobs
       SET status = 'queued', locked_at = NULL, locked_by = NULL, updated_at = now()
     WHERE status = 'running'
       AND locked_at < now() - make_interval(secs => :timeout)
    """
)

_HEARTBEAT_SQL = text(
    """
    INSERT INTO worker_heartbeats (worker_id, hostname, version, started_at, last_seen_at)
    VALUES (:worker_id, :hostname, :version, :started_at, now())
    ON CONFLICT (worker_id) DO UPDATE
       SET last_seen_at = now(), version = EXCLUDED.version
    """
)


class PostgresJobQueue:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def claim(self, worker_id: str) -> ClaimedJob | None:
        with self._engine.begin() as conn:
            row = conn.execute(_CLAIM_SQL, {"worker_id": worker_id}).mappings().first()
        if row is None:
            return None
        return ClaimedJob(
            id=row["id"],
            kind=row["kind"],
            payload=dict(row["payload"] or {}),
            attempts=row["attempts"],
            max_attempts=row["max_attempts"],
        )

    def complete(self, job_id: uuid.UUID, result: dict[str, Any]) -> None:
        with self._engine.begin() as conn:
            conn.execute(_COMPLETE_SQL, {"job_id": job_id, "result": result})

    def fail(self, job: ClaimedJob, error: str, *, retry_in_seconds: int | None) -> None:
        with self._engine.begin() as conn:
            if retry_in_seconds is not None and not job.is_last_attempt:
                conn.execute(
                    _RETRY_SQL, {"job_id": job.id, "error": error, "delay": retry_in_seconds}
                )
            else:
                conn.execute(_FAIL_SQL, {"job_id": job.id, "error": error})

    def requeue_stale(self, lock_timeout_seconds: int) -> int:
        with self._engine.begin() as conn:
            result = conn.execute(_REQUEUE_STALE_SQL, {"timeout": lock_timeout_seconds})
        return result.rowcount

    def heartbeat(self, worker_id: str, hostname: str, version: str, started_at: datetime) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                _HEARTBEAT_SQL,
                {
                    "worker_id": worker_id,
                    "hostname": hostname,
                    "version": version,
                    "started_at": started_at,
                },
            )
