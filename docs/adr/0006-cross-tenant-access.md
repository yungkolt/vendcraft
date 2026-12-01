# ADR 0006 — Cross-tenant access: multi-tenant apps with federated credentials

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Vendcraft runs in one "home" tenant and must read (and, when allowed, change)
many managed tenants: Microsoft Entra / Microsoft Graph configuration in all
of them, and Azure resources in those that have subscriptions. Some managed
tenants have no Azure subscription at all.

Options considered:

| Option | Graph / Entra | Azure | Secrets | Verdict |
|---|---|---|---|---|
| **Azure Lighthouse** | No: delegates Azure Resource Manager only | Yes | None | Can't touch Entra, so it can't be the default. Optional adapter later. |
| **GDAP** (CSP partners) | Yes, delegated admin roles | Via Lighthouse | None | Only for Microsoft CSP partners, delegated (user) permissions. Optional adapter later. |
| **App per tenant** with a client secret | Yes | Yes | One secret per tenant | Secret sprawl and rotation; violates "no client secrets". |
| **Multi-tenant apps + federated credentials** | Yes, application permissions | Yes, by assigning the service principal an Azure role | **None** | **Chosen.** |

## Decision
Two **multi-tenant app registrations** live in the home tenant:

- **Vendcraft Reader**: read-only Microsoft Graph *application* permissions
  needed to scan (directory, policies, audit logs, reports, role management,
  device configuration). In tenants with subscriptions, its service principal
  gets Azure **Reader**.
- **Vendcraft Operator**: write permissions limited to what catalog products
  need (Conditional Access, groups, applications it owns). Azure
  **Contributor** only on the subscriptions or resource groups a tenant chooses.
  **Optional**: a tenant can consent to Reader only and still be scanned.

A tenant admin grants access by **admin consent**, which creates each app's
service principal in their tenant. Consent is per app, so read and write are
granted separately and can be revoked separately.

**No secrets.** Each app has a **federated identity credential** that trusts
exactly one subject: the worker's user-assigned managed identity in the home
tenant. At runtime the worker:

1. gets a token for its managed identity with audience `api://AzureADTokenExchange`,
2. presents it as a client assertion to the managed tenant's token endpoint for
   the Reader or Operator app,
3. receives an app-only token scoped to that tenant.

Locally, developers use `az login --tenant <id>` with their own account behind
the same credential interface, so code paths match.

Required permissions live in one file,
[`platform/identity/permissions.json`](../../platform/identity/permissions.json),
which both the Terraform and the API read. A test fails if they drift.

## Consequences
- No credential for any managed tenant is stored anywhere, which removes
  rotation, leak and offboarding work. Offboarding is the tenant deleting the
  service principal.
- Admin consent is powerful and phishable. Consent links are generated only by
  Vendcraft for a known tenant, Reader and Operator are separate, and the
  permission list is reviewed in code. High-risk permissions
  (`Directory.ReadWrite.All`, `RoleManagement.ReadWrite.Directory`,
  `AppRoleAssignment.ReadWrite.All`) are forbidden by a test and need a new ADR.
- The federated credential's subject is the managed identity's object ID, so a
  replaced managed identity needs the credential updated (Terraform does this).
- Application permissions are tenant-wide within their scope. Least privilege
  comes from the permission list, consent tiers and Vendcraft's own policy gate,
  not from Graph scoping. Some write scenarios may later justify narrower
  options (e.g. administrative units).
- Graph calls in the worker use a small typed HTTP client with recorded
  fixtures; the full Microsoft Graph SDK can replace it when coverage grows.
