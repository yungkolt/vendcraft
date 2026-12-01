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

Endpoints so far (who may call them in brackets; everything needs an identity):

| Method | Path | Notes |
|---|---|---|
| GET | `/livez`, `/healthz` | Liveness; API, database and worker heartbeat status (no identity) |
| GET, POST | `/api/v1/tenants` | List [any]; add [Admin]. `consent_level` is never client-settable |
| GET, PATCH | `/api/v1/tenants/{id}` | Read [any]; update [Admin] |
| GET | `/api/v1/products`, `/api/v1/products/{id}` | Catalog and versions [any] |
| GET | `/api/v1/findings`, `/api/v1/findings/{id}` | Filter by tenant, severity, state; most severe first [any] |
| POST | `/api/v1/findings/{id}/accept-risk` | Reason + future expiry [Operator, Admin; never Agent] |
| GET, POST | `/api/v1/orders` | List [any]; propose [Operator, Admin, Agent], `Idempotency-Key` supported |
| GET | `/api/v1/orders/{id}`, `/api/v1/orders/{id}/events` | Order and its append-only history [any] |
| GET | `/api/v1/orders/{id}/events/stream` | Live Server-Sent Events; resume with `Last-Event-ID` [any] |
| POST | `/api/v1/orders/{id}/approve` | [Approver; never Agent; never your own order unless it's a revert] |
| POST | `/api/v1/orders/{id}/reject` | Reason required [Approver; never Agent] |
| POST | `/api/v1/orders/{id}/cancel` | Only before anything changes [Operator, Admin; Agent: own orders] |
| POST, GET | `/api/v1/diagnostics/...` | Local only: ping job round trip |

### Identity in development

Until Entra sign-in lands (Phase 8), `VENDCRAFT_AUTH_MODE=dev` reads the caller from
headers. The API refuses to start with dev auth when `VENDCRAFT_ENV=cloud`.

```bash
curl -H "X-Vendcraft-User: ops@contoso.example" -H "X-Vendcraft-Roles: Vendcraft.Operator" \
     http://localhost:8000/api/v1/tenants
# Agents also send X-Vendcraft-Client (e.g. the MCP client name).
```

OpenAPI docs: http://localhost:8000/docs
