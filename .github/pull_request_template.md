<!-- PR title = the squash commit message: use Conventional Commits, e.g. "feat(api): add tenants endpoints" -->

## Summary

<!-- What changes, in a few bullets. -->

## Why

<!-- The problem this solves, or the roadmap phase / ADR it implements. -->

## How it was tested

- [ ] `make check` passes locally
- [ ] `make test-integration` passes (if the database or queue changed)
- [ ] Checked in the running stack (`make up`) — describe what you clicked or called:

## Risk and how to undo

<!--
What could break, and for whom? How do we roll it back?
Most PRs: "revert the squash commit". Call out anything that isn't simply revertible:
database migrations (is there a working downgrade?), changes to pinned tool versions,
anything that touches a real tenant or spends money.
-->

## Checklist

- [ ] No secrets, credentials or tenant data in the diff
- [ ] Docs updated (README, roadmap, ADR or runbook) if behavior or a decision changed
- [ ] New external calls have recorded fixtures; no live calls in tests
