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

# The public demo runs on a daily snapshot and holds no credential for the data. Two narrow identities make
# that possible (docs/adr/0002-two-narrow-identities.md):
#
#   sp-snapshot  builds the snapshot in GitHub Actions. It may read the gold tables and the quarantine and
#                nothing else. Its schema grants live in the bundle (resources/foundations.yml), not here.
#   sp-llm       is the public host's one credential. It may call the language model endpoint and has no
#                grant on any catalog, schema or table, so it cannot read data even if it leaks.
resource "databricks_service_principal" "snapshot" {
  display_name = "sp-snapshot"

  # It runs SQL on the warehouse through the API. This entitlement cannot be combined with workspace_consume.
  databricks_sql_access = true
}

resource "databricks_service_principal" "llm" {
  display_name      = "sp-llm"
  workspace_consume = true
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

# sp-snapshot needs to see the catalog to read the schemas inside it. sp-llm gets no grant at all.
resource "databricks_grant" "snapshot_catalog" {
  for_each   = local.environments
  catalog    = each.value.catalog
  principal  = databricks_service_principal.snapshot.application_id
  privileges = ["USE_CATALOG"]
}
