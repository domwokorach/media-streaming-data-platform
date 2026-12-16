output "api_url" {
  value = try(google_cloud_run_v2_service.ingestion[0].uri, null)
}
output "registry" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}
output "subscription" {
  value = google_pubsub_subscription.processing.id
}
output "rejected_topic" {
  value = google_pubsub_topic.rejected.id
}
output "worker_service_account" {
  value = google_service_account.worker.email
}
output "staging_bucket" {
  value = google_storage_bucket.staging.name
}
output "raw_table" {
  value = "${var.project_id}:${google_bigquery_dataset.raw.dataset_id}.${google_bigquery_table.events.table_id}"
}
