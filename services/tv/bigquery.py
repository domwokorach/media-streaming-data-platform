"""Optional BigQuery sink, enabled only when BIGQUERY_TV_DATASET is set (project.dataset)."""
from .config import Settings

# Column contracts for the warehouse tables (must match infrastructure/warehouse.tf). Rows are validated against
# these before loading so a schema drift fails loudly instead of corrupting the warehouse.
WAREHOUSE_SCHEMAS = {
    "fact_tv_schedule": {"episode_id", "programme_id", "channel_id", "platform_id", "schedule_kind", "broadcast_date",
                         "broadcast_utc", "broadcast_time_london", "runtime_minutes", "ingested_at"},
    "fact_audience_viewing": {"obs_date", "period_type", "channel_id", "programme_id", "region_id", "demographic_id",
                              "measure", "value", "unit", "source", "measurement_type", "classification", "imported_at"},
    "fact_population": {"reference_date", "region_id", "demographic_id", "population", "source", "dataset", "edition",
                        "fetched_at"},
    "fact_streaming_rankings": {"week", "country", "category", "rank", "title", "season_title", "weeks_in_top10",
                                "source", "ingested_at"},
    "fact_api_ingestion": {"run_id", "run_date", "started_at", "finished_at", "trigger", "mode", "status", "programmes",
                           "episodes", "rejected", "duplicates", "served_from_cache"},
    "dim_channel": {"channel_id", "name", "kind", "country"},
    "dim_programme": {"programme_id", "name", "genres", "language", "status"},
}


def validate_rows(table: str, rows: list[dict]) -> None:
    allowed = WAREHOUSE_SCHEMAS[table]
    for r in rows:
        extra = set(r) - allowed
        if extra:
            raise ValueError(f"{table}: unexpected columns {sorted(extra)}")


def to_fact_schedule(episodes: list[dict]) -> list[dict]:
    from .store_ext import slug
    return [{"episode_id": e["episode_id"], "programme_id": e["programme_id"],
             "channel_id": slug(e["network"]) if e.get("network") else None,
             "platform_id": slug(e["streaming_platform"]) if e.get("streaming_platform") else None,
             "schedule_kind": e["schedule_kind"], "broadcast_date": e["broadcast_date"], "broadcast_utc": e["airstamp"],
             "broadcast_time_london": e["broadcast_time"], "runtime_minutes": e["runtime"], "ingested_at": e["ingested_at"]}
            for e in episodes if e.get("broadcast_date")]


def to_dim_channel(episodes: list[dict]) -> list[dict]:
    from .store_ext import slug
    seen = {}
    for e in episodes:
        name = e.get("network") or e.get("streaming_platform")
        if name:
            seen[slug(name)] = {"channel_id": slug(name), "name": name, "kind": "tv" if e.get("network") else "streaming",
                                "country": e.get("country")}
    return list(seen.values())


class BigQuerySink:
    def __init__(self, dataset: str, client=None):
        self.dataset = dataset
        if client is None:
            from google.cloud import bigquery  # optional dependency: pip install '.[cloud]'
            client = bigquery.Client()
        self.client = client

    def load(self, table: str, rows: list[dict], id_key: str | None = None) -> int:
        """Validated, idempotent-by-row-id append into a warehouse table."""
        if not rows:
            return 0
        validate_rows(table, rows)
        ids = [f"{r[id_key]}:{r.get('ingested_at') or r.get('imported_at') or ''}" for r in rows] if id_key else None
        errors = self.client.insert_rows_json(f"{self.dataset}.{table}", rows, row_ids=ids)
        if errors:
            raise RuntimeError(f"BigQuery insert errors for {table}: {len(errors)}")
        return len(rows)

    def write(self, programmes: list[dict], episodes: list[dict]) -> None:
        self.load("fact_tv_schedule", to_fact_schedule(episodes), "episode_id")
        self.load("dim_channel", to_dim_channel(episodes))
        for table, rows, key in (("tv_programmes", programmes, "programme_id"),
                                 ("tv_episodes", episodes, "episode_id")):
            if not rows:
                continue
            # row_ids give best-effort insert de-duplication; the *_latest views de-duplicate exactly.
            ids = [f"{r[key]}:{r['ingested_at']}" for r in rows]
            errors = self.client.insert_rows_json(f"{self.dataset}.{table}", rows, row_ids=ids)
            if errors:
                raise RuntimeError(f"BigQuery insert errors for {table}: {len(errors)}")


def build_sink(settings: Settings):
    if not settings.bigquery_dataset:
        return None
    try:
        return BigQuerySink(settings.bigquery_dataset)
    except Exception:  # missing library or credentials: run without the sink
        return None
