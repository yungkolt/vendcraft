# Build journal

What I learned each phase, in my own words. This is interview prep.

## Phase 1 — Repo bootstrap & local stack

Prompts to answer once I've read the code:

- What does `FOR UPDATE SKIP LOCKED` do, and what would go wrong with plain
  `FOR UPDATE` when two workers poll at once?
- Why does the API own migrations instead of the worker?
- What happens to a job if the worker container is killed mid-job? (Look at
  `requeue_stale` and `job_lock_timeout_seconds`.)
- Why are diagnostics endpoints only available when `VENDCRAFT_ENV=local`?
- Why pin Terraform/PowerShell/Maester versions in the Dockerfile, and why is
  Terraform verified against `SHA256SUMS`?
- What's the difference between `/livez` and `/healthz`, and which would a
  container orchestrator use for restarts?

Notes:
-
