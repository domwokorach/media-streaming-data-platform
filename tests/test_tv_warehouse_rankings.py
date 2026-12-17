"""Netflix rankings in BigQuery: shared storage so every (serverless) instance serves the same data. No network, no GCP."""
import json
import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import service as service_mod
from services.tv.bigquery import BigQuerySink, build_sink, validate_rows
from services.tv.config import Settings
from tests.tv_support import make_service

WEEK = "2026-12-14"
ROWS = [
    {"week": WEEK, "country": "GB", "category": "TV", "rank": 1, "title": "Show A", "season_title": "Show A: Season 1",
     "weeks_in_top10": 3, "source": "Netflix Top 10", "ingested_at": "2026-12-17T10:00:00Z"},
    {"week": WEEK, "country": "GB", "category": "Films", "rank": 1, "title": "Film B", "season_title": None,
     "weeks_in_top10": 1, "source": "Netflix Top 10", "ingested_at": "2026-12-17T10:00:00Z"},
]


class FakeBQ:
    """Stands in for google.cloud.bigquery.Client: stores inserted rows and answers the ranking query."""

    def __init__(self, fail_read=False, fail_write=False):
        self.rows, self.queries, self.inserts = [], [], []
        self.fail_read, self.fail_write = fail_read, fail_write

    def insert_rows_json(self, table, rows, row_ids=None):          # streaming: must NOT be used for rankings
        self.streamed = getattr(self, "streamed", 0) + 1
        raise RuntimeError("403 Access Denied: BigQuery: Streaming insert is not allowed in the free tier")

    def load_table_from_json(self, rows, table, job_config=None):
        if self.fail_write:
            raise ConnectionError("load failed")
        self.inserts.append((table, len(rows), None))
        self.rows.extend(rows)
        return type("Job", (), {"result": lambda _s, timeout=None: None})()

    def query(self, sql, job_config=None):
        if self.fail_read:
            raise ConnectionError("secret-looking detail: https://bigquery.example/?key=SHOULD-NOT-LEAK")
        self.queries.append((sql, job_config))
        return type("Job", (), {"result": lambda _s, timeout=None: list(self.rows)})()


def sink(fake=None):
    s = BigQuerySink("proj.tv", client=fake or FakeBQ())
    s._job_config = lambda params: params          # no google library needed to unit-test the query path
    s._load_config = lambda: None
    return s


def build(tmp_path, fake=None, **kw):
    svc, _ = make_service(tmp_path, netflix_enabled=True, **kw)
    svc.pipeline.sink = sink(fake)
    return svc


def netflix(svc):
    return next(p for p in svc.provider_status()["providers"] if p["id"] == "netflix-top10")


def test_write_is_validated_idempotent_and_iso_formatted():
    fake = FakeBQ()
    s = sink(fake)
    assert s.write_rankings([{**r, "week": date(2026, 12, 14)} for r in ROWS]) == 2
    table, n, _ = fake.inserts[0]
    assert table == "proj.tv.fact_streaming_rankings" and n == 2 and not getattr(fake, "streamed", 0)   # batch load, never streaming
    assert fake.rows[0]["week"] == WEEK                       # date objects are serialised, never passed raw
    assert s.write_rankings([]) == 0
    with pytest.raises(ValueError):                           # schema drift fails loudly
        validate_rows("fact_streaming_rankings", [{**ROWS[0], "viewers": 123}])
    with pytest.raises(ConnectionError):
        sink(FakeBQ(fail_write=True)).write_rankings(ROWS)


def test_read_query_is_parameterised_deduplicated_and_never_interpolates_input():
    fake = FakeBQ()
    fake.rows = list(ROWS)
    out = sink(fake).read_rankings("Netflix Top 10", weeks=1)
    sql, params = fake.queries[0]
    assert "QUALIFY ROW_NUMBER()" in sql and "@source" in sql and "@weeks" in sql and "Netflix" not in sql
    assert params == {"source": "Netflix Top 10", "weeks": 1} and [r["rank"] for r in out] == [1, 1]
    with pytest.raises(ValueError):
        BigQuerySink("proj.tv`; DROP TABLE x; --", client=FakeBQ())


