# Architecture

Planned phases are in [roadmap.md](roadmap.md).
This file describes **what exists today** and is updated at the end of each phase.

## Current state — Phase 1

```
 Browser ──► web (Vite dev server :5173) ──proxy /api, /healthz──► api (FastAPI :8000)
                                                                     │
                                                       Alembic-managed schema
                                                                     ▼
                                                             Postgres 16 (:5432)
                                                              ├─ jobs
                                                              └─ worker_heartbeats
                                                                     ▲
                                  claim: UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED)
                                                                     │
                                                worker (Python + Terraform + pwsh/Pester/Maester)

 azurite (:10000) — Blob emulator, reserved for Terraform state from Phase 6
```

### Components

| Component | Responsibility now |
|---|---|
| **api** | `/livez`, `/healthz` (DB + latest worker heartbeat), local-only diagnostics: enqueue a `diagnostics.ping` job and read it back. Owns migrations. |
| **worker** | Polls `jobs`, claims one at a time with `SKIP LOCKED`, dispatches by `kind`, retries with exponential backoff, fails unknown kinds permanently, writes a heartbeat, requeues jobs whose worker died, exits cleanly on SIGTERM. |
| **web** | App shell with the Milestone 1 navigation; Overview shows live component status and runs the queue round trip. Other pages describe what they'll do and which phase delivers them. |
| **postgres** | Single source of truth, plus the job queue. A second database, `vendcraft_test`, is created for integration tests. |

### Key decisions so far
- The API owns the schema; the worker issues SQL against it and never
  migrates. One owner avoids two migration histories drifting apart.
- Diagnostics endpoints are unauthenticated, so they exist only when
  `VENDCRAFT_ENV=local` (404 elsewhere). Operator auth arrives in Phase 8.
- Every tool in the worker image is pinned and verified
  ([runbook](runbooks/upgrade-tools.md)).

## Phase 2a — domain model

### Layers in the API

```
domain/states.py      pure rules: order + finding state machines (no DB, no framework)
        ▲
services/*.py         the only code that changes state: lock row → check rule → write → audit event
        ▲
models.py + Alembic   tables, CHECK constraints, append-only triggers
```

### Tables

| Table | Purpose |
|---|---|
| `tenants` | Managed Entra tenants; consent level (`none`/`reader`/`operator`), optional subscriptions |
| `scan_runs` | One scanner run against one tenant |
| `findings` | Normalized scanner results, unique per (tenant, source, check, resource) |
| `products`, `product_versions` | Catalog; each version stores its manifest and whether it's `reversible` |
| `orders` | Change requests with state, origin (`operator`/`agent`/`schedule`/`revert`/`auto_rollback`), idempotency key, link to the finding it fixes and to the order it reverts, watch window end |
| `order_events` | Append-only history of every state change, with actor and payload |
| `receipts` | Immutable record per order, with a `previous_sha256` column for a tamper-evident chain |

### Guardrails the database enforces (not just the code)

- **Valid states only:** every enumerated column has a CHECK constraint generated
  from the domain enums.
- **Audit trail can't be rewritten:** triggers reject `UPDATE`, `DELETE` and
  `TRUNCATE` on `order_events` and `receipts`.
- **Agent orders name their client** (`origin = 'agent'` requires `origin_client`).
- **Revert orders point at what they revert**, and only revert orders may.
- **Accepted risk is owned:** `ACCEPTED_RISK` requires a reason, an expiry and
  who accepted it; leaving that state clears them.
- **Idempotency:** `(created_by, idempotency_key)` is unique; a retried request
  returns the original order, a reused key with a different request is rejected.

### State machine notes
- An order can be **cancelled** only before anything may have changed in the
  tenant (up to `AWAITING_APPROVAL`). After that, the way out is rollback or
  destroy, never a cancel that leaves changes behind.
- `APPLYING` is reachable only from `COST_CHECK` (no approval needed) or
  `AWAITING_APPROVAL` — every apply passes the gates.
- Over-budget orders end in `POLICY_FAILED`: the budget is a policy.
- `ROLLBACK_FAILED` (added in this phase) means a revert didn't complete; a
  human can retry the rollback or tear the change down.

## Phase 2b — HTTP API and role rules

### Request path

```
request → get_principal (who)      → require(Action) (may they?) → route
          dev: identity headers       ROLE_PERMISSIONS + agent cap     validates inputs,
          entra: 401 until Phase 8                                     calls services/*
```

### Role rules (`auth.py`), all tested

| Rule | Where |
|---|---|
| Agents may read, propose, and cancel only their own orders | `ROLE_PERMISSIONS[AGENT]`, `cancel_order` |
| A caller with the agent role gets *only* agent permissions, whatever else it holds | `Principal.permissions` |
| Agents must name their client; their orders are recorded as `agent` + client | `get_principal`, `propose_order` |
| Callers never choose an order's origin (no client can create a revert order) | `propose_order` |
| Nobody approves their own order, except reverts (ADR 0004) | `approve_order` |
| Tenants can't be given consent through the API | `TenantCreate` / `TenantUpdate` have no `consent_level` |
| Dev header auth can't run in the cloud; Entra mode fails closed | `Settings` validator, `get_principal` |

### Live order updates
`GET /api/v1/orders/{id}/events/stream` is a Server-Sent Events stream. It
replays history, polls for new events, ends with an `end` event when the order
reaches a terminal state, and closes after `event_stream_max_seconds` so
clients reconnect with `Last-Event-ID`. Polling works through any proxy;
Postgres `LISTEN/NOTIFY` can replace it if volume grows.

### Errors
`IllegalTransitionError` → **409** (valid request, wrong state), unknown
references or bad inputs → **422**, missing identity → **401**, not allowed →
**403**.
