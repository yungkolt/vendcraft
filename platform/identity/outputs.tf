output "reader_client_id" {
  description = "Application (client) ID of Vendcraft Reader. Set as VENDCRAFT_READER_APP_CLIENT_ID."
  value       = azuread_application.this["reader"].client_id
}

output "operator_client_id" {
  description = "Application (client) ID of Vendcraft Operator. Set as VENDCRAFT_OPERATOR_APP_CLIENT_ID."
  value       = azuread_application.this["operator"].client_id
}

output "home_tenant_id" {
  description = "Tenant the apps live in."
  value       = data.azuread_client_config.current.tenant_id
}

output "requested_permissions" {
  description = "Graph application permissions each app requests."
  value       = { for key, app in local.apps : key => sort(app.permissions) }
}

output "federated_credentials" {
  description = "Federated identity credentials trusting the worker, per app (empty until a worker identity is set)."
  value = {
    for key, fic in azuread_application_federated_identity_credential.worker :
    key => { issuer = fic.issuer, subject = fic.subject, audiences = fic.audiences }
  }
}
