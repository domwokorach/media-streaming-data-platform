# Analytics warehouse (dimensional model) in the `tv` dataset created in tv.tf.
# Facts are partitioned by date and clustered by the common filter columns. Loads are append-only with an
# ingested_at column; the *_latest views / QUALIFY de-duplicate exactly. Unique viewers are NOT stored in additive
# columns: reach rows carry their own period_type and must never be summed across periods.

locals {
  wh_tables = {
    fact_tv_schedule = {
      partition = "broadcast_date"
      cluster   = ["schedule_kind", "channel_id"]
      schema = {
        episode_id      = "INTEGER", programme_id = "INTEGER", channel_id = "STRING", platform_id = "STRING",
        schedule_kind   = "STRING", broadcast_date = "DATE", broadcast_utc = "TIMESTAMP", broadcast_time_london = "STRING",
        runtime_minutes = "INTEGER", ingested_at = "TIMESTAMP"
      }
    }
    fact_audience_viewing = {
      partition = "obs_date"
      cluster   = ["channel_id", "measure", "classification"]
      schema = {
        obs_date         = "DATE", period_type = "STRING", channel_id = "STRING", programme_id = "INTEGER", region_id = "STRING",
        demographic_id   = "STRING", measure = "STRING", value = "FLOAT", unit = "STRING", source = "STRING",
        measurement_type = "STRING", classification = "STRING", imported_at = "TIMESTAMP"
      }
    }
    fact_population = {
      partition = "reference_date"
      cluster   = ["region_id", "demographic_id"]
      schema = {
        reference_date = "DATE", region_id = "STRING", demographic_id = "STRING", population = "INTEGER", source = "STRING",
        dataset        = "STRING", edition = "STRING", fetched_at = "TIMESTAMP"
      }
    }
    fact_streaming_rankings = {
      partition = "week"
      cluster   = ["source", "category"]
      schema = {
        week           = "DATE", country = "STRING", category = "STRING", rank = "INTEGER", title = "STRING", season_title = "STRING",
        weeks_in_top10 = "INTEGER", source = "STRING", ingested_at = "TIMESTAMP"
      }
    }
    fact_api_ingestion = {
      partition = "run_date"
      cluster   = ["status", "trigger"]
      schema = {
        run_id     = "INTEGER", run_date = "DATE", started_at = "TIMESTAMP", finished_at = "TIMESTAMP", trigger = "STRING",
        mode       = "STRING", status = "STRING", programmes = "INTEGER", episodes = "INTEGER", rejected = "INTEGER",
        duplicates = "INTEGER", served_from_cache = "BOOLEAN"
      }
    }
  }
  wh_dims = {
    dim_channel     = { channel_id = "STRING", name = "STRING", kind = "STRING", country = "STRING" }
    dim_programme   = { programme_id = "INTEGER", name = "STRING", genres = "STRING", language = "STRING", status = "STRING" }
    dim_platform    = { platform_id = "STRING", name = "STRING", country = "STRING" }
    dim_region      = { region_id = "STRING", name = "STRING", ons_code = "STRING" }
    dim_demographic = { demographic_id = "STRING", age_group = "STRING", description = "STRING" }
  }
}

resource "google_bigquery_table" "wh_fact" {
  for_each            = local.wh_tables
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = each.key
  deletion_protection = true
  clustering          = each.value.cluster
  schema              = jsonencode([for n, t in each.value.schema : { name = n, type = t, mode = "NULLABLE" }])
  time_partitioning {
    type  = "DAY"
    field = each.value.partition
  }
}

resource "google_bigquery_table" "wh_dim" {
  for_each            = local.wh_dims
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = each.key
  deletion_protection = true
  schema              = jsonencode([for n, t in each.value : { name = n, type = t, mode = "NULLABLE" }])
}

# dim_date is generated, never loaded: one row per day with ISO week (Monday start), month, quarter, year.
resource "google_bigquery_table" "dim_date" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "dim_date"
  deletion_protection = false
  view {
    use_legacy_sql = false
    query          = <<-SQL
      SELECT d AS date_key, FORMAT_DATE('%A', d) AS weekday, EXTRACT(ISOWEEK FROM d) AS iso_week,
             DATE_TRUNC(d, WEEK(MONDAY)) AS week_start, EXTRACT(MONTH FROM d) AS month, EXTRACT(QUARTER FROM d) AS quarter,
             EXTRACT(YEAR FROM d) AS year
      FROM UNNEST(GENERATE_DATE_ARRAY('2015-01-01', '2035-12-31')) AS d
    SQL
  }
}

# Exact de-duplication of append-only loads.
resource "google_bigquery_table" "fact_tv_schedule_latest" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "fact_tv_schedule_latest"
  deletion_protection = false
  view {
    use_legacy_sql = false
    query          = "SELECT * FROM `${var.project_id}.${google_bigquery_dataset.tv.dataset_id}.fact_tv_schedule` QUALIFY ROW_NUMBER() OVER (PARTITION BY episode_id ORDER BY ingested_at DESC) = 1"
  }
  depends_on = [google_bigquery_table.wh_fact]
}

# Safe aggregation view: additive measures only. Reach / unique viewers are deliberately excluded.
resource "google_bigquery_table" "audience_daily_additive" {
  dataset_id          = google_bigquery_dataset.tv.dataset_id
  table_id            = "audience_daily_additive"
  deletion_protection = false
  view {
    use_legacy_sql = false
    query          = <<-SQL
      SELECT obs_date, channel_id, classification, source, SUM(value) AS viewing_hours
      FROM `${var.project_id}.${google_bigquery_dataset.tv.dataset_id}.fact_audience_viewing`
      WHERE measure = 'viewing_hours' AND period_type = 'day'
      GROUP BY 1, 2, 3, 4
    SQL
  }
  depends_on = [google_bigquery_table.wh_fact]
}
