"""Health checks: is the API up, can it reach Postgres, and is a worker alive?"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from vendcraft_api import __version__
from vendcraft_api.config import Settings, get_settings
from vendcraft_api.db import get_sessionmaker
from vendcraft_api.models import WorkerHeartbeat

ComponentStatus = Literal["ok", "degraded", "down", "unknown"]


@dataclass(frozen=True)
class HeartbeatInfo:
    worker_id: str
    version: str
    last_seen_at: datetime


class HealthProbe(Protocol):
    def database_ok(self) -> bool: ...

    def latest_worker_heartbeat(self) -> HeartbeatInfo | None: ...


class PostgresHealthProbe:
    """Real probe. Any database error counts as 'down' rather than crashing /healthz."""

    def database_ok(self) -> bool:
        try:
            with get_sessionmaker()() as session:
                session.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError:
            return False

    def latest_worker_heartbeat(self) -> HeartbeatInfo | None:
        try:
            with get_sessionmaker()() as session:
                row = session.scalars(
                    select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc()).limit(1)
                ).first()
        except SQLAlchemyError:
            return None
        if row is None:
            return None
        return HeartbeatInfo(row.worker_id, row.version, row.last_seen_at)


def get_health_probe() -> HealthProbe:
    return PostgresHealthProbe()


class Component(BaseModel):
    status: ComponentStatus
    detail: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    time: datetime
    components: dict[str, Component]


router = APIRouter(tags=["health"])


@router.get("/livez", summary="Liveness: the process is running")
def livez() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/healthz", response_model=HealthResponse, summary="API, database and worker status")
def healthz(
    probe: HealthProbe = Depends(get_health_probe),  # noqa: B008 - FastAPI dependency
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> HealthResponse:
    now = datetime.now(UTC)
    components: dict[str, Component] = {"api": Component(status="ok")}

    db_ok = probe.database_ok()
    components["database"] = Component(
        status="ok" if db_ok else "down",
        detail=None if db_ok else "cannot reach Postgres",
    )

    if not db_ok:
        components["worker"] = Component(status="unknown", detail="database unavailable")
    else:
        hb = probe.latest_worker_heartbeat()
        if hb is None:
            components["worker"] = Component(status="down", detail="no worker has checked in")
        else:
            age = (now - hb.last_seen_at).total_seconds()
            fresh = age <= settings.worker_stale_after_seconds
            components["worker"] = Component(
                status="ok" if fresh else "degraded",
                detail=f"{hb.worker_id} v{hb.version}, last seen {int(age)}s ago",
            )

    overall: Literal["ok", "degraded"] = (
        "ok" if all(c.status == "ok" for c in components.values()) else "degraded"
    )
    return HealthResponse(
        status=overall,
        version=__version__,
        environment=settings.env,
        time=now,
        components=components,
    )
