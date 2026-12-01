# ADR 0004 — Safe rollout and one-click undo for every change

- **Status:** Accepted
- **Date:** 2026-11-30

## Context
The most common reason security policies never get enforced is not that
nobody knows what to turn on. It is the fear of breaking existing programs and
workflows: an Azure Policy `deny` blocks a deployment pipeline, a Conditional
Access policy locks out a scanner's service account, legacy-auth blocking stops
a line-of-business app. When something breaks, there is usually no fast,
reliable way back, so teams leave policies in audit mode forever, or never
create them.

Detection tools tell you *what* to fix. They don't make fixing it safe.

## Decision
Every change Vendcraft makes follows five rules:

1. **Observe before enforce.** Wherever the platform supports it, a change is
   deployed in a non-blocking mode first:
   - Conditional Access → `enabledForReportingButNotEnforced` (report-only)
   - Azure Policy → `Audit` / `AuditIfNotExists` effect, or the assignment's
     `enforcementMode: DoNotEnforce`
   - Defender, Intune and other workloads → their audit/report modes where
     available
   Moving to enforcement is a separate **promote** order.

2. **Show the impact before promoting.** A promote order includes an impact
   report built from what the observe phase recorded: Azure resources and
   deployments that would have been denied, sign-ins that would have been
   blocked or challenged, apps and service principals affected. The approver
   sees it on the approval screen; agents get it as structured data.

3. **Carve out, don't give up.** When something legitimate would break, the
   fix is a scoped, time-boxed exception, not abandoning the policy: Azure
   Policy exemptions or CA exclusion groups, each recorded with a reason, an
   owner and an expiry, and listed as findings when they expire.

4. **Every change can be undone in one step.** Each order stores the state
   before it changed anything (the previous Terraform state version, plus a
   JSON snapshot of any Graph objects it modified). Every receipt has an
   **Undo** action that creates a *revert order*. A revert goes through the
   same pipeline — plan, policy gate, receipt — so the plan shows exactly what
   will be put back. The original order moves to `REVERTED`.

5. **Irreversible changes are labelled, not hidden.** Products whose changes
   can't be fully undone (deleting objects, rotating credentials, some auth
   method settings) declare `reversible: false` in their manifest. Those orders
   always need approval, and the approval screen says the change can't be
   undone.

Revert orders are designed to be fast in an incident: they skip the cost
check, an Approver may approve their own revert, and agents may *propose* a
revert but never approve one. They never skip the safety rules (break-glass
exclusions, no secrets, required tags).

## Consequences
- Product manifests gain `rollout` (`observe_mode`, `min_observe_days`,
  `promote_product`) and `reversible` fields.
- Orders gain `reverts_order_id`; the order state machine gains `REVERTED`;
  order origin gains `revert`.
- The worker must snapshot affected Graph objects before applying identity
  changes, and Terraform state must keep versions (already required).
- Pitch: *"Fix it without fear: see what would break, roll it out gradually,
  undo it in one click."* This is the main difference from scanners that only
  report.
