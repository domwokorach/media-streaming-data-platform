import json

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import service as service_mod
from services.tv import sources
from services.tv.client import TVmazeClient, UpstreamError
from tests.test_tv_analytics import CSV, ons_transport
from tests.tv_support import Transport, make_service, settings

ADMIN, OP = {"X-API-Key": "admin-key"}, {"X-API-Key": "op-key"}
HEADER = "country_name\tcountry_iso2\tweek\tcategory\tweekly_rank\tshow_title\tseason_title\tcumulative_weeks_in_top_10\n"


def tsv(*rows):
    return [HEADER] + [r + "\n" for r in rows]


def test_netflix_keeps_uk_only_latest_weeks_and_never_counts_viewers():
    lines = tsv("Argentina\tAR\t2026-12-13\tFilms\t1\tNope\tN/A\t1",
                "United Kingdom\tGB\t2026-12-13\tTV\t1\tShow A\tShow A: Season 1\t3",
                "United Kingdom\tGB\t2026-12-06\tTV\t1\tShow B\tN/A\t1",
                "United Kingdom\tGB\t2026-11-01\tTV\t1\tOld\tN/A\t1")
    rows = sources.fetch_netflix_uk(lambda url: lines, weeks=2)
    assert {r["week"] for r in rows} == {"2026-12-13", "2026-12-06"} and all(r["country"] == "GB" for r in rows)
    assert rows[0]["season_title"] == "Show A: Season 1" and rows[1]["season_title"] is None
    assert all("viewers" not in r and r["source"] == "Netflix Top 10" for r in rows)


def test_netflix_format_change_is_an_error_not_silent_garbage():
    with pytest.raises(UpstreamError):
        sources.fetch_netflix_uk(lambda url: ["a\tb\n", "1\t2\n"])


def test_youtube_adapter_uses_platform_labels_and_skips_missing(tmp_path):
    payload = {"items": [{"snippet": {"channelTitle": "BBC", "title": "Live"}, "statistics": {"viewCount": "1234"},
                          "liveStreamingDetails": {"concurrentViewers": "99"}},
                         {"snippet": {"title": "Hidden"}, "statistics": {}}]}
    c = sources.other_client(settings(), sources.YOUTUBE_API, transport=Transport({"/youtube/v3/videos": payload}), sleep=lambda s: None)
    rows = sources.fetch_youtube(c, "KEY", ["a", "b"])
    assert {(r["measure"], r["value"]) for r in rows} == {("video_views", 1234.0), ("concurrent_viewers", 99.0)}
    assert all(r["classification"] == "Streaming popularity rankings" for r in rows)
    assert sources.fetch_youtube(c, "", ["a"]) == [] and sources.fetch_youtube(c, "KEY", []) == []


def test_youtube_key_never_reaches_logs_or_request_records(tmp_path):
    from services.tv.logging_setup import RING, configure
    configure()
    seen = []
    t = Transport({"/youtube/v3/videos": [(503, {}), (200, {"items": []})]})
    c = TVmazeClient(settings(base=None) if False else settings(), transport=t, sleep=lambda s: None, on_request=seen.append)
    c.settings = settings(tvmaze_url=sources.YOUTUBE_API)
    c.get("/youtube/v3/videos", id="x", key="SECRET-KEY-123")
    assert "SECRET-KEY-123" not in json.dumps(seen) and "SECRET-KEY-123" not in json.dumps(list(RING))


def test_csv_rows_validated_individually():
    rows, rejected = sources.parse_audience_csv(CSV, "BARB", "Official audience measurement", "Panel")
    assert len(rows) == 7 and rejected == 1
    for bad in ["date,measure,value\n2026-13-45,average_audience,1\n", "date,measure,value\n2026-01-01,mystery,1\n",
                "date,measure,value\n2026-01-01,average_audience,-5\n", "date,measure,value,age_group\n2026-01-01,reach,5,0-3\n"]:
        r, rej = sources.parse_audience_csv(bad, "BARB", "Historical viewing data", "Panel")
        assert r == [] and rej == 1
    with pytest.raises(ValueError):
        sources.parse_audience_csv(CSV, "BARB", "Live API metadata", "x")  # only measured classes may be imported
    with pytest.raises(ValueError):
        sources.parse_audience_csv(CSV, "  ", "Historical viewing data", "x")


def test_duplicate_import_is_idempotent(tmp_path):
    svc, _ = make_service(tmp_path)
    service_mod.import_audience(svc, CSV, "BARB", "Official audience measurement", "Panel")
    service_mod.import_audience(svc, CSV, "BARB", "Official audience measurement", "Panel")
    n = svc.ext._run("SELECT COUNT(*) AS n FROM audience_observations")[0]["n"]
    assert n == 7


