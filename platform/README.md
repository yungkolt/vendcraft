# Platform

Terraform that deploys Vendcraft itself.

| Folder | What | Phase |
|---|---|---|
| [`identity/`](identity) | The multi-tenant **Vendcraft Reader** and **Vendcraft Operator** app registrations, with federated credentials for the worker (no secrets) | 3 |
| `hosting/` | Container Apps, Postgres, state storage, Key Vault, managed identities | 12 |

Nothing here is applied automatically. `terraform plan` is safe; `apply` changes
your home tenant or subscription and needs an explicit go-ahead.
