# Runs with `terraform test` against a mock azuread provider: no Azure sign-in,
# no tenant changes. Checks the guardrails in the app registrations.

mock_provider "azuread" {
  # Computed IDs must look real: the provider validates GUIDs and resource ID formats.
  mock_resource "azuread_application" {
    defaults = {
      id        = "/applications/44444444-4444-4444-4444-444444444444"
      client_id = "55555555-5555-5555-5555-555555555555"
      object_id = "44444444-4444-4444-4444-444444444444"
    }
  }

  mock_resource "azuread_service_principal" {
    defaults = {
      id        = "/servicePrincipals/66666666-6666-6666-6666-666666666666"
      object_id = "66666666-6666-6666-6666-666666666666"
    }
  }

  mock_data "azuread_client_config" {
    defaults = {
      tenant_id = "11111111-1111-1111-1111-111111111111"
      object_id = "22222222-2222-2222-2222-222222222222"
    }
  }

  mock_data "azuread_application_published_app_ids" {
    defaults = {
      result = { MicrosoftGraph = "00000003-0000-0000-c000-000000000000" }
    }
  }

  mock_data "azuread_service_principal" {
    defaults = {
      client_id = "00000003-0000-0000-c000-000000000000"
      app_role_ids = {
        "AuditLog.Read.All"                      = "b0afded3-3588-46d8-8b3d-9842eff778da"
        "DeviceManagementConfiguration.Read.All" = "dc377aa6-52d8-4e23-b271-2a7ae04cedf3"
        "Directory.Read.All"                     = "7ab1d382-f21e-4acd-a863-ba3e13f7da61"
        "Policy.Read.All"                        = "246dd0d5-5bd0-4def-940b-0421030a5b68"
        "Reports.Read.All"                       = "230c1aed-a721-4c5d-9cb4-a90514e508ef"
        "RoleManagement.Read.Directory"          = "483bed4a-2ad3-4361-a73b-c83ccdbdc53c"
        "Application.ReadWrite.OwnedBy"          = "18a4783c-866b-4cc7-a460-3d5e5662c884"
        "Group.ReadWrite.All"                    = "62a82d76-70ea-41e2-9197-370581804d09"
        "Policy.ReadWrite.ConditionalAccess"     = "01c0a623-fc9b-48e9-b794-0756f8e8f067"
        "Directory.ReadWrite.All"                = "19dbc75e-c2e2-444c-a770-ec69d8559fc7"
      }
    }
  }
}

run "both_apps_are_multi_tenant_without_secrets" {
  command = apply

  assert {
    condition     = alltrue([for app in azuread_application.this : app.sign_in_audience == "AzureADMultipleOrgs"])
    error_message = "Both apps must be multi-tenant so other tenants can consent."
  }

  assert {
    condition     = alltrue([for app in azuread_application.this : length(app.password) == 0])
    error_message = "Apps must not have client secrets (ADR 0006)."
  }
}

run "reader_requests_only_read_permissions" {
  command = apply

  assert {
    condition = alltrue([
      for p in output.requested_permissions.reader : !strcontains(p, "ReadWrite")
    ])
    error_message = "Vendcraft Reader must be read-only."
  }

  assert {
    condition = alltrue([
      for access in one(azuread_application.this["reader"].required_resource_access).resource_access :
      access.type == "Role"
    ])
    error_message = "Permissions must be application permissions (Role), not delegated."
  }
}

run "no_high_risk_permissions" {
  command = apply

  assert {
    condition = length(setintersection(
      toset(flatten(values(output.requested_permissions))),
      toset(["Directory.ReadWrite.All", "RoleManagement.ReadWrite.Directory", "AppRoleAssignment.ReadWrite.All"])
    )) == 0
    error_message = "High-risk Graph permissions need an ADR."
  }
}

run "no_federated_credential_until_worker_identity_exists" {
  command = apply

  assert {
    condition     = length(azuread_application_federated_identity_credential.worker) == 0
    error_message = "No trust should exist before the worker identity is known."
  }
}

run "worker_identity_is_trusted_by_both_apps" {
  command = apply

  variables {
    worker_identity_principal_id = "33333333-3333-3333-3333-333333333333"
  }

  assert {
    condition     = length(azuread_application_federated_identity_credential.worker) == 2
    error_message = "Both apps must trust the worker identity."
  }

  assert {
    condition = alltrue([
      for fic in azuread_application_federated_identity_credential.worker :
      fic.subject == "33333333-3333-3333-3333-333333333333"
      && length(fic.audiences) == 1
      && one(fic.audiences) == "api://AzureADTokenExchange"
      && fic.issuer == "https://login.microsoftonline.com/11111111-1111-1111-1111-111111111111/v2.0"
    ])
    error_message = "Federated credentials must trust exactly the worker identity in the home tenant."
  }
}

run "rejects_a_malformed_worker_identity" {
  command = plan

  variables {
    worker_identity_principal_id = "not-a-guid"
  }

  expect_failures = [var.worker_identity_principal_id]
}

run "rejects_plain_http_redirects" {
  command = plan

  variables {
    consent_redirect_uris = ["http://vendcraft.example.com/consented"]
  }

  expect_failures = [var.consent_redirect_uris]
}
