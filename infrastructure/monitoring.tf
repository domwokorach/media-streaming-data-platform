resource "google_monitoring_alert_policy" "backlog_age" {
  display_name          = "Media platform: oldest unacknowledged event > 5m"
  combiner              = "OR"
  notification_channels = var.notification_channels
  conditions {
    display_name = "Backlog age above 300 seconds"
    condition_threshold {
      filter          = "resource.type = \"pubsub_subscription\" AND metric.type = \"pubsub.googleapis.com/subscription/oldest_unacked_message_age\" AND resource.labels.subscription_id = \"${google_pubsub_subscription.processing.name}\""
      comparison      = "COMPARISON_GT"
      threshold_value = 300
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
  documentation {
    content   = "Inspect Dataflow job status, worker errors and BigQuery insert failures. See docs/runbooks/backlog.md."
    mime_type = "text/markdown"
  }
  depends_on = [google_project_service.api]
}

resource "google_monitoring_dashboard" "operations" {
  dashboard_json = file("${path.module}/../monitoring/dashboard.json")
  depends_on     = [google_project_service.api]
}