def test_refresh_writes_to_the_warehouse_and_a_warehouse_failure_does_not_fail_the_refresh(tmp_path, monkeypatch):
    monkeypatch.setattr(service_mod.sources, "fetch_netflix_uk", lambda *a, **k: ROWS)
    fake = FakeBQ()
    svc = build(tmp_path, fake)
    res = service_mod.refresh_rankings(svc)
    assert res["status"] == "success" and res["warehouse"] == {"status": "success", "rows": 2} and len(fake.rows) == 2
    bad = build(tmp_path, FakeBQ(fail_write=True))
    res = service_mod.refresh_rankings(bad)
    assert res["status"] == "success" and res["warehouse"]["status"] == "failed" and bad.ext.rankings("Netflix Top 10")
    plain, _ = make_service(tmp_path, netflix_enabled=True)
    monkeypatch.setattr(service_mod.sources, "fetch_netflix_uk", lambda *a, **k: ROWS)
    assert service_mod.refresh_rankings(plain)["warehouse"] == {"status": "disabled"}


def test_a_new_empty_instance_loads_the_shared_rankings(tmp_path):
    fake = FakeBQ()
    fake.rows = list(ROWS)
    svc = build(tmp_path, fake)                      # a cold serverless instance: nothing stored locally
    assert not svc.ext.rankings("Netflix Top 10")
    p = netflix(svc)
    assert p["state"] == "connected" and WEEK in p["message"] and "BigQuery" in p["message"]
    assert p["details"]["latest_week"] == WEEK and "shared" in p["details"]["storage"]
    assert len(svc.ext.rankings("Netflix Top 10")) == 2


def test_empty_warehouse_says_an_operator_must_load_it_and_retries_every_minute(tmp_path, monkeypatch):
    fake = FakeBQ()
    svc = build(tmp_path, fake)
    clock = [1000.0]
    monkeypatch.setattr(service_mod.time, "monotonic", lambda: clock[0])
    p = netflix(svc)
    assert p["state"] == "connecting" and "operator" in p["message"] and "BigQuery" in p["message"]
    netflix(svc)
    assert len(fake.queries) == 1                    # not queried again inside the minute
    fake.rows = list(ROWS)
    clock[0] += 61
    assert netflix(svc)["state"] == "connected" and len(fake.queries) == 2


def test_unreachable_warehouse_is_reported_without_leaking_details_and_recovers(tmp_path, monkeypatch, caplog):
    fake = FakeBQ(fail_read=True)
    svc = build(tmp_path, fake)
    clock = [1000.0]
    monkeypatch.setattr(service_mod.time, "monotonic", lambda: clock[0])
    with caplog.at_level(logging.DEBUG):
        p = netflix(svc)
    assert p["state"] == "connection_failed" and "ConnectionError" in p["message"]
    assert "SHOULD-NOT-LEAK" not in json.dumps(p) and "SHOULD-NOT-LEAK" not in caplog.text
    fake.fail_read, fake.rows = False, list(ROWS)
    clock[0] += 61
    assert netflix(svc)["state"] == "connected" and svc.rankings_error is None


def test_last_good_copy_is_served_as_stale_while_the_warehouse_is_down(tmp_path, monkeypatch):
    fake = FakeBQ()
    fake.rows = list(ROWS)
    svc = build(tmp_path, fake)
    clock = [1000.0]
    monkeypatch.setattr(service_mod.time, "monotonic", lambda: clock[0])
    assert netflix(svc)["state"] == "connected"
    fake.fail_read = True
    clock[0] += 1801
    p = netflix(svc)
    assert p["state"] == "stale_data" and "could not be read" in p["message"] and svc.ext.rankings("Netflix Top 10")


