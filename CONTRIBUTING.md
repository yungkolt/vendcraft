# Contributing

## Ground rules

1. **Nothing changes a real tenant or spends money without an explicit human
   yes.** `terraform apply`/`destroy`, `az ... create/delete` and Graph writes
   are never run from tests or CI. The worker's `DRY_RUN` stays on by default.
2. **No secrets in the repo, and no client secrets at all.** Local dev uses
   `az login`; CI uses OIDC; the cloud uses managed identity + federated
   credentials. `.env` is gitignored; `.env.example` documents settings.
3. **Agents propose, humans approve.** No API path lets a `Vendcraft.Agent`
   caller approve, apply outside its lease, widen a lease, or change policy,
   profiles or the catalog. Every such rule has a test.
4. **Identity lockout protection.** Conditional Access deploys report-only
   first and always excludes the tenant's break-glass group.
5. **Fix without fear** ([ADR 0004](docs/adr/0004-safe-rollout-and-undo.md)).
   Observe before enforce, impact report before promote, scoped time-boxed
   exceptions, and every change undoable. Irreversible products declare
   `reversible: false`.
6. **Azure products** set required tags (`owner`, `tenant`, `order_id`,
   `cost_center`, `expires_at`), diagnostics to Log Analytics and a budget, and
   have no public IPs unless the manifest allows it.
7. **Least privilege.** Read and write apps are separate; tenants can consent
   to Reader only. High-risk Graph permissions need an ADR.

## Workflow

- Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:` …), small
  PR-sized commits. Phases end with a `phase-N` tag.
- Write an ADR in `docs/adr/` for any decision someone might ask "why?" about.
- Before pushing: `make check` (and `make test-integration` with `make up` running).

## Code standards

| Area | Tools |
|---|---|
| Python | ruff (format + lint), mypy `--strict`, pytest |
| TypeScript | prettier, eslint, `tsc`, vitest |
| Terraform | `terraform fmt`, tflint, checkov |
| PowerShell | PSScriptAnalyzer, Pester |

- Tests use recorded fixtures for every Azure/Graph API — no live calls.
  Tests that need Postgres are marked `integration`.
- Every catalog product has a `README.md`: what it deploys, why, Well-Architected
  / Zero Trust notes, cost or license drivers, gotchas.

## Vocabulary

Use the same names in code, API, UI and docs: `tenant`, `operator`, `agent`,
`product`, `order`, `finding`, `lease`, `receipt`.

- **Order states:** `DRAFT → PLANNING → PLANNED → POLICY_CHECK → COST_CHECK →
  AWAITING_APPROVAL → APPLYING → VALIDATING → [WATCHING →] DISPENSED`;
  failures `PLAN_FAILED | POLICY_FAILED | APPLY_FAILED | VALIDATION_FAILED`;
  plus `REJECTED | CANCELLED`; rollback `WATCHING → ROLLING_BACK → REVERTED`
  ([ADR 0005](docs/adr/0005-automatic-rollback.md)); day-2
  `DRIFTED → EXPIRING → DESTROYING → DESTROYED`, and `REVERTED` after an Undo.
- **Finding states:** `OPEN → FIX_PROPOSED → FIX_IN_PROGRESS → RESOLVED`, or
  `ACCEPTED_RISK` / `NOT_APPLICABLE`.
- **Lease states:** `REQUESTED → AWAITING_APPROVAL → ACTIVE → EXPIRING →
  DESTROYING → DESTROYED`, or `REJECTED`.
- **Order origin:** `operator | agent | schedule | revert | auto_rollback`.
