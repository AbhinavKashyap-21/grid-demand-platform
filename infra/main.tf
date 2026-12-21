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

# Catalogs are not managed here: Free Edition (Default Storage) cannot create them through the API.
# Create grid_dev and grid_prod in the Databricks UI first.
locals {
  environments = {
    for env in ["dev", "prod"] : env => {
      catalog = var.separate_catalogs ? "grid_${env}" : var.existing_catalog
      prefix  = var.separate_catalogs ? "" : "${env}_"
    }
  }
  layers = ["bronze", "silver", "gold", "ml", "ops"]
  schemas = {
    for pair in setproduct(keys(local.environments), local.layers) :
    "${pair[0]}.${pair[1]}" => { env = pair[0], layer = pair[1] }
  }
}

resource "databricks_schema" "layer" {
  for_each     = local.schemas
  catalog_name = local.environments[each.value.env].catalog
  name         = "${local.environments[each.value.env].prefix}${each.value.layer}"
}

resource "databricks_volume" "landing" {
  for_each     = local.environments
  catalog_name = each.value.catalog
  schema_name  = databricks_schema.layer["${each.key}.bronze"].name
  name         = "landing"
  volume_type  = "MANAGED"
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

resource "databricks_grant" "extract_schema" {
  for_each   = local.environments
  schema     = databricks_schema.layer["${each.key}.bronze"].id
  principal  = databricks_service_principal.extract.application_id
  privileges = ["USE_SCHEMA"]
}

resource "databricks_grant" "extract_volume" {
  for_each   = local.environments
  volume     = databricks_volume.landing[each.key].id
  principal  = databricks_service_principal.extract.application_id
  privileges = ["READ_VOLUME", "WRITE_VOLUME"]
}

resource "databricks_grant" "pipeline_catalog" {
  for_each   = local.environments
  catalog    = each.value.catalog
  principal  = databricks_service_principal.pipeline.application_id
  privileges = ["USE_CATALOG"]
}

resource "databricks_grant" "pipeline_schema" {
  for_each  = local.schemas
  schema    = databricks_schema.layer[each.key].id
  principal = databricks_service_principal.pipeline.application_id
  privileges = [
    "USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE",
    "CREATE_MATERIALIZED_VIEW", "CREATE_MODEL", "CREATE_FUNCTION",
  ]
}

resource "databricks_grant" "pipeline_volume" {
  for_each   = local.environments
  volume     = databricks_volume.landing[each.key].id
  principal  = databricks_service_principal.pipeline.application_id
  privileges = ["READ_VOLUME"]
}
