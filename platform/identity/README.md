# platform/identity — Vendcraft's multi-tenant apps

Creates the two app registrations Vendcraft uses to reach managed tenants
([ADR 0006](../../docs/adr/0006-cross-tenant-access.md)):

| App | Graph application permissions | Azure role (per subscription the tenant chooses) | Consent |
|---|---|---|---|
| **Vendcraft Reader** | `AuditLog.Read.All`, `DeviceManagementConfiguration.Read.All`, `Directory.Read.All`, `Policy.Read.All`, `Reports.Read.All`, `RoleManagement.Read.Directory` | Reader | Required to onboard |
| **Vendcraft Operator** | `Application.ReadWrite.OwnedBy`, `Group.ReadWrite.All`, `Policy.Read.All`, `Policy.ReadWrite.ConditionalAccess` | Contributor | Optional |

The permission lists come from [`permissions.json`](permissions.json), which the
API also reads; a test fails if the two drift.

## What it creates
- Two **multi-tenant** app registrations (`AzureADMultipleOrgs`) with
  application permissions on Microsoft Graph, a consent redirect URI, owners,
  and duplicate-name protection.
- A **service principal** for each in the home tenant, so Vendcraft can scan
  the tenant it runs in.
- When `worker_identity_principal_id` is set: a **federated identity
  credential** on each app that trusts only the worker's managed identity.
  No client secrets or certificates exist.

## Why it's built this way
- **Zero Trust / least privilege:** read and write are separate apps with
  separate consent; a tenant can be scan-only. High-risk permissions
  (`Directory.ReadWrite.All`, `RoleManagement.ReadWrite.Directory`,
  `AppRoleAssignment.ReadWrite.All`) are blocked by a precondition and a test.
- **No secrets to steal or rotate:** the worker exchanges its managed identity
  token for an app token in each tenant.
- **Application, not delegated, permissions:** scans and changes run
  unattended, not as a signed-in user.

## Usage

```bash
az login --tenant <home-tenant-id>        # an account allowed to create app registrations
terraform init
terraform plan -var name_prefix="Vendcraft Dev"
# terraform apply   ← only with an explicit go-ahead; this changes your home tenant
```

Outputs `reader_client_id` and `operator_client_id` become the API's
`VENDCRAFT_READER_APP_CLIENT_ID` / `VENDCRAFT_OPERATOR_APP_CLIENT_ID`.

## Tests

```bash
terraform test   # mock provider: no sign-in, no tenant changes
```

Checks: both apps multi-tenant with no secrets; Reader read-only and
application-only; no high-risk permissions; no federated credential until a
worker identity exists; when it does, both apps trust exactly that identity in
the home tenant; malformed IDs and plain-http redirect URIs are rejected.

## Cost and licensing
App registrations and service principals are free. Some permissions read data
that requires Entra ID P1/P2 in the managed tenant (e.g. sign-in logs,
Conditional Access); without the license, those reads return errors that
scanners report as "license required".

## Gotchas
- Admin consent grants the permissions **as listed at consent time**. Adding a
  permission later means asking each tenant to consent again.
- The federated credential's subject is the managed identity's **object ID**.
  Recreating the identity changes it; re-apply this module.
- Deleting an app registration here revokes Vendcraft's access in every
  tenant at once. Treat `terraform destroy` on this module as an outage.
