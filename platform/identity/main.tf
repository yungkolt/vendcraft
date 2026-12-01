# Vendcraft's two multi-tenant app registrations (ADR 0006).
#
#   Vendcraft Reader    read-only Graph application permissions, for scanning
#   Vendcraft Operator  write permissions for catalog products; optional per tenant
#
# Neither app gets a client secret or certificate. The worker authenticates
# with its managed identity through a federated identity credential.

locals {
  permissions = jsondecode(file("${path.module}/permissions.json"))

  apps = {
    reader = {
      display_name = "${var.name_prefix} Reader"
      description  = "Vendcraft read-only access for scanning a managed tenant. Grants no write permissions."
      permissions  = local.permissions.reader.graph_application_permissions
    }
    operator = {
      display_name = "${var.name_prefix} Operator"
      description  = "Vendcraft write access for approved, policy-checked changes. Consent is optional per tenant."
      permissions  = local.permissions.operator.graph_application_permissions
    }
  }

  requested_permissions = flatten([for app in local.apps : app.permissions])
  forbidden_requested   = setintersection(toset(local.requested_permissions), toset(local.permissions.forbidden_without_adr))

  # Token exchange: the worker's managed identity token is accepted as a client
  # assertion for these apps (Microsoft's fixed audience for this flow).
  fic_audience = "api://AzureADTokenExchange"
  fic_issuer   = "https://login.microsoftonline.com/${data.azuread_client_config.current.tenant_id}/v2.0"
}

data "azuread_client_config" "current" {}

data "azuread_application_published_app_ids" "well_known" {}

data "azuread_service_principal" "msgraph" {
  client_id = data.azuread_application_published_app_ids.well_known.result["MicrosoftGraph"]
}

resource "azuread_application" "this" {
  for_each = local.apps

  display_name                 = each.value.display_name
  description                  = each.value.description
  notes                        = "Managed by Terraform in platform/identity. Permissions: platform/identity/permissions.json."
  sign_in_audience             = "AzureADMultipleOrgs"
  owners                       = distinct(concat([data.azuread_client_config.current.object_id], var.owner_object_ids))
  prevent_duplicate_names      = true
  service_management_reference = var.service_management_reference

  web {
    redirect_uris = var.consent_redirect_uris
  }

  required_resource_access {
    resource_app_id = data.azuread_service_principal.msgraph.client_id

    dynamic "resource_access" {
      for_each = toset(each.value.permissions)
      content {
        id   = data.azuread_service_principal.msgraph.app_role_ids[resource_access.value]
        type = "Role" # application permission, not delegated
      }
    }
  }

  lifecycle {
    precondition {
      condition     = length(local.forbidden_requested) == 0
      error_message = "High-risk Graph permissions need an ADR: ${join(", ", local.forbidden_requested)}"
    }
  }
}

# Service principals in the home tenant, so Vendcraft can also scan the tenant it runs in.
resource "azuread_service_principal" "this" {
  for_each = azuread_application.this

  client_id                    = each.value.client_id
  owners                       = each.value.owners
  app_role_assignment_required = true
  notes                        = each.value.notes
}

resource "azuread_application_federated_identity_credential" "worker" {
  for_each = var.worker_identity_principal_id == null ? {} : azuread_application.this

  application_id = each.value.id
  display_name   = "vendcraft-worker"
  description    = "Trusts only the Vendcraft worker's managed identity. No secrets."
  audiences      = [local.fic_audience]
  issuer         = local.fic_issuer
  subject        = var.worker_identity_principal_id
}
