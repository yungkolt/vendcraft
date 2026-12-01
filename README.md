<p align="center"><img src="web/public/logo.svg" width="72" alt="Vendcraft logo" /></p>

# Vendcraft

[![CI](https://github.com/yungkolt/vendcraft/actions/workflows/ci.yml/badge.svg)](https://github.com/yungkolt/vendcraft/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Guardrails for AI agents and operators that change Azure and Microsoft Entra tenants.**

Vendcraft scans tenants against baselines, turns findings into
recommendations, and lets humans — or AI agents of any model, over MCP —
propose fixes and deployments. Every change runs through one governed
pipeline:

```
scan → finding → recommendation → plan → policy gate → cost / license / impact
     → approval → apply the exact plan → validate → rescan → receipt
```

Agents never hold write credentials. They propose; the pipeline enforces;
a human approves anything outside an agent's lease.

**Fix without fear.** The reason most policies never get enforced is the risk
of breaking existing apps and workflows. Vendcraft deploys changes in observe
mode first (Conditional Access report-only, Azure Policy audit), shows exactly
what would break before you enforce, uses scoped, time-boxed exceptions instead
of giving up on a policy, and puts an **Undo** button on every change.
After a change goes live it is **watched**: if sign-in failures spike or
deployments start getting denied, Vendcraft rolls it back automatically and
shows you why.

> **Status:** early development — Phase 1 of the [roadmap](docs/roadmap.md)
> (repo, local stack, job queue, console shell). Nothing here touches a real
> tenant yet.

## Why not just give an AI assistant MCP access to the tenant?

| Raw assistant + MCP | Vendcraft |
|---|---|
| Answers vary run to run | Same scan → same result; diffs over time prove a fix worked |
| Runs when someone is prompting | Scheduled scans across many tenants, unattended |
| Uses the human's admin credentials | Agent never holds write access; per-tenant scoped identity, no secrets |
| Safety = the model following instructions | Enforced policy, budget caps, approvals, region/SKU and identity rules |
| Changes apply immediately | Plan first, impact report, approve, apply *that exact plan* |
| No record beyond chat history | Receipt per change: who or which agent, what, cost, test results |
| What it builds stays forever | Sandbox leases expire and clean up |
| One tenant at a time | Baselines across many tenants, versioned and cloned |

## Quick start

Prerequisites: Docker, GNU make. For running tooling outside Docker: Python
3.12 + [uv](https://docs.astral.sh/uv/), Node 24 + pnpm, Terraform, PowerShell 7.

```bash
make up          # postgres, azurite, api, worker, web
```

- Console: http://localhost:5173 — **Overview → Send test job** round-trips a
  job through the queue and shows the tool versions inside the worker.
- API docs: http://localhost:8000/docs

```bash
make install     # local deps for editors and tests
make check       # format, lint, type-check, unit tests
make test-integration   # needs `make up`
make help        # everything else
```

### Command line

```bash
cd cli && uv sync
export VENDCRAFT_USER=ops@contoso.example VENDCRAFT_ROLES=Vendcraft.Operator
uv run vendcraft health
uv run vendcraft findings list --severity high --severity critical
uv run vendcraft orders propose --product sandbox-lz --tenant <id> -i environment=dev --watch
uv run vendcraft --json orders list      # machine-readable output for scripts
```

Exit codes are scriptable: 3 not allowed, 4 wrong state, 5 not found, 6 invalid, 7 API unreachable.

## Repository layout

| Path | What |
|---|---|
| [`api/`](api) | FastAPI service; owns the database schema (Alembic) |
| [`worker/`](worker) | Job runner with Terraform, PowerShell 7, Pester, Maester |
| [`web/`](web) | React operator console |
| [`cli/`](cli) | `vendcraft` command-line client and the typed API client the MCP server will reuse |
| `mcp/` | MCP server for agents (Phase 7) |
| `catalog/` | Products: manifest + Terraform module + docs + tests (Phase 5) |
| `checks/` | Vendcraft's own checks and fix guides (Phase 4–5) |
| `profiles/` | Layered tenant baselines (Phase 5) |
| `policy/` | Checkov + OPA rules for plan JSON (Phase 6) |
| `platform/` | Terraform that deploys Vendcraft itself (Phase 3, 12) |
| [`docs/`](docs) | Architecture, ADRs, runbooks, journal |

## Design decisions

- [ADR 0001 — Technology stack](docs/adr/0001-stack.md)
- [ADR 0002 — Product direction: guardrails for agents and operators](docs/adr/0002-product-direction.md)
- [ADR 0003 — Wrap existing scanners instead of writing our own](docs/adr/0003-wrap-scanners.md)
- [ADR 0004 — Safe rollout and one-click undo for every change](docs/adr/0004-safe-rollout-and-undo.md)
- [ADR 0005 — Watch window and automatic rollback after a change](docs/adr/0005-automatic-rollback.md)

See [CONTRIBUTING.md](CONTRIBUTING.md) for ground rules and [docs/roadmap.md](docs/roadmap.md) for what comes next.

## License

[MIT](LICENSE)
