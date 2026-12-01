# ADR 0001 — Technology stack

- **Status:** Accepted
- **Date:** 2026-11-30

## Context
Vendcraft scans Azure and Entra tenants, plans and applies Terraform, runs
PowerShell-based security tests (Pester, Maester), and exposes all of it to
human operators (web console) and AI agents (MCP). It is built by one person,
must be cheap to run in a personal lab, and must be easy for a reviewer to
clone and run.

## Decision

| Area | Choice | Why |
|---|---|---|
| Infrastructure as code | Terraform (azurerm, azapi, azuread, msgraph) + AVM | Industry standard for Azure; covers both the Azure and Entra pillars; plan JSON is machine-readable for policy gates. |
| API | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 | The Azure and Graph SDKs are first-class in Python; FastAPI gives typed validation and OpenAPI for free; same language as the worker. |
| Packaging | uv | Fast, reproducible lockfiles; one tool for venv + deps + running. |
| Worker | Python + Terraform CLI + PowerShell 7 (Pester, Maester) in one image | Terraform and Maester are CLIs/modules, not libraries; a container pins their versions. |
| Queue | Postgres table with `FOR UPDATE SKIP LOCKED` | One less service to run. Throughput needs are tiny (tens of jobs/hour). Transactional enqueue with the business row. Switch to Service Bus if we need fan-out, cross-region, or >~100 jobs/s. |
| Database | PostgreSQL 16 | JSONB for plan/evidence payloads, mature, available as Azure Flexible Server. |
| Web | React + Vite + TS, Tailwind v4, shadcn/ui, TanStack Query/Table | Widely used, accessible components we own (shadcn copies source), great table UX for findings. |
| Agent interface | MCP server (official Python SDK) as a thin API client | Model-agnostic: any assistant or custom agent that speaks MCP can use it. Being a client means agents get no special path around authz. |
| Local dev | Docker Compose: postgres, azurite, api, worker, web | One command to run everything; Azurite emulates Blob storage for Terraform state. |
| Hosting | Azure Container Apps + Container Apps Jobs | Scale-to-zero, managed identity, cheap for a lab. |
| CI/CD | GitHub Actions with OIDC | No stored cloud secrets. |

## Consequences
- Two languages (Python, TypeScript) plus HCL and PowerShell — acceptable, each
  is the native choice for its job.
- The worker image is large (Terraform + PowerShell + modules). Fine for a
  job runner; keep API and MCP images slim.
- The Postgres queue has no built-in delayed retries or dead-lettering; we add
  `run_after`, `attempts` and `max_attempts` columns ourselves.