def test_disabled_netflix_never_touches_the_warehouse(tmp_path):
    fake = FakeBQ()
    svc, _ = make_service(tmp_path, netflix_enabled=False)
    svc.pipeline.sink = sink(fake)
    svc.ensure_rankings()
    assert fake.queries == [] and netflix(svc)["state"] == "provider_disabled"


def test_streaming_endpoint_serves_rankings_from_the_warehouse_labelled_as_popularity(tmp_path):
    fake = FakeBQ()
    fake.rows = list(ROWS)
    svc = build(tmp_path, fake)
    body = TestClient(create_app(tv_service=svc)).get("/api/v1/analytics/streaming").json()["data"]
    r = body["rankings"]
    assert r["available"] and len(r["items"]) == 2 and "NOT audience viewer counts" in r["notice"]
    assert body["audience_available"] is False


def test_credentials_are_never_in_repr_and_bad_credentials_degrade_to_no_sink(caplog):
    fake_pem = "-----" + "BEGIN PRIVATE" + " KEY-----SECRETSECRET"      # assembled at runtime: no key-shaped text in the repo
    blob = json.dumps({"private_key": fake_pem, "project_id": "p"})
    s = Settings(db_path=":memory:", bigquery_dataset="p.tv", bigquery_credentials_json=blob)
    assert "SECRETSECRET" not in repr(s)
    pytest.importorskip("google.cloud.bigquery")
    with caplog.at_level(logging.DEBUG):
        assert build_sink(s) is None                  # invalid key: run without the sink, never crash
    assert "SECRETSECRET" not in caplog.text


def test_query_parameters_use_the_real_bigquery_types():
    bigquery = pytest.importorskip("google.cloud.bigquery")
    cfg = BigQuerySink("proj.tv", client=FakeBQ())._job_config({"source": "Netflix Top 10", "weeks": 1})
    assert isinstance(cfg, bigquery.QueryJobConfig)
    assert [(p.name, p.type_, p.value) for p in cfg.query_parameters] == [("source", "STRING", "Netflix Top 10"), ("weeks", "INT64", 1)]


def test_sandbox_project_rankings_still_load_and_schedule_streaming_backs_off_once(caplog):
    fake = FakeBQ()                                   # its streaming insert raises the sandbox / free-tier error
    s = sink(fake)
    assert s.write_rankings(ROWS) == 2 and len(fake.rows) == 2        # load jobs work without billing
    with caplog.at_level(logging.WARNING):
        s.load("dim_channel", [{"channel_id": "bbc", "name": "BBC", "kind": "tv", "country": "GB"}])
        s.load("dim_channel", [{"channel_id": "itv", "name": "ITV", "kind": "tv", "country": "GB"}])
    assert fake.streamed == 1 and s.streaming_ok is False             # tried once, then stopped for this process
    assert caplog.text.count("bigquery_streaming_unavailable") == 1


def test_concurrent_requests_on_a_cold_instance_all_get_the_rankings(tmp_path):
    import threading
    import time

    gate = threading.Event()

    class SlowBQ(FakeBQ):
        def query(self, sql, job_config=None):
            gate.wait(5)                                   # the first sync is still running while the others arrive
            return super().query(sql, job_config)

    fake = SlowBQ()
    fake.rows = list(ROWS)
    svc = build(tmp_path, fake)
    seen = []

    def visit():
        svc.ensure_rankings()
        seen.append(len(svc.ext.rankings("Netflix Top 10")))

    threads = [threading.Thread(target=visit) for _ in range(6)]
    threads[0].start()
    time.sleep(0.2)                                        # request 1 holds the sync
    for t in threads[1:]:
        t.start()
    time.sleep(0.2)
    gate.set()
    for t in threads:
        t.join(10)
    assert seen == [2] * 6 and len(fake.queries) == 1      # nobody saw an empty panel, and BigQuery was asked once
