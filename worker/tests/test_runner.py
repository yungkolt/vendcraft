import uuid
from datetime import datetime
from typing import Any

import pytest

from vendcraft_worker.config import WorkerSettings
from vendcraft_worker.handlers import PermanentJobError
from vendcraft_worker.queue import ClaimedJob
from vendcraft_worker.runner import Worker


class FakeQueue:
    def __init__(self, jobs: list[ClaimedJob] | None = None) -> None:
        self.jobs = list(jobs or [])
        self.completed: dict[uuid.UUID, dict[str, Any]] = {}
        self.failed: list[tuple[uuid.UUID, str, int | None]] = []
        self.heartbeats = 0
        self.requeue_calls = 0

    def claim(self, worker_id: str) -> ClaimedJob | None:
        return self.jobs.pop(0) if self.jobs else None

    def complete(self, job_id: uuid.UUID, result: dict[str, Any]) -> None:
        self.completed[job_id] = result

    def fail(self, job: ClaimedJob, error: str, *, retry_in_seconds: int | None) -> None:
        self.failed.append((job.id, error, retry_in_seconds))

    def requeue_stale(self, lock_timeout_seconds: int) -> int:
        self.requeue_calls += 1
        return 0

    def heartbeat(self, worker_id: str, hostname: str, version: str, started_at: datetime) -> None:
        self.heartbeats += 1


def job(kind: str = "test.ok", attempts: int = 1, max_attempts: int = 3) -> ClaimedJob:
    return ClaimedJob(uuid.uuid4(), kind, {"x": 1}, attempts, max_attempts)


def settings() -> WorkerSettings:
    return WorkerSettings(
        worker_id="w-test", heartbeat_interval_seconds=10, retry_backoff_seconds=15
    )


def ok_handler(payload: dict[str, Any]) -> dict[str, Any]:
    return {"echo": payload}


def boom_handler(payload: dict[str, Any]) -> dict[str, Any]:
    raise RuntimeError("transient")


def bad_payload_handler(payload: dict[str, Any]) -> dict[str, Any]:
    raise PermanentJobError("bad payload")


HANDLERS = {"test.ok": ok_handler, "test.boom": boom_handler, "test.bad": bad_payload_handler}


def test_empty_queue_returns_false() -> None:
    worker = Worker(FakeQueue(), settings(), HANDLERS)
    assert worker.run_once() is False


def test_success_records_result() -> None:
    j = job()
    queue = FakeQueue([j])
    assert Worker(queue, settings(), HANDLERS).run_once() is True
    assert queue.completed[j.id] == {"echo": {"x": 1}}
    assert queue.failed == []


def test_transient_failure_is_retried_with_backoff() -> None:
    j = job("test.boom", attempts=2)
    queue = FakeQueue([j])
    Worker(queue, settings(), HANDLERS).run_once()
    (job_id, error, delay) = queue.failed[0]
    assert job_id == j.id
    assert "RuntimeError: transient" in error
    assert delay == 30  # 15 * 2 ** (2 - 1)


def test_permanent_failure_is_not_retried() -> None:
    queue = FakeQueue([job("test.bad")])
    Worker(queue, settings(), HANDLERS).run_once()
    assert queue.failed[0][2] is None


def test_unknown_kind_fails_permanently() -> None:
    queue = FakeQueue([job("does.not.exist")])
    Worker(queue, settings(), HANDLERS).run_once()
    assert queue.failed[0][2] is None
    assert "no handler" in queue.failed[0][1]


def test_heartbeat_is_rate_limited() -> None:
    now = [100.0]
    queue = FakeQueue()
    worker = Worker(queue, settings(), HANDLERS, clock=lambda: now[0])
    worker.maybe_heartbeat()
    now[0] += 5
    worker.maybe_heartbeat()
    assert queue.heartbeats == 1
    now[0] += 6
    worker.maybe_heartbeat()
    assert queue.heartbeats == 2
    assert queue.requeue_calls == 2


@pytest.mark.parametrize(("attempts", "expected"), [(1, 15), (2, 30), (3, 60)])
def test_retry_delay_doubles(attempts: int, expected: int) -> None:
    worker = Worker(FakeQueue(), settings(), HANDLERS)
    assert worker.retry_delay(job(attempts=attempts)) == expected
