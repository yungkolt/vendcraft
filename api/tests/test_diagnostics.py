import uuid

import pytest
from fastapi.testclient import TestClient

from .conftest import make_client


@pytest.mark.parametrize("env", ["ci", "cloud"])
def test_diagnostics_hidden_outside_local(env: str) -> None:
    client = make_client(env=env, auth_mode="entra" if env == "cloud" else "dev")
    assert client.post("/api/v1/diagnostics/ping").status_code == 404
    assert client.get(f"/api/v1/diagnostics/jobs/{uuid.uuid4()}").status_code == 404


@pytest.mark.integration
def test_ping_enqueues_a_job(db_client: TestClient) -> None:
    created = db_client.post("/api/v1/diagnostics/ping")
    assert created.status_code == 202
    job = created.json()
    assert job["kind"] == "diagnostics.ping"
    assert job["status"] == "queued"

    fetched = db_client.get(f"/api/v1/diagnostics/jobs/{job['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == job["id"]


@pytest.mark.integration
def test_unknown_job_is_404(db_client: TestClient) -> None:
    assert db_client.get(f"/api/v1/diagnostics/jobs/{uuid.uuid4()}").status_code == 404
