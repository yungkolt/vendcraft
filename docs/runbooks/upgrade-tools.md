# Runbook — upgrading pinned tools in the worker image

The worker image pins every external tool in `worker/Dockerfile` build args.
Upgrade one tool per PR so a failure is easy to trace.

| Tool | Pinned | Notes |
|---|---|---|
| Terraform | 1.17.2 | Verified against HashiCorp `SHA256SUMS` during build. |
| PowerShell | 7.7.0 | Official GitHub release tarball. Maester 3.x needs ≥ 7.4. |
| Pester | 5.9.1 | Kept on 5.x while Maester 2.x is pinned (Maester 2.x depends on Pester). Pester 6.x is available. |
| Maester | 2.3.0 | **3.0.0 was released 2026-11-30.** It ships its own test engine, drops the Pester dependency and needs PowerShell 7.4+. Evaluate before Phase 4. |

## Steps
1. Read the tool's release notes for breaking changes.
2. Bump the build arg in `worker/Dockerfile` and the table above.
3. `docker compose build worker && docker compose up -d worker`.
4. In the console, **Overview → Send test job**: the result lists the tool
   versions the worker actually has.
5. For Maester/Pester: run the custom tests in `/maester` and a scan against
   recorded fixtures (from Phase 4 on) before merging.

## Maester 3.0 upgrade checklist (do during Phase 4)
- [ ] Confirm `Invoke-Maester` output format; update the scanner adapter's fixtures.
- [ ] Confirm custom tests in `/maester/custom` still run on the new engine.
- [ ] Decide whether our own post-deploy tests stay on Pester 5 or move to Pester 6.
