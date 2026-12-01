# ADR 0005 — Watch window and automatic rollback after a change

- **Status:** Accepted
- **Date:** 2026-11-30
- **Builds on:** [ADR 0004](0004-safe-rollout-and-undo.md) (observe before enforce, one-click Undo)

## Context
ADR 0004 makes every change *undoable* by a human. But the breakage that hurts
most often shows up later and somewhere else: a Conditional Access policy is
fine at 2 pm and locks out the night shift's shared kiosk accounts at 11 pm; an
Azure Policy `deny` passes validation and then blocks a release pipeline the
next morning. By the time someone notices, connects it to the change, and
finds the Undo button, the outage has already happened.

Progressive delivery tools solve this for application deployments by watching
health signals after a rollout and reverting automatically. Tenant
configuration rarely gets the same treatment.

## Decision
Products can declare a **watch window**. After an order passes validation it
enters `WATCHING` instead of going straight to `DISPENSED`. During the window
the worker evaluates the product's **rollback signals** on a schedule. If a
signal crosses its threshold, Vendcraft **automatically creates and runs a
revert order** (origin `auto_rollback`) and notifies the operator with the
evidence.

```yaml
# product.yaml
rollback:
  watch_hours: 24
  check_every_minutes: 15
  signals:
    - id: ca-signin-failures
      source: graph.signins            # sign-in logs filtered to this policy
      metric: failure_rate_vs_baseline # compared with the 7 days before apply
      threshold: 2.0                   # 2x the baseline failure rate
      min_events: 20                   # ignore noise on tiny tenants
    - id: policy-denied-deployments
      source: azure.activity_log       # deny events caused by this assignment
      metric: count
      threshold: 1
```

Rules:

1. **The approver approves the rollback rules too.** The approval screen shows
   the watch window and signals; approving the change pre-approves an
   automatic revert under exactly those conditions. Nothing else is
   pre-approved.
2. **A revert must itself be safe.** The auto-revert goes through the policy
   gate's safety rules (break-glass exclusions, no secrets, required tags). If
   the revert would fail them, Vendcraft does not apply it; it pages the
   operator instead.
3. **Only reversible changes are watched.** Products with `reversible: false`
   cannot declare automatic rollback.
4. **No flapping.** A product that was auto-reverted cannot be re-applied to
   the same scope until a human has reviewed the evidence and placed a new order.
5. **Signals are read-only and recorded.** Every evaluation (value, threshold,
   window) is stored, so the receipt shows why a rollback did or didn't happen.
6. **Agents can't change the rules.** An agent can propose an order with the
   product's default rollback rules; only an operator can loosen thresholds or
   shorten a watch window, and only before approval.

## Consequences
- Order state machine: `VALIDATING → WATCHING → DISPENSED`, and
  `WATCHING → ROLLING_BACK → REVERTED` when a signal trips. Orders without a
  watch window go `VALIDATING → DISPENSED` as before.
- Order origin gains `auto_rollback`.
- The worker gains a signal evaluator with adapters (Graph sign-in logs, Azure
  Activity Log, Azure Monitor metrics/alerts, Resource Health), each with
  recorded fixtures.
- Baselines need history before apply; signals that compare against a baseline
  capture it when the order is approved.
- Pitch: *"Roll it out, walk away. If it starts breaking things tonight,
  Vendcraft puts it back and tells you why."*
