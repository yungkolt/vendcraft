from datetime import UTC, datetime, timedelta

from vendcraft_api.health import HeartbeatInfo, get_health_probe

from .conftest import make_client


class FakeProbe:
    def __init__(self, db_ok: bool, heartbeat: HeartbeatInfo | None) -> None:
        self._db_ok = db_ok
        self._heartbeat = heartbeat

    def database_ok(self) -> bool:
        return self._db_ok

    def latest_worker_heartbeat(self) -> HeartbeatInfo | None:
        return self._heartbeat


def _get_health(probe: FakeProbe) -> dict[str, object]:
    client = make_client(env="ci")
    client.app.dependency_overrides[get_health_probe] = lambda: probe  # type: ignore[attr-defined]
    response = client.get("/healthz")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def _heartbeat(seconds_ago: int) -> HeartbeatInfo:
    return HeartbeatInfo("worker-1", "0.1.0", datetime.now(UTC) - timedelta(seconds=seconds_ago))


def test_livez() -> None:
    assert make_client().get("/livez").json() == {"status": "ok"}


def test_all_healthy() -> None:
    body = _get_health(FakeProbe(db_ok=True, heartbeat=_heartbeat(2)))
    assert body["status"] == "ok"
    components = body["components"]
    assert isinstance(components, dict)
    assert components["worker"]["status"] == "ok"
    assert "worker-1" in components["worker"]["detail"]


def test_database_down_marks_worker_unknown() -> None:
    body = _get_health(FakeProbe(db_ok=False, heartbeat=None))
    assert body["status"] == "degraded"
    components = body["components"]
    assert isinstance(components, dict)
    assert components["database"]["status"] == "down"
    assert components["worker"]["status"] == "unknown"


def test_no_worker_checked_in() -> None:
    body = _get_health(FakeProbe(db_ok=True, heartbeat=None))
    assert body["status"] == "degraded"
    components = body["components"]
    assert isinstance(components, dict)
    assert components["worker"]["status"] == "down"


def test_stale_worker_is_degraded() -> None:
    body = _get_health(FakeProbe(db_ok=True, heartbeat=_heartbeat(300)))
    components = body["components"]
    assert isinstance(components, dict)
    assert components["worker"]["status"] == "degraded"
