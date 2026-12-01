"""The worker loop: heartbeat, recover stale jobs, claim, dispatch, record the outcome."""

import logging
import socket
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from vendcraft_worker import __version__
from vendcraft_worker.config import WorkerSettings
from vendcraft_worker.handlers import HANDLERS, Handler, PermanentJobError, get_handler
from vendcraft_worker.queue import ClaimedJob, JobQueue

log = logging.getLogger(__name__)

# Keep stored error text bounded; full tracebacks go to the logs.
MAX_ERROR_LENGTH = 4000


class Worker:
    def __init__(
        self,
        queue: JobQueue,
        settings: WorkerSettings,
        handlers: Mapping[str, Handler] = HANDLERS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._queue = queue
        self._settings = settings
        self._handlers = handlers
        self._clock = clock
        self._started_at = datetime.now(UTC)
        self._last_heartbeat: float | None = None

    def maybe_heartbeat(self) -> None:
        now = self._clock()
        due = (
            self._last_heartbeat is None
            or now - self._last_heartbeat >= self._settings.heartbeat_interval_seconds
        )
        if not due:
            return
        self._queue.heartbeat(
            self._settings.worker_id, socket.gethostname(), __version__, self._started_at
        )
        recovered = self._queue.requeue_stale(self._settings.job_lock_timeout_seconds)
        if recovered:
            log.warning("requeued %d stale job(s) whose worker stopped responding", recovered)
        self._last_heartbeat = now

    def retry_delay(self, job: ClaimedJob) -> int:
        return int(self._settings.retry_backoff_seconds * 2 ** max(job.attempts - 1, 0))

    def run_once(self) -> bool:
        """Process at most one job. Returns True if a job was claimed."""
        job = self._queue.claim(self._settings.worker_id)
        if job is None:
            return False

        log.info("claimed job id=%s kind=%s attempt=%d", job.id, job.kind, job.attempts)
        try:
            handler = get_handler(job.kind, self._handlers)
            result = handler(job.payload)
        except PermanentJobError as exc:
            log.error("job id=%s failed permanently: %s", job.id, exc)
            self._queue.fail(job, str(exc)[:MAX_ERROR_LENGTH], retry_in_seconds=None)
        except Exception as exc:
            delay = self.retry_delay(job)
            log.exception(
                "job id=%s failed (attempt %d/%d)", job.id, job.attempts, job.max_attempts
            )
            self._queue.fail(
                job, f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH], retry_in_seconds=delay
            )
        else:
            self._queue.complete(job.id, result)
            log.info("job id=%s succeeded", job.id)
        return True

    def run_forever(self, stop: threading.Event) -> None:
        log.info("worker %s v%s started", self._settings.worker_id, __version__)
        while not stop.is_set():
            try:
                self.maybe_heartbeat()
                worked = self.run_once()
            except Exception:
                # Database blips must not kill the worker; back off and try again.
                log.exception("worker loop error; retrying after poll interval")
                worked = False
            if not worked:
                stop.wait(self._settings.poll_interval_seconds)
        log.info("worker %s stopped", self._settings.worker_id)
