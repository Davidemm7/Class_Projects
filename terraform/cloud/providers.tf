# Provider + backend wiring for the EU-sovereign deployment.
terraform {
  required_version = ">= 1.5"
  required_providers {
    scaleway = { source = "scaleway/scaleway", version = "~> 2.40" }
    null     = { source = "hashicorp/null", version = "~> 3.2" }
    local    = { source = "hashicorp/local", version = "~> 2.5" }
  }
}

provider "scaleway" {
  region = var.region
  zone   = var.zone
}
