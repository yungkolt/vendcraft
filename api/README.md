# vendcraft-api

FastAPI service: tenants, findings, orders and the governed change pipeline.
It owns the database schema (Alembic migrations in `migrations/`).

```bash
uv sync                      # install deps into .venv
uv run alembic upgrade head  # needs Postgres (make up starts one)
uv run uvicorn vendcraft_api.main:app --reload
uv run pytest                # unit tests; integration tests need VENDCRAFT_TEST_DATABASE_URL
uv run ruff check . && uv run mypy
```

Endpoints so far:

| Method | Path | Notes |
|---|---|---|
| GET | `/livez` | Process is running |
| GET | `/healthz` | API, database and worker heartbeat status |
| POST | `/api/v1/diagnostics/ping` | Local only: enqueue a ping job for the worker |
| GET | `/api/v1/diagnostics/jobs/{id}` | Local only: read a job |

OpenAPI docs: http://localhost:8000/docs
