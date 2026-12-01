"""Runtime settings, read from environment variables prefixed with ``VENDCRAFT_``."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "ci", "cloud"]
AuthMode = Literal["dev", "entra"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VENDCRAFT_", env_file=".env", extra="ignore")

    env: Environment = "local"
    database_url: str = "postgresql+psycopg://vendcraft:vendcraft@localhost:5432/vendcraft"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    # A worker that hasn't written a heartbeat for this long is reported as stale.
    worker_stale_after_seconds: int = 30
    # "dev" trusts identity headers and exists only for local development and tests.
    # "entra" validates Microsoft Entra ID tokens (Phase 8).
    auth_mode: AuthMode = "dev"
    # How often the order event stream polls for new events, and how long one
    # stream may stay open before the client must reconnect.
    event_stream_poll_seconds: float = 1.0
    event_stream_max_seconds: float = 900.0

    @model_validator(mode="after")
    def _dev_auth_never_in_the_cloud(self) -> Self:
        if self.auth_mode == "dev" and self.env == "cloud":
            raise ValueError("auth_mode 'dev' trusts request headers and is not allowed in cloud")
        return self

    @property
    def diagnostics_enabled(self) -> bool:
        """Unauthenticated diagnostics endpoints only exist on a developer machine."""
        return self.env == "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()
