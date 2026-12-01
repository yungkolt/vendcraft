"""Runtime settings, read from environment variables prefixed with ``VENDCRAFT_``."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "ci", "cloud"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VENDCRAFT_", env_file=".env", extra="ignore")

    env: Environment = "local"
    database_url: str = "postgresql+psycopg://vendcraft:vendcraft@localhost:5432/vendcraft"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    # A worker that hasn't written a heartbeat for this long is reported as stale.
    worker_stale_after_seconds: int = 30

    @property
    def diagnostics_enabled(self) -> bool:
        """Unauthenticated diagnostics endpoints only exist on a developer machine."""
        return self.env == "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()
