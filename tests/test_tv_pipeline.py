import pytest

from services.tv.bigquery import BigQuerySink
from services.tv.pipeline import plain_text, transform
from services.tv.store import genres_list
from tests.tv_support import BAD_ITEMS, SHOW_BBC, TV_SCHEDULE, episode, make_service


def test_plain_text_strips_html_and_entities():
    assert plain_text("<p>A <b>x</b> &amp; y&nbsp;z</p>") == "A x & y z"
    assert plain_text(None) is None and plain_text("<p></p>") is None


def test_transform_validates_and_rejects_bad_items():
    out = transform(TV_SCHEDULE + BAD_ITEMS, "tv", "Europe/London", "2026-01-01T00:00:00Z", set())
    assert out["rejected"] == 3 and out["duplicates"] == 1
    assert sorted(out["episodes"]) == [10, 11] and list(out["programmes"]) == [1]


def test_transform_rejects_non_list_response():
    with pytest.raises(Exception):
        transform({"unexpected": 1}, "tv", "Europe/London", "t", set())


def test_times_stored_utc_and_displayed_in_london_bst():
    out = transform([episode(1, SHOW_BBC, "2026-07-01T19:00:00+00:00"),
                     episode(2, SHOW_BBC, "2026-01-15T19:00:00+00:00")], "tv", "Europe/London", "t", set())
    summer, winter = out["episodes"][1], out["episodes"][2]
    assert summer["airstamp"] == "2026-07-01T19:00:00Z" and summer["broadcast_time"] == "20:00"  # BST
    assert winter["broadcast_time"] == "19:00"  # GMT


def test_missing_data_is_not_fabricated():
    out = transform([episode(1, {"id": 5, "name": "Bare"}, None)], "tv", "Europe/London", "t", set())
    prog, ep = out["programmes"][5], out["episodes"][1]
    assert prog["rating"] is None and prog["image"] is None and prog["network"] is None
    assert prog["genres"] == "" and prog["description"] is None and ep["airstamp"] is None


def test_web_channel_is_streaming_platform_not_network():
    from tests.tv_support import SHOW_WEB
    out = transform([episode(3, SHOW_WEB)], "streaming", "Europe/London", "t", set())
    row = out["episodes"][3]
    assert row["streaming_platform"] == "Mock Player" and row["network"] is None


def test_ingest_stores_and_is_idempotent(tmp_path):
    svc, _ = make_service(tmp_path)
    first = svc.refresh("test", "incremental")
    assert first["status"] == "success" and first["rejected"] == 0
    counts = svc.store.counts()
    svc.refresh("test", "incremental")
    assert svc.store.counts() == counts  # no duplicate programmes or episodes
    assert counts["tv_programmes"] == 2 and counts["tv_episodes"] == 3


def test_episode_in_both_schedules_is_deduplicated_across_runs(tmp_path):
    routes = {"/schedule": [episode(10, SHOW_BBC)], "/schedule/web": [episode(10, SHOW_BBC)], "/updates/shows": {}}
    svc, _ = make_service(tmp_path, routes)
    svc.refresh()
    assert svc.store.counts()["tv_episodes"] == 1


def test_incremental_refreshes_updated_known_programmes(tmp_path):
    svc, transport = make_service(tmp_path)
    svc.refresh()
    newer = {**SHOW_BBC, "name": "Mock Drama Renamed", "updated": 1_800_000_000}
    transport.routes["/updates/shows"] = [(200, {"1": 1_800_000_000})]
    transport.routes["/shows/1"] = [(200, newer)]
    # make today's schedule not contain show 1 so the detail refresh path is exercised
    transport.routes["/schedule"] = [(200, [])]
    result = svc.refresh()
    assert result["refreshed_programmes"] == 1
    assert svc.store.programme(1)["name"] == "Mock Drama Renamed"


def test_upstream_failure_serves_cached_data_and_records_failed_run(tmp_path):
    svc, transport = make_service(tmp_path)
    svc.refresh()
    transport.routes["/schedule"] = [(503, {})]
    transport.routes["/schedule/web"] = [(503, {})]
    result = svc.refresh()
    assert result["status"] == "failed" and result["served_from_cache"] is True
    page = svc.schedule(kind="tv", limit=10, offset=0)
    assert page["total"] == 2 and page["synced"]["last_successful_sync"]
    assert svc.store.run_stats()["success_rate"] == 50.0


def test_partial_failure_still_stores_good_data(tmp_path):
    svc, transport = make_service(tmp_path)
    transport.routes["/schedule/web"] = [(500, {})]
    result = svc.refresh()
    assert result["status"] == "partial" and svc.store.counts()["tv_episodes"] == 2


def test_disabled_makes_no_requests(tmp_path):
    svc, transport = make_service(tmp_path, tvmaze_enabled=False)
    assert svc.refresh()["status"] == "disabled" and transport.calls == []


def test_concurrent_refresh_is_rejected(tmp_path):
    svc, _ = make_service(tmp_path)
    svc._lock.acquire()
    assert svc.refresh() == {"status": "already_running"}


def test_ingestion_timestamps_are_utc(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.refresh()
    row = svc.store.programme(1)
    assert row["ingested_at"].endswith("Z") and genres_list(row["genres"]) == ["Drama", "Crime"]


def test_bigquery_sink_called_and_failure_does_not_fail_ingestion(tmp_path):
    inserted = []

    class FakeBQ:
        def insert_rows_json(self, table, rows, row_ids=None):
            inserted.append((table, len(rows), len(row_ids or [])))
            return []
    svc, _ = make_service(tmp_path)
    svc.pipeline.sink = BigQuerySink("proj.tv", client=FakeBQ())
    assert svc.refresh()["status"] == "success"
    assert {t for t, *_ in inserted} == {"proj.tv.tv_programmes", "proj.tv.tv_episodes", "proj.tv.fact_tv_schedule",
                                         "proj.tv.dim_channel"}

    class BrokenBQ:
        def insert_rows_json(self, *a, **k):
            return [{"errors": "x"}]
    svc.pipeline.sink = BigQuerySink("proj.tv", client=BrokenBQ())
    assert svc.refresh()["status"] == "success"
    assert any("bigquery" in (r["error"] or "") for r in svc.store.runs(1))


def test_warehouse_rows_are_schema_validated_and_shaped_for_facts():
    from services.tv.bigquery import to_dim_channel, to_fact_schedule, validate_rows
    ep = {"episode_id": 1, "programme_id": 2, "network": "BBC One", "streaming_platform": None, "schedule_kind": "tv",
          "broadcast_date": "2026-07-01", "airstamp": "2026-07-01T19:00:00Z", "broadcast_time": "20:00", "runtime": 30,
          "ingested_at": "t", "country": "GB"}
    facts = to_fact_schedule([ep, {**ep, "episode_id": 2, "broadcast_date": None}])
    assert len(facts) == 1 and facts[0]["channel_id"] == "bbc-one" and facts[0]["platform_id"] is None
    assert to_dim_channel([ep, ep]) == [{"channel_id": "bbc-one", "name": "BBC One", "kind": "tv", "country": "GB"}]
    validate_rows("fact_tv_schedule", facts)
    with pytest.raises(ValueError):
        validate_rows("fact_tv_schedule", [{**facts[0], "surprise": 1}])
