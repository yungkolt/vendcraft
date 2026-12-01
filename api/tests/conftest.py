import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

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


@pytest.fixture
def db_session() -> Iterator[Session]:
    """A session inside a transaction that is always rolled back.

    Order events and receipts are append-only (DELETE is blocked by a trigger),
    so tests clean up by rolling back rather than deleting.
    """
    if not TEST_DATABASE_URL:
        pytest.skip("VENDCRAFT_TEST_DATABASE_URL not set")
    engine = create_engine(TEST_DATABASE_URL)
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()
    engine.dispose()


@pytest.fixture
def api(db_session: Session) -> Iterator[TestClient]:
    """API client whose requests all run inside the rolled-back test transaction."""
    from contextlib import nullcontext

    from vendcraft_api.db import get_session
    from vendcraft_api.routes.orders import get_session_factory

    app = create_app()
    settings = Settings(
        env="ci",
        auth_mode="dev",
        event_stream_poll_seconds=0.01,
        event_stream_max_seconds=2,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(db_session)
    with TestClient(app) as client:
        yield client
