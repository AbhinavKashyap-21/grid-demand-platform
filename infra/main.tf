terraform {
  required_version = ">= 1.6"
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.0"
    }
  }
}

# Host and credentials come from DATABRICKS_* environment variables.
provider "databricks" {}

# Schemas, the landing volume and their grants belong to the bundle (resources/foundations.yml).
# Catalogs are not managed here: Free Edition (Default Storage) cannot create them through the API.
# Create grid_dev and grid_prod in the Databricks UI first.
locals {
  environments = {
    for env in ["dev", "prod"] : env => {
      catalog = var.separate_catalogs ? "grid_${env}" : var.existing_catalog
      prefix  = var.separate_catalogs ? "" : "${env}_"
    }
  }
}

resource "databricks_secret_scope" "grid" {
  name = "grid"
}

resource "databricks_service_principal" "extract" {
  display_name = "sp-extract"

  # Without a workspace entitlement every API call, including file upload, returns 403.
  workspace_consume = true
}

resource "databricks_service_principal" "pipeline" {
  display_name = "sp-pipeline"
}

# databricks_grant (singular) adds one principal and leaves other grants in place,
# which matters when an existing shared catalog is used.
resource "databricks_grant" "extract_catalog" {
  for_each   = local.environments
  catalog    = each.value.catalog
  principal  = databricks_service_principal.extract.application_id
  privileges = ["USE_CATALOG"]
}

resource "databricks_grant" "pipeline_catalog" {
  for_each   = local.environments
  catalog    = each.value.catalog
  principal  = databricks_service_principal.pipeline.application_id
  privileges = ["USE_CATALOG"]
}
