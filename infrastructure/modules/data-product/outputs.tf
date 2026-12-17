output "dataset_id" {
  value = local.bigquery_enabled ? google_bigquery_dataset.this[0].dataset_id : null
}
output "topic_id" {
  value = local.pubsub_enabled ? google_pubsub_topic.this[0].id : null
}
output "subscription_id" {
  value = local.pubsub_enabled ? google_pubsub_subscription.this[0].id : null
}
