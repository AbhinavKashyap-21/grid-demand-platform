output "extract_application_id" {
  value = databricks_service_principal.extract.application_id
}

output "pipeline_application_id" {
  value = databricks_service_principal.pipeline.application_id
}
