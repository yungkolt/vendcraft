# Roadmap

Vendcraft is built in phases, grouped into three milestones. Each phase ends
with passing tests, an updated [architecture.md](architecture.md), and a
`phase-N` tag.

## Milestone 1 — scan, recommend, fix safely, agent gets blocked

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo bootstrap & local stack: compose, API health, Postgres job queue, worker image, console shell, CI | Done |
| 2 | API core: tenants, findings, orders, append-only events, order/finding state machines, CLI | In progress — 2a done, 2b API in review, 2c CLI next |
| 3 | Tenant onboarding & secretless read access: multi-tenant Reader/Operator apps, managed identity federation, consent verification | Planned |
| 4 | Scan engine: wrap Maester, ScubaGear, Azure Policy, Resource Graph and a few Vendcraft checks into normalized findings | Planned |
| 5 | Recommendations, fix guides & catalog: products as Terraform modules, layered tenant profiles | Planned |
| 6 | Governed fix pipeline: plan → policy (Checkov/OPA) → cost/license → approval → snapshot → apply exact plan → Pester validation → rescan → receipt | Planned |
| 7 | MCP server: any MCP client can read findings and *propose* orders; agents can never approve | Planned |
| 8 | Operator auth (Entra app roles incl. `Vendcraft.Agent`) & console MVP: findings, orders, approvals, receipts | Planned |

## Milestone 2 — leases, staged enforcement, reconcile

| Phase | Scope |
|---|---|
| 9 | Sandbox leases: one RG, budget, TTL and Azure Policy per agent workspace; in-lease orders auto-approve; automatic teardown |
| 10 | Staged enforcement ([ADR 0004](adr/0004-safe-rollout-and-undo.md)): observe mode for CA and Azure Policy, impact report of what would break, promote, scoped exceptions, one-click Undo, **watch window with automatic rollback** ([ADR 0005](adr/0005-automatic-rollback.md)), rollout rings across tenants |
| 11 | Reconcile: drift (Terraform + Microsoft Tenant Configuration Management), expiry, estimate vs. actual cost, credential expiry |

## Milestone 3 — shippable

| Phase | Scope |
|---|---|
| 12 | Deploy Vendcraft to Azure: Container Apps, Postgres Flexible Server, state storage, Key Vault, GitHub Actions via OIDC |
| 13 | Security hardening & STRIDE threat model, including prompt injection via scanned data and agent privilege escalation |
| 14 | Demo mode with a simulated tenant, docs, demo video |
| 15 | Stretch: AWS adapter, Azure Lighthouse / GDAP adapters, showcase view |

## Ideas backlog

- **Tamper-evident receipts:** each receipt stores the hash of the previous
  one, so history can't be edited quietly; exportable as proof for a client
  or auditor.
- **Exception debt:** every temporary exception (policy exemption, CA
  exclusion) has an owner and expiry and becomes a finding when it lapses.

## Principles that shape every phase

- **Agents propose, humans approve.** Enforced server-side, never by prompt.
- **Fix without fear.** Observe before enforce, show the impact, prefer scoped
  exceptions, and make every change undoable ([ADR 0004](adr/0004-safe-rollout-and-undo.md)).
- **Roll it out, walk away.** Changes are watched after they apply; if they
  start breaking things, Vendcraft reverts them and shows the evidence
  ([ADR 0005](adr/0005-automatic-rollback.md)).
- **Wrap, don't rebuild.** Use trusted scanners; add value after the scan
  ([ADR 0003](adr/0003-wrap-scanners.md)).
- **No secrets.** Managed identity and federated credentials only.
- **Terraform owns what Vendcraft creates.** Workloads with thin Terraform
  coverage are scanned and gated, not owned.
