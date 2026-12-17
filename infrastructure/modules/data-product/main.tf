# One data product: an optional BigQuery dataset, an optional Pub/Sub topic with a pull
# subscription, least-privilege IAM for the approved principals, and a backlog alert.
# Monitoring and IAM are always on; the platform schema does not allow disabling them.
locals {
  labels = {
    data-product   = var.name
    environment    = var.environment
    owner          = var.owner
    domain         = var.domain
    classification = var.classification
    personal-data  = var.contains_personal_data ? "yes" : "no"
    managed-by     = "data-product-platform"
  }
  bigquery_enabled = var.bigquery != null
  pubsub_enabled   = var.pubsub != null
}

resource "google_bigquery_dataset" "this" {
  count                       = local.bigquery_enabled ? 1 : 0
  dataset_id                  = var.bigquery.dataset
  location                    = var.region
  description                 = "Data product ${var.name} (${var.environment})"
  default_table_expiration_ms = var.bigquery.retention_days * 86400000
  delete_contents_on_destroy  = false
  labels                      = local.labels

  # Deletion protection: removing a dataset requires a reviewed change to this module.
  lifecycle {
    prevent_destroy = true
  }
}

resource "google_bigquery_dataset_iam_member" "readers" {
  for_each   = local.bigquery_enabled ? toset(var.readers) : toset([])
  dataset_id = google_bigquery_dataset.this[0].dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = each.value
}

resource "google_bigquery_dataset_iam_member" "writers" {
  for_each   = local.bigquery_enabled ? toset(var.writers) : toset([])
  dataset_id = google_bigquery_dataset.this[0].dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = each.value
}

resource "google_pubsub_topic" "this" {
  count                      = local.pubsub_enabled ? 1 : 0
  name                       = var.pubsub.topic
  message_retention_duration = "604800s"
  labels                     = local.labels
}

resource "google_pubsub_subscription" "this" {
  count                      = local.pubsub_enabled ? 1 : 0
  name                       = var.pubsub.subscription
  topic                      = google_pubsub_topic.this[0].id
  ack_deadline_seconds       = 60
  message_retention_duration = "604800s"
  labels                     = local.labels
  expiration_policy {
    ttl = ""
  }
}

resource "google_pubsub_topic_iam_member" "writers" {
  for_each = local.pubsub_enabled ? toset(var.writers) : toset([])
  topic    = google_pubsub_topic.this[0].name
  role     = "roles/pubsub.publisher"
  member   = each.value
}

resource "google_pubsub_subscription_iam_member" "readers" {
  for_each     = local.pubsub_enabled ? toset(var.readers) : toset([])
  subscription = google_pubsub_subscription.this[0].name
  role         = "roles/pubsub.subscriber"
  member       = each.value
}

resource "google_monitoring_alert_policy" "backlog_age" {
  count                 = local.pubsub_enabled ? 1 : 0
  display_name          = "${var.name} (${var.environment}): oldest unacked message age"
  combiner              = "OR"
  notification_channels = var.notification_channels
  user_labels           = local.labels
  conditions {
    display_name = "Oldest unacked message older than the freshness target"
    condition_threshold {
      filter          = "resource.type = \"pubsub_subscription\" AND resource.label.subscription_id = \"${var.pubsub.subscription}\" AND metric.type = \"pubsub.googleapis.com/subscription/oldest_unacked_message_age\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.freshness_target_minutes * 60
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
}
