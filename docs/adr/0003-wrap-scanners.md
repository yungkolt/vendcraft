# ADR 0003 — Wrap existing scanners instead of writing our own

- **Status:** Accepted
- **Date:** 2026-11-30

## Context
Vendcraft needs to know what's wrong in a tenant before it can recommend or
gate a fix. Mature, community-maintained scanners already exist:
Maester (hundreds of Entra/M365 tests, CIS/CISA mapped), CISA ScubaGear
(M365 secure configuration baselines), Azure Policy compliance and Defender
for Cloud recommendations, and Azure Resource Graph for ad-hoc KQL queries.

## Decision
- Vendcraft **wraps** these as scanner adapters with one interface,
  `Scanner.run(tenant) -> list[RawResult]`, and normalizes results into
  `Finding` records keyed by `(tenant, source, check_id, resource_ref)`.
- Vendcraft writes its **own checks only** where they tie to something it
  deploys or gates (e.g. "every CA policy excludes the break-glass group",
  "no app registration Vendcraft deployed has a password credential", "Azure
  resources missing required tags").
- Raw scanner output is stored per scan run for audit and re-parsing.
- Scanner versions are pinned in the worker image and upgraded deliberately.

## Consequences
- Far more coverage than we could write, and trusted by the people we want to
  convince.
- We depend on upstream output formats; adapters need fixture tests so an
  upgrade that changes the format fails CI, not production.
- Some scanners need delegated auth or Windows for certain products; adapters
  must document what runs with app-only Reader access.
- Value lives in what happens *after* the scan (recommendation → safe fix →
  proof), not in the scan itself.
