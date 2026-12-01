"""Worker settings, read from environment variables prefixed with ``VENDCRAFT_``."""

import socket
import uuid

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_worker_id() -> str:
    return f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VENDCRAFT_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://vendcraft:vendcraft@localhost:5432/vendcraft"
    worker_id: str = Field(default_factory=_default_worker_id)
    # Seconds to sleep when the queue is empty.
    poll_interval_seconds: float = 2.0
    heartbeat_interval_seconds: float = 10.0
    # A job locked longer than this is assumed abandoned (worker crashed) and is requeued.
    job_lock_timeout_seconds: int = 3600
    # Base for exponential retry backoff: delay = base * 2 ** (attempt - 1).
    retry_backoff_seconds: int = 15
    # Phase 6 sets this per job type; DRY_RUN stays on until the operator turns it off.
    dry_run: bool = True
