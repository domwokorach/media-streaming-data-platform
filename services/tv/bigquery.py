"""Optional BigQuery sink, enabled only when BIGQUERY_TV_DATASET is set (project.dataset)."""
import json
import logging
import re
from datetime import date, datetime

from .config import Settings
from .logging_setup import log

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


RANKING_COLUMNS = ("week", "country", "category", "rank", "title", "season_title", "weeks_in_top10", "source", "ingested_at")
_DATASET_RE = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)?$")   # project.dataset or dataset: never interpolate anything else


def make_client(credentials_json: str = ""):
    """BigQuery client from Application Default Credentials, or from an explicit service-account key (Vercel)."""
    from google.cloud import bigquery
    if credentials_json:
        from google.oauth2 import service_account
        try:
            info = json.loads(credentials_json)
            creds = service_account.Credentials.from_service_account_info(
                info, scopes=["https://www.googleapis.com/auth/bigquery"])
        except Exception as exc:       # never echo the key material
            raise ValueError("BIGQUERY_CREDENTIALS_JSON is not a valid service-account key") from exc
        return bigquery.Client(project=info.get("project_id"), credentials=creds)
    return bigquery.Client()


class BigQuerySink:
    def __init__(self, dataset: str, client=None, credentials_json: str = ""):
        if not _DATASET_RE.match(dataset):
            raise ValueError("BIGQUERY_TV_DATASET must look like project.dataset")
        self.dataset = dataset
        self.client = client if client is not None else make_client(credentials_json)
        self.streaming_ok = True        # cleared once BigQuery reports streaming is unavailable (sandbox / free tier)

    @staticmethod
    def _streaming_unavailable(exc: Exception) -> bool:
        text = str(exc).lower()
        return "streaming" in text and ("free tier" in text or "sandbox" in text or "not allowed" in text)

    def _stream(self, table: str, rows: list[dict], ids: list[str] | None) -> None:
        """Streaming insert, used for the high-frequency schedule data. Backs off for good if the project cannot stream."""
        if not self.streaming_ok:
            return
        try:
            errors = self.client.insert_rows_json(f"{self.dataset}.{table}", rows, row_ids=ids)
        except Exception as exc:
            if self._streaming_unavailable(exc):
                self.streaming_ok = False
                log(logging.getLogger("tv.bigquery"), logging.WARNING, "bigquery_streaming_unavailable", table=table,
                    hint="enable billing on the project to stream; rankings use load jobs and are unaffected")
                return
            raise
        if errors:
            raise RuntimeError(f"BigQuery insert errors for {table}: {len(errors)}")

    def _load_config(self):
        from google.cloud import bigquery
        return bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
                                      write_disposition=bigquery.WriteDisposition.WRITE_APPEND)

    def _append_batch(self, table: str, rows: list[dict], timeout: float = 90) -> None:
        """Batch load job: free, works in the BigQuery sandbox (no billing), and is atomic (all rows or none)."""
        job = self.client.load_table_from_json(rows, f"{self.dataset}.{table}", job_config=self._load_config())
        job.result(timeout=timeout)

    # -- Netflix rankings: shared storage so every serverless instance serves the same data ----------
    @staticmethod
    def _iso(v):
        return v.isoformat() if isinstance(v, (date, datetime)) else v

    def write_rankings(self, rows: list[dict]) -> int:
        """Append the weekly rankings with a batch load job. A repeated load adds duplicate rows, which the read query removes
        exactly (latest ingestion wins), so retries are harmless."""
        if not rows:
            return 0
        out = [{c: self._iso(r[c]) for c in RANKING_COLUMNS} for r in rows]
        validate_rows("fact_streaming_rankings", out)
        self._append_batch("fact_streaming_rankings", out)
        return len(out)

    def _job_config(self, params: dict):
        from google.cloud import bigquery
        kinds = {int: "INT64", str: "STRING"}
        return bigquery.QueryJobConfig(query_parameters=[
            bigquery.ScalarQueryParameter(k, kinds[type(v)], v) for k, v in params.items()])

    def read_rankings(self, source: str, weeks: int = 1, timeout: float = 15) -> list[dict]:
        """Newest `weeks` distinct weeks for one source, exactly de-duplicated (latest ingestion wins)."""
        table = f"`{self.dataset}.fact_streaming_rankings`"
        sql = (f"SELECT week, country, category, rank, title, season_title, weeks_in_top10, source, ingested_at FROM {table} "  # nosec B608
               f"WHERE source = @source AND week IN (SELECT week FROM {table} WHERE source = @source "
               "AND week >= DATE_SUB(CURRENT_DATE(), INTERVAL 400 DAY) GROUP BY week ORDER BY week DESC LIMIT @weeks) "
               "QUALIFY ROW_NUMBER() OVER (PARTITION BY week, country, category, rank, source ORDER BY ingested_at DESC) = 1 "
               "ORDER BY week DESC, category, rank")
        job = self.client.query(sql, job_config=self._job_config({"source": source, "weeks": int(weeks)}))
        return [{c: self._iso(row[c]) for c in RANKING_COLUMNS} for row in job.result(timeout=timeout)]

    def load(self, table: str, rows: list[dict], id_key: str | None = None) -> int:
        """Validated, idempotent-by-row-id append into a warehouse table."""
        if not rows:
            return 0
        validate_rows(table, rows)
        ids = [f"{r[id_key]}:{r.get('ingested_at') or r.get('imported_at') or ''}" for r in rows] if id_key else None
        self._stream(table, rows, ids)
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
            self._stream(table, rows, ids)


    # -- schedule archive: one row per fetched (kind, country, date) slice, so a cold serverless instance can rebuild its store ------
    ARCHIVE_TABLE = "tv_schedule_archive"
    ARCHIVE_COLUMNS = ("kind", "country", "schedule_date", "items", "fetched_at", "payload")

    def _ensure_archive_table(self) -> None:
        from google.cloud import bigquery
        ref = f"{self.dataset}.{self.ARCHIVE_TABLE}"
        schema = [bigquery.SchemaField("kind", "STRING", mode="REQUIRED"), bigquery.SchemaField("country", "STRING", mode="REQUIRED"),
                  bigquery.SchemaField("schedule_date", "DATE", mode="REQUIRED"), bigquery.SchemaField("items", "INTEGER"),
                  bigquery.SchemaField("fetched_at", "TIMESTAMP", mode="REQUIRED"), bigquery.SchemaField("payload", "STRING")]
        table = bigquery.Table(ref, schema=schema)
        table.time_partitioning = bigquery.TimePartitioning(field="schedule_date")
        self.client.create_table(table, exists_ok=True)

    def write_schedule_slices(self, slices: list[dict]) -> int:
        """Append fetched schedule slices with a batch load job (free, atomic, works in the sandbox). Latest fetch wins on read."""
        if not slices:
            return 0
        self._ensure_archive_table()
        rows = [{c: sl[c] for c in self.ARCHIVE_COLUMNS} for sl in slices]
        job = self.client.load_table_from_json(rows, f"{self.dataset}.{self.ARCHIVE_TABLE}", job_config=self._load_config())
        job.result(timeout=90)
        return len(rows)

    def read_schedule_slices(self, date_from: str, date_to: str, timeout: float = 25) -> list[dict]:
        """Newest fetch of every slice in the inclusive range. Read-only."""
        from google.cloud import bigquery
        sql = (f"SELECT kind, country, CAST(schedule_date AS STRING) AS schedule_date, items, "  # nosec B608 - dataset validated at construction
               f"FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', fetched_at) AS fetched_at, payload FROM `{self.dataset}.{self.ARCHIVE_TABLE}` "
               "WHERE schedule_date BETWEEN @date_from AND @date_to "
               "QUALIFY ROW_NUMBER() OVER (PARTITION BY kind, country, schedule_date ORDER BY fetched_at DESC) = 1")
        cfg = bigquery.QueryJobConfig(query_parameters=[
            bigquery.ScalarQueryParameter("date_from", "DATE", date_from), bigquery.ScalarQueryParameter("date_to", "DATE", date_to)])
        return [dict(row) for row in self.client.query(sql, job_config=cfg).result(timeout=timeout)]


def build_sink(settings: Settings):
    if not settings.bigquery_dataset:
        return None
    try:
        return BigQuerySink(settings.bigquery_dataset, credentials_json=settings.bigquery_credentials_json)
    except Exception as exc:  # missing library or credentials: run without the sink (log the type only, never the message)
        log(logging.getLogger("tv.bigquery"), logging.WARNING, "bigquery_sink_unavailable", error=type(exc).__name__)
        return None
