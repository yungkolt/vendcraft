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
