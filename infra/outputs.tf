output "extract_application_id" {
  value = databricks_service_principal.extract.application_id
}

output "pipeline_application_id" {
  value = databricks_service_principal.pipeline.application_id
}

output "snapshot_application_id" {
  value = databricks_service_principal.snapshot.application_id
}

output "llm_application_id" {
  value = databricks_service_principal.llm.application_id
}
