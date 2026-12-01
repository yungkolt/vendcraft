# ADR 0002 — Product direction: guardrails for agents and operators

- **Status:** Accepted
- **Date:** 2026-11-30
- **Supersedes:** the original "self-service provisioning portal" framing

## Context
The first version of the plan was a governed provisioning portal: pick a
product, plan, gate, approve, apply. While validating it against the market:

- **"Terraform with a UI"** is well served (Spacelift, env0, HCP Terraform,
  Terrakube, Atlantis).
- **"Compare a tenant to a baseline"** is well served (Maester, CISA ScubaGear,
  CIPP Standards, Inforcer, CoreView, Secure Score), and Microsoft now ships
  Tenant Configuration Management APIs (baselines, monitors, drift) for M365.
- **Asking questions about a tenant** is served by Copilot in Azure, Amazon Q,
  and any model connected to the Azure MCP Server or Graph.

What is *not* well served: letting AI agents **change** tenants safely. Today
an agent acts with a human's admin credentials, its safety is a prompt it
chooses to follow, changes apply immediately, there is no plan/approval/receipt,
and nothing cleans up. Most operators would not let an agent change a client
tenant today.

## Decision
Vendcraft is **guardrails for AI agents and operators that change Azure and
Entra tenants**. The loop is: scan (by wrapping existing scanners) →
findings → recommendations → plan → policy/cost/license/impact gates →
approval → apply the exact plan → validate → rescan → receipt.

- Agents connect over **MCP** and can only read and *propose*. They never
  approve, never hold write credentials, and get no API path a human doesn't.
- **Sandbox leases** give agents a bounded place (one RG, budget, TTL, policy)
  where in-lease orders auto-approve; everything else needs a human.
- Model-agnostic: no dependency on a specific AI vendor.
- Terraform owns what Vendcraft creates; workloads where Terraform coverage is
  thin (Exchange, Teams, SharePoint, Purview) are scanned and gated, not owned.

## Consequences
- The order pipeline, policy gate and receipts from the original plan stay —
  they are the core of the guardrail story.
- New work: MCP server, `Vendcraft.Agent` role, leases, prompt-injection
  threat modeling, findings model.
- Dropped/backlogged: smart VM order forms, WAF scorecard, broad reporting.
- Risk: large vendors are moving into agent governance. Mitigation: stay
  focused on a niche (multi-tenant Azure + Entra, MSPs and small platform
  teams), stay open source, and keep the project valuable as a portfolio piece
  even if it never becomes a product.
