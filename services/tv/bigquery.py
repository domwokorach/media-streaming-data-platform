"""Optional BigQuery sink, enabled only when BIGQUERY_TV_DATASET is set (project.dataset)."""
from .config import Settings


class BigQuerySink:
    def __init__(self, dataset: str, client=None):
        self.dataset = dataset
        if client is None:
            from google.cloud import bigquery  # optional dependency: pip install '.[cloud]'
            client = bigquery.Client()
        self.client = client

    def write(self, programmes: list[dict], episodes: list[dict]) -> None:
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
