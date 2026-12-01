"""Queue tests against a real Postgres migrated by the API (`alembic upgrade head`)."""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, create_engine, text

from vendcraft_worker.queue import PostgresJobQueue

pytestmark = pytest.mark.integration


@pytest.fixture
def engine() -> Iterator[Engine]:
    url = os.environ.get("VENDCRAFT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("VENDCRAFT_TEST_DATABASE_URL not set")
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM jobs"))
        conn.execute(text("DELETE FROM worker_heartbeats"))
    yield eng
    eng.dispose()


def enqueue(engine: Engine, kind: str = "test.ok", max_attempts: int = 3) -> uuid.UUID:
    job_id = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO jobs (id, kind, max_attempts) VALUES (:id, :kind, :max)"),
            {"id": job_id, "kind": kind, "max": max_attempts},
        )
    return job_id


def status_of(engine: Engine, job_id: uuid.UUID) -> str:
    with engine.connect() as conn:
        return str(
            conn.execute(
                text("SELECT status FROM jobs WHERE id = :id"), {"id": job_id}
            ).scalar_one()
        )


def test_two_workers_never_claim_the_same_job(engine: Engine) -> None:
    first, second = enqueue(engine), enqueue(engine)
    queue = PostgresJobQueue(engine)

    # Hold a lock on the first job in an open transaction, as a busy worker would.
    with engine.connect() as holder:
        trans = holder.begin()
        locked = holder.execute(
            text("SELECT id FROM jobs ORDER BY created_at LIMIT 1 FOR UPDATE")
        ).scalar_one()
        claimed = queue.claim("worker-b")
        trans.rollback()

    assert claimed is not None
    assert claimed.id != locked
    assert {first, second} >= {claimed.id}


def test_claim_complete_round_trip(engine: Engine) -> None:
    job_id = enqueue(engine)
    queue = PostgresJobQueue(engine)

    job = queue.claim("worker-a")
    assert job is not None
    assert job.id == job_id
    assert job.attempts == 1
    assert status_of(engine, job_id) == "running"

    queue.complete(job_id, {"ok": True})
    assert status_of(engine, job_id) == "succeeded"
    assert queue.claim("worker-a") is None


def test_retry_then_fail_after_max_attempts(engine: Engine) -> None:
    job_id = enqueue(engine, max_attempts=2)
    queue = PostgresJobQueue(engine)

    job = queue.claim("w")
    assert job is not None
    queue.fail(job, "boom", retry_in_seconds=0)
    assert status_of(engine, job_id) == "queued"

    job = queue.claim("w")
    assert job is not None
    assert job.is_last_attempt
    queue.fail(job, "boom again", retry_in_seconds=0)
    assert status_of(engine, job_id) == "failed"


def test_stale_running_job_is_requeued(engine: Engine) -> None:
    job_id = enqueue(engine)
    queue = PostgresJobQueue(engine)
    assert queue.claim("crashed-worker") is not None
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET locked_at = now() - interval '2 hours' WHERE id = :id"),
            {"id": job_id},
        )
    assert queue.requeue_stale(lock_timeout_seconds=3600) == 1
    assert status_of(engine, job_id) == "queued"


def test_heartbeat_upsert(engine: Engine) -> None:
    queue = PostgresJobQueue(engine)
    started = datetime.now(UTC)
    queue.heartbeat("w1", "host", "0.1.0", started)
    queue.heartbeat("w1", "host", "0.1.1", started)
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT worker_id, version FROM worker_heartbeats")).all()
    assert [(r.worker_id, r.version) for r in rows] == [("w1", "0.1.1")]
