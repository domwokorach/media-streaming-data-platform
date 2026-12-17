variable "name" {
  type        = string
  description = "Data product name (metadata.name), a lowercase slug."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,61}[a-z0-9]$", var.name))
    error_message = "name must be a lowercase slug."
  }
}
variable "environment" {
  type        = string
  description = "dev, staging or prod."
  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be dev, staging or prod."
  }
}
variable "region" {
  type        = string
  description = "Approved GCP region."
}
variable "owner" {
  type        = string
  description = "Owning team slug, applied as a resource label."
}
variable "domain" {
  type        = string
  default     = "unassigned"
  description = "Business domain slug, applied as a resource label."
}
variable "classification" {
  type        = string
  description = "public, internal, confidential or restricted."
  validation {
    condition     = contains(["public", "internal", "confidential", "restricted"], var.classification)
    error_message = "classification is not recognised."
  }
}
variable "contains_personal_data" {
  type    = bool
  default = false
}
variable "bigquery" {
  type = object({
    dataset        = string
    retention_days = number
  })
  default     = null
  description = "BigQuery dataset, or null for none."
}
variable "pubsub" {
  type = object({
    topic        = string
    subscription = string
  })
  default     = null
  description = "Pub/Sub topic and pull subscription, or null for none."
}
variable "readers" {
  type        = list(string)
  default     = []
  description = "IAM members granted read access (group:, user: or serviceAccount:)."
  validation {
    condition     = alltrue([for m in var.readers : can(regex("^(group|user|serviceAccount):", m))])
    error_message = "readers must be named IAM members; public principals are not allowed."
  }
}
variable "writers" {
  type        = list(string)
  default     = []
  description = "IAM members granted write access (group:, user: or serviceAccount:)."
  validation {
    condition     = alltrue([for m in var.writers : can(regex("^(group|user|serviceAccount):", m))])
    error_message = "writers must be named IAM members; public principals are not allowed."
  }
}
variable "freshness_target_minutes" {
  type        = number
  default     = 60
  description = "Alert when the oldest unacknowledged message is older than this."
}
variable "notification_channels" {
  type        = list(string)
  default     = []
  description = "Existing Cloud Monitoring notification channel resource names."
}
