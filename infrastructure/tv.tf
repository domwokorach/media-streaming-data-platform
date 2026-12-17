# UK TV / streaming ingestion: BigQuery tables, secret containers and an hourly scheduled job.
# Secret VALUES are never managed here: add versions out-of-band (gcloud / console) so they stay out of state.

variable "tv_ingestion_schedule" {
  type        = string
  default     = "17 * * * *"
  description = "Cron schedule for the TV ingestion Cloud Run Job."
}

locals {
  tv_secrets = toset(["tv-admin-api-key", "tv-operator-api-key", "tv-cron-secret", "tv-youtube-api-key"])
  tv_programme_schema = [
    for name, type in {
      programme_id = "INTEGER", name = "STRING", network = "STRING", streaming_platform = "STRING",
      country      = "STRING", genres = "STRING", language = "STRING", runtime = "INTEGER", rating = "FLOAT",
      status       = "STRING", description = "STRING", image = "STRING", source_url = "STRING", premiered = "STRING",
      ingested_at  = "TIMESTAMP", last_updated = "TIMESTAMP"
    } : { name = name, type = type, mode = "NULLABLE" }
  ]
  tv_episode_schema = [
    for name, type in {
      episode_id   = "INTEGER", programme_id = "INTEGER", title = "STRING", season = "INTEGER", number = "INTEGER",
      network      = "STRING", streaming_platform = "STRING", country = "STRING", schedule_kind = "STRING",
      airstamp     = "TIMESTAMP", broadcast_date = "STRING", broadcast_time = "STRING", runtime = "INTEGER",
      description  = "STRING", image = "STRING", source_url = "STRING", ingested_at = "TIMESTAMP",
      last_updated = "TIMESTAMP"
    } : { name = name, type = type, mode = "NULLABLE" }
  ]
}

resource "google_service_account" "tv_job" {
  account_id   = "tv-ingestion-job"
  display_name = "TV ingestion job (BigQuery writer only)"
}

resource "google_service_account" "tv_scheduler" {
  account_id   = "tv-ingestion-scheduler"
  display_name = "Cloud Scheduler caller for the TV ingestion job"
}

resource "google_bigquery_dataset" "tv" {
  dataset_id                 = "tv"
  location                   = var.region
  delete_contents_on_destroy = false
}

resource "google_bigquery_table" "tv_programmes" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "tv_programmes"
  deletion_protection = true
  schema              = jsonencode(local.tv_programme_schema)
}

resource "google_bigquery_table" "tv_episodes" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "tv_episodes"
  deletion_protection = true
  schema              = jsonencode(local.tv_episode_schema)
}

# Exact de-duplication: keep the most recent ingestion of each id.
resource "google_bigquery_table" "tv_programmes_latest" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "tv_programmes_latest"
  deletion_protection = false
  view {
    use_legacy_sql = false
    query          = "SELECT * FROM `${var.project_id}.${google_bigquery_dataset.tv.dataset_id}.tv_programmes` QUALIFY ROW_NUMBER() OVER (PARTITION BY programme_id ORDER BY ingested_at DESC) = 1"
  }
  depends_on = [google_bigquery_table.tv_programmes]
}

resource "google_bigquery_table" "tv_episodes_latest" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "tv_episodes_latest"
  deletion_protection = false
  view {
    use_legacy_sql = false
    query          = "SELECT * FROM `${var.project_id}.${google_bigquery_dataset.tv.dataset_id}.tv_episodes` QUALIFY ROW_NUMBER() OVER (PARTITION BY episode_id ORDER BY ingested_at DESC) = 1"
  }
  depends_on = [google_bigquery_table.tv_episodes]
}

# Least privilege: the job may write to the tv dataset only, and run BigQuery jobs.
resource "google_bigquery_dataset_iam_member" "tv_job_write" {
  dataset_id = google_bigquery_dataset.tv.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.tv_job.email}"
}

resource "google_project_iam_member" "tv_job_bq" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.tv_job.email}"
}

resource "google_secret_manager_secret" "tv" {
  for_each  = local.tv_secrets
  secret_id = each.key
  replication {
    auto {}
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_iam_member" "tv_ingestion_reads" {
  for_each  = local.tv_secrets
  secret_id = google_secret_manager_secret.tv[each.key].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.ingestion.email}"
}

resource "google_cloud_run_v2_job" "tv_ingestion" {
  count               = var.container_image == "" ? 0 : 1
  name                = "tv-ingestion"
  location            = var.region
  deletion_protection = false
  template {
    template {
      service_account = google_service_account.tv_job.email
      max_retries     = 1
      timeout         = "300s"
      containers {
        image   = var.container_image
        command = ["python", "-m", "services.tv.cli", "refresh"]
        env {
          name  = "BIGQUERY_TV_DATASET"
          value = "${var.project_id}.${google_bigquery_dataset.tv.dataset_id}"
        }
        env {
          name  = "TVMAZE_ENABLED"
          value = "true"
        }
        resources {
          limits = { cpu = "1", memory = "512Mi" }
        }
      }
    }
  }
  depends_on = [google_project_service.api]
}

resource "google_cloud_run_v2_job_iam_member" "tv_scheduler_runs" {
  count    = var.container_image == "" ? 0 : 1
  location = var.region
  name     = google_cloud_run_v2_job.tv_ingestion[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.tv_scheduler.email}"
}

resource "google_cloud_scheduler_job" "tv_ingestion" {
  count     = var.container_image == "" ? 0 : 1
  name      = "tv-ingestion-hourly"
  region    = var.region
  schedule  = var.tv_ingestion_schedule
  time_zone = "Etc/UTC"
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.tv_ingestion[0].name}:run"
    oauth_token {
      service_account_email = google_service_account.tv_scheduler.email
    }
  }
}

# Vercel has no Google Application Default Credentials, so the public dashboard's serverless instances reach the warehouse
# with this dedicated service account. Least privilege: write/read the tv dataset only, plus run query jobs. The key is
# created outside Terraform (`gcloud iam service-accounts keys create`) so it never enters state; rotate it regularly.
resource "google_service_account" "tv_vercel" {
  account_id   = "tv-vercel-runtime"
  display_name = "Vercel serverless runtime: tv dataset only"
}

resource "google_bigquery_dataset_iam_member" "tv_vercel_data" {
  dataset_id = google_bigquery_dataset.tv.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.tv_vercel.email}"
}

resource "google_project_iam_member" "tv_vercel_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.tv_vercel.email}"
}
