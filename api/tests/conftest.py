import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from vendcraft_api.config import Settings, get_settings
from vendcraft_api.main import create_app

TEST_DATABASE_URL = os.environ.get("VENDCRAFT_TEST_DATABASE_URL")


def make_client(**settings_overrides: object) -> TestClient:
    app = create_app()
    settings = Settings(**settings_overrides)  # type: ignore[arg-type]
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


@pytest.fixture
def db_client() -> Iterator[TestClient]:
    """A client wired to a real, already-migrated Postgres. Skipped when none is configured."""
    if not TEST_DATABASE_URL:
        pytest.skip("VENDCRAFT_TEST_DATABASE_URL not set")
    os.environ["VENDCRAFT_DATABASE_URL"] = TEST_DATABASE_URL
    get_settings.cache_clear()
    from vendcraft_api import db

    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    with make_client(env="local", database_url=TEST_DATABASE_URL) as client:
        yield client
