output "service_url" {
  description = "Cloud Run URL of the agent API."
  value       = google_cloud_run_v2_service.agent.uri
}

output "service_account" {
  description = "Runtime service account (least privilege)."
  value       = google_service_account.agent.email
}

output "image_repository" {
  description = "Artifact Registry repository for the agent image."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.agent.repository_id}"
}
