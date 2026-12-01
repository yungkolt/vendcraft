terraform {
  required_version = ">= 1.9"

  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.0"
    }
  }
}

# Authenticates as whoever runs Terraform (az login locally, OIDC in CI) and
# creates the apps in that home tenant.
provider "azuread" {}
