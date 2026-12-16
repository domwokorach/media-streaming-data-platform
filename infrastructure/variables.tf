variable "project_id" {
  type        = string
  description = "Existing dedicated GCP project with billing enabled."
}
variable "region" {
  type        = string
  default     = "europe-west2"
  description = "Region for Cloud Run, BigQuery and Dataflow."
}
variable "container_image" {
  type        = string
  default     = ""
  description = "Artifact Registry image URI (prefer immutable digest). Empty provisions infrastructure without Cloud Run."
}
variable "invoker_member" {
  type        = string
  default     = ""
  description = "Optional explicit Cloud Run invoker, e.g. user:engineer@example.com."
  validation {
    condition     = var.invoker_member == "" || can(regex("^(user|serviceAccount|group):.+$", var.invoker_member))
    error_message = "Specify a user, group or service account, not public access."
  }
}
variable "notification_channels" {
  type        = list(string)
  default     = []
  description = "Existing Cloud Monitoring notification channel resource names."
}
