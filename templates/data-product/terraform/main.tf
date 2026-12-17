# Generated root configuration for one data product in one environment.
# Do not edit by hand: regenerate with `python -m catalog scaffold`.
# Values come from terraform.tfvars.json, which is rendered from the validated manifest.
terraform {
  required_version = ">= 1.6, < 2.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
  # Partial configuration: CI supplies the protected state bucket and a per-product prefix.
  backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region
}

module "data_product" {
  source                   = "../../../modules/data-product"
  name                     = var.name
  environment              = var.environment
  region                   = var.region
  owner                    = var.owner
  domain                   = var.domain
  classification           = var.classification
  contains_personal_data   = var.contains_personal_data
  bigquery                 = var.bigquery
  pubsub                   = var.pubsub
  readers                  = var.readers
  writers                  = var.writers
  freshness_target_minutes = var.freshness_target_minutes
}
