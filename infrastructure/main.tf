locals {
  apis = toset([
    "artifactregistry.googleapis.com", "bigquery.googleapis.com", "compute.googleapis.com",
    "dataflow.googleapis.com", "iam.googleapis.com", "logging.googleapis.com",
    "monitoring.googleapis.com", "pubsub.googleapis.com", "run.googleapis.com",
    "storage.googleapis.com", "cloudresourcemanager.googleapis.com",
    "cloudscheduler.googleapis.com", "secretmanager.googleapis.com"
  ])
  event_fields = [
    { name = "event_id", type = "STRING", mode = "REQUIRED" },
    { name = "event_type", type = "STRING", mode = "REQUIRED" },
    { name = "viewer_id", type = "STRING", mode = "REQUIRED" },
    { name = "programme_id", type = "STRING", mode = "REQUIRED" },
    { name = "device_type", type = "STRING", mode = "REQUIRED" },
    { name = "region", type = "STRING", mode = "REQUIRED" },
    { name = "timestamp", type = "TIMESTAMP", mode = "REQUIRED" },
    { name = "watch_seconds", type = "INTEGER", mode = "REQUIRED" },
    { name = "schema_version", type = "INTEGER", mode = "REQUIRED" }
  ]
}
resource "google_project_service" "api" {
  for_each           = local.apis
  service            = each.value
  disable_on_destroy = false
}
resource "google_artifact_registry_repository" "images" {
  location      = var.region
  repository_id = "media-platform"
  format        = "DOCKER"
  depends_on    = [google_project_service.api]
}
resource "google_service_account" "ingestion" {
  account_id   = "media-ingestion"
  display_name = "Media ingestion runtime"
  depends_on   = [google_project_service.api]
}
resource "google_service_account" "worker" {
  account_id   = "media-dataflow"
  display_name = "Media Dataflow worker"
  depends_on   = [google_project_service.api]
}
resource "google_pubsub_topic" "events" {
  name       = "viewing-events"
  depends_on = [google_project_service.api]
}
resource "google_pubsub_topic" "rejected" {
  name       = "rejected-events"
  depends_on = [google_project_service.api]
}
resource "google_pubsub_subscription" "processing" {
  name                       = "viewing-events-processing"
  topic                      = google_pubsub_topic.events.id
  message_retention_duration = "604800s"
  ack_deadline_seconds       = 60
}
resource "google_pubsub_subscription" "rejected" {
  name                       = "rejected-events-review"
  topic                      = google_pubsub_topic.rejected.id
  message_retention_duration = "604800s"
}
resource "google_pubsub_topic_iam_member" "publish" {
  topic  = google_pubsub_topic.events.name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${google_service_account.ingestion.email}"
}
resource "google_pubsub_subscription_iam_member" "consume" {
  subscription = google_pubsub_subscription.processing.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${google_service_account.worker.email}"
}
resource "google_pubsub_topic_iam_member" "reject" {
  topic  = google_pubsub_topic.rejected.name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${google_service_account.worker.email}"
}
resource "google_bigquery_dataset" "raw" {
  dataset_id                 = "media_raw"
  location                   = var.region
  delete_contents_on_destroy = false
  depends_on                 = [google_project_service.api]
}
resource "google_bigquery_table" "events" {
  dataset_id          = google_bigquery_dataset.raw.dataset_id
  table_id            = "viewing_events"
  deletion_protection = true
  schema              = jsonencode(local.event_fields)
  time_partitioning {
    type          = "DAY"
    field         = "timestamp"
    expiration_ms = 2592000000
  }
  clustering = ["programme_id", "event_type"]
}
resource "google_bigquery_dataset" "analytics" {
  dataset_id                 = "media_analytics"
  location                   = var.region
  delete_contents_on_destroy = false
  depends_on                 = [google_project_service.api]
}
resource "google_bigquery_dataset_iam_member" "worker_write" {
  dataset_id = google_bigquery_dataset.raw.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.worker.email}"
}
resource "google_storage_bucket" "staging" {
  name                        = "${var.project_id}-media-stage"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  lifecycle_rule {
    condition { age = 14 }
    action { type = "Delete" }
  }
  depends_on = [google_project_service.api]
}
resource "google_storage_bucket_iam_member" "worker_stage" {
  bucket = google_storage_bucket.staging.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.worker.email}"
}
resource "google_project_iam_member" "worker" {
  project = var.project_id
  role    = "roles/dataflow.worker"
  member  = "serviceAccount:${google_service_account.worker.email}"
}
resource "google_cloud_run_v2_service" "ingestion" {
  count               = var.container_image == "" ? 0 : 1
  name                = "media-ingestion"
  location            = var.region
  deletion_protection = false
  ingress             = "INGRESS_TRAFFIC_ALL"
  template {
    service_account = google_service_account.ingestion.email
    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }
    containers {
      image = var.container_image
      env {
        name  = "EVENT_BACKEND"
        value = "pubsub"
      }
      env {
        name  = "PUBSUB_TOPIC"
        value = google_pubsub_topic.events.id
      }
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
    }
  }
  depends_on = [google_pubsub_topic_iam_member.publish, google_project_service.api]
}
resource "google_cloud_run_v2_service_iam_member" "invoke" {
  count    = var.container_image != "" && var.invoker_member != "" ? 1 : 0
  location = var.region
  name     = google_cloud_run_v2_service.ingestion[0].name
  role     = "roles/run.invoker"
  member   = var.invoker_member
}
