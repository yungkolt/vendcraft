variable "name_prefix" {
  description = "Prefix for the app display names, e.g. \"Vendcraft\" or \"Vendcraft Dev\"."
  type        = string
  default     = "Vendcraft"
}

variable "worker_identity_principal_id" {
  description = <<-EOT
    Object (principal) ID of the worker's user-assigned managed identity in the
    home tenant. When set, both apps trust it through a federated identity
    credential, so the worker gets tokens for managed tenants without any
    secret. Leave null until the identity exists (Phase 12).
  EOT
  type        = string
  default     = null

  validation {
    condition = var.worker_identity_principal_id == null || can(
      regex("^[0-9a-fA-F-]{36}$", var.worker_identity_principal_id)
    )
    error_message = "worker_identity_principal_id must be a GUID."
  }
}

variable "consent_redirect_uris" {
  description = "Where Microsoft sends the tenant admin after granting admin consent."
  type        = list(string)
  default     = ["http://localhost:5173/onboarding/consented"]

  validation {
    condition = alltrue([
      for uri in var.consent_redirect_uris :
      startswith(uri, "https://") || startswith(uri, "http://localhost")
    ])
    error_message = "Redirect URIs must use https (http is allowed only for localhost)."
  }
}

variable "owner_object_ids" {
  description = "Extra owners for the app registrations (the identity running Terraform is always one)."
  type        = list(string)
  default     = []
}

variable "service_management_reference" {
  description = "Optional reference (ticket, CMDB ID) recorded on the app registrations."
  type        = string
  default     = null
}
