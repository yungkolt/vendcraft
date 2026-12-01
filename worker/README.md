# vendcraft-worker

Runs background jobs from the Postgres queue: scans, Terraform plans/applies,
Pester and Maester runs. Phase 1 only handles `diagnostics.ping`, which
reports the tool versions baked into the image.

## How the queue works

- The API inserts rows into `jobs` (schema owned by the API's Alembic migrations).
- Each worker claims one job at a time:
  `UPDATE jobs ... WHERE id = (SELECT id ... FOR UPDATE SKIP LOCKED LIMIT 1)`.
  `SKIP LOCKED` lets many workers poll the same table without double-claiming
  and without waiting on each other.
- Failures retry with exponential backoff (`retry_backoff_seconds * 2^(attempt-1)`)
  until `max_attempts`; `PermanentJobError` and unknown job kinds fail at once.
- Each worker writes a heartbeat every `heartbeat_interval_seconds`; `/healthz`
  shows it. Jobs locked longer than `job_lock_timeout_seconds` are requeued,
  so a crashed worker doesn't strand work.
- SIGTERM/SIGINT finishes the current job, then exits.

```bash
uv sync
uv run vendcraft-worker          # needs a migrated Postgres
uv run pytest                    # integration tests need VENDCRAFT_TEST_DATABASE_URL
uv run ruff check . && uv run mypy
```

Pinned tool versions live in `Dockerfile` build args.
