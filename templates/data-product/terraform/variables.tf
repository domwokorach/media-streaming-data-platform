variable "project_id" { type = string }
variable "name" { type = string }
variable "environment" { type = string }
variable "region" { type = string }
variable "owner" { type = string }
variable "domain" { type = string }
variable "classification" { type = string }
variable "contains_personal_data" { type = bool }
variable "bigquery" {
  type = object({
    dataset        = string
    retention_days = number
  })
  default = null
}
variable "pubsub" {
  type = object({
    topic        = string
    subscription = string
  })
  default = null
}
variable "readers" { type = list(string) }
variable "writers" { type = list(string) }
variable "freshness_target_minutes" { type = number }