def test_source_refresh_endpoints_are_protected_and_report_failures_safely(tmp_path):
    svc, _ = make_service(tmp_path)
    c = TestClient(create_app(object(), svc))
    for path in ["/api/v1/ingestion/population/refresh", "/api/v1/ingestion/rankings/refresh", "/api/v1/ingestion/youtube/refresh",
                 "/api/v1/ingestion/backfill?start_date=2026-07-01&end_date=2026-07-02"]:
        assert c.post(path).status_code == 401, path
    svc.source_clients["ons"] = sources.other_client(svc.settings, sources.ONS_API, transport=lambda u, t: (503, {}, b""), sleep=lambda s: None)
    r = c.post("/api/v1/ingestion/population/refresh", headers=OP)
    assert r.status_code == 502 and "UpstreamError" in r.json()["detail"] and "api.beta.ons" not in r.text
    svc.source_clients["ons"] = sources.other_client(svc.settings, sources.ONS_API, transport=ons_transport(), sleep=lambda s: None)
    assert c.post("/api/v1/ingestion/population/refresh", headers=OP).json()["status"] == "success"
    assert c.get("/api/v1/analytics/population").json()["data"]["available"] is True
    assert c.post("/api/v1/ingestion/youtube/refresh", headers=OP).json()["status"] == "disabled"


def test_backfill_loads_history_and_is_bounded(tmp_path):
    svc, transport = make_service(tmp_path)
    c = TestClient(create_app(object(), svc))
    r = c.post("/api/v1/ingestion/backfill?start_date=2026-06-30&end_date=2026-07-02", headers=OP).json()
    assert r["status"] == "success" and r["mode"] == "backfill" and svc.store.counts()["tv_episodes"] == 3
    assert sum("/schedule?" in u and "date=2026-0" in u for u in transport.calls) >= 3
    assert c.post("/api/v1/ingestion/backfill?start_date=2026-01-01&end_date=2026-06-01", headers=OP).status_code == 422
    assert c.post("/api/v1/ingestion/backfill?start_date=2026-07-02&end_date=2026-07-01", headers=OP).status_code == 422


# ---- API validation, export safety, security of analytics ------------------------------------------------
@pytest.fixture
def api(tmp_path):
    svc, _ = make_service(tmp_path, demo_mode_enabled=True)
    svc.refresh()
    return TestClient(create_app(object(), svc)), svc


@pytest.mark.parametrize("qs", ["granularity=hour", "preset=forever", "age_group=0-3", "region=mars", "limit=0", "limit=9999",
                                "offset=-1", "start_date=2026-1-1&end_date=2026-01-02", "start_date=2026-02-01&end_date=2026-01-01",
                                "metric=revenue", "channel_id=BAD%20ID", "start_date=2026-01-01", "start_date=1900-01-01&end_date=2026-01-01"])
def test_analytics_rejects_invalid_parameters(api, qs):
    assert api[0].get(f"/api/v1/analytics/overview?{qs}").status_code == 422


def test_all_analytics_endpoints_respond(api):
    c, _ = api
    for ep in ["overview", "daily", "weekly", "monthly", "yearly", "audience", "population", "demographics", "regions",
               "channels", "streaming", "market-share", "trends", "range"]:
        r = c.get(f"/api/v1/analytics/{ep}?preset=this_month")
        assert r.status_code == 200, (ep, r.text[:200])
        if ep != "range":
            assert "provenance" in r.json() and r.json()["timezone"] == "Europe/London"


def test_private_dashboard_protects_analytics(tmp_path):
    svc, _ = make_service(tmp_path, dashboard_public=False)
    c = TestClient(create_app(object(), svc))
    assert c.get("/api/v1/analytics/overview").status_code == 401
    assert c.get("/api/v1/analytics/overview", headers=OP).status_code == 200


def test_export_csv_neutralises_formula_injection(api):
    c, svc = api
    svc.store.upsert_programmes([{"programme_id": 9, "name": "=HYPERLINK(\"http://evil\")", "ingested_at": "t", "genres": ""}])
    svc.store.upsert_episodes([{"episode_id": 90, "programme_id": 9, "network": "=cmd|' /C calc'!A0", "schedule_kind": "tv",
                                "airstamp": "2026-07-01T10:00:00Z", "broadcast_date": "2026-07-01", "broadcast_time": "11:00",
                                "ingested_at": "t"}])
    r = c.get("/api/v1/analytics/export?dataset=channels&start_date=2026-07-01&end_date=2026-07-01&format=csv")
    assert "attachment" in r.headers["content-disposition"] and "'=cmd" in r.text and ",=cmd" not in r.text
    j = c.get("/api/v1/analytics/export?dataset=trends&start_date=2026-07-01&end_date=2026-07-02&format=json").json()
    assert j["provenance"] and j["rows"] and c.get("/api/v1/analytics/export?dataset=users").status_code == 422


def test_audience_endpoint_documents_non_additivity(api):
    d = api[0].get("/api/v1/analytics/audience?preset=this_month").json()["data"]
    assert "non-additive" in d["reach_note"] and {x["id"] for x in d["datasets"]} >= {"tvmaze-rating", "ons-population", "barb-licensed-api"}
    assert d["audience_available"] is False
