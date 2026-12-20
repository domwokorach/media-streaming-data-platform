"""Ofcom endpoints: envelope (attribution, period, freshness), filters, errors, access control and regression of existing integrations."""
import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from tests.ofcom_support import ClientError, make_ofcom
from tests.tv_support import make_service

OP = {"X-API-Key": "op-key"}
BASE = "/api/v1/ofcom"
# Paths that existed before the Ofcom work, one or more per integration. None may disappear.
EXISTING = {
    "TVmaze": ["/api/v1/tv/schedule", "/api/v1/tvmaze/shows", "/api/v1/tvmaze/shows/{show_id}/cast", "/api/v1/tvmaze/search",
               "/api/v1/tvmaze/sync/status", "/api/v1/tvmaze/schedule/full", "/api/v1/tvmaze/people/{person_id}"],
    "Barb": ["/api/audience", "/api/audience/import", "/api/v1/analytics/audience", "/api/v1/ingestion/audience/import",
             "/api/v1/audience/reported"],
    "ONS": ["/api/population", "/api/v1/analytics/population", "/api/v1/ingestion/population/refresh"],
    "YouTube": ["/api/youtube/live", "/api/v1/analytics/youtube/live", "/api/v1/analytics/youtube/history",
                "/api/v1/ingestion/youtube/poll", "/api/v1/ingestion/youtube/refresh"],
    "platform": ["/api/v1/health", "/api/v1/ready", "/healthz", "/api/v1/ingestion/refresh", "/api/v1/ingestion/rankings/refresh"],
}


@pytest.fixture
def ctx(tmp_path):
    tv, _ = make_service(tmp_path)
    ofcom, fake = make_ofcom(tmp_path)
    app = create_app(object(), tv)
    app.state.ofcom = ofcom
    return TestClient(app), ofcom, fake


def test_existing_integrations_are_all_still_mounted(ctx):
    c, *_ = ctx
    paths = set(c.app.openapi()["paths"])
    missing = {name: [p for p in ps if p not in paths] for name, ps in EXISTING.items()}
    assert not any(missing.values()), missing
    assert c.get("/api/v1/health").json() == {"status": "ok"} and c.get("/api/v1/tv/schedule").status_code == 200


def test_datasets_list_never_downloads_anything_and_reports_not_ingested(ctx):
    c, _, fake = ctx
    items = c.get(f"{BASE}/datasets").json()["items"]
    assert len(items) == 5 and {i["status"] for i in items} == {"not_ingested"} and fake.calls == []
    assert {i["key"] for i in items} == {"tv-industry-revenue-output-spend.csv", "commercial-radio-revenue-spend-stats-calendar.csv",
                                         "psb-hours-spend-for-website.csv", "psb-spend-by-source.xlsx", "telecoms-data.xlsx"}


@pytest.mark.parametrize("path", ["analytics/tv", "analytics/radio", "analytics/psb", "analytics/telecoms", "analytics/overview"])
def test_every_analytics_envelope_carries_attribution_period_freshness_and_the_audience_disclaimer(ctx, path):
    c, *_ = ctx
    r = c.get(f"{BASE}/{path}")
    body = r.json()
    assert r.status_code == 200 and "max-age" in r.headers["cache-control"]
    assert body["is_audience_measurement"] is False and "not audience viewing figures" in body["notice"]
    for d in body["datasets"]:
        assert d["attribution"]["publisher"] == "Ofcom" and d["attribution"]["text"].startswith("Source: Ofcom")
        assert d["reporting_period"]["label"] and d["freshness"]["state"] == "current" and d["freshness"]["ingested_at"]
        assert d["freshness"]["source_last_modified"] and d["freshness"]["latest_year"] == d["reporting_period"]["last"]


def test_overview_kpis_are_published_rows_with_year_unit_and_change(ctx):
    c, *_ = ctx
    kpis = {k["id"]: k for k in c.get(f"{BASE}/analytics/overview").json()["data"]["kpis"]}
    assert kpis["commercial-radio-total"]["value"] == 620 and kpis["commercial-radio-total"]["change_pct"] == 5.1
    assert kpis["pay-tv-revenue"]["year"] == 2025 and kpis["pay-tv-revenue"]["units"] == "£"
    assert {"retail-mobile-revenue", "psb-total-spend"} <= set(kpis)


def test_year_filters_and_selection(ctx):
    c, *_ = ctx
    radio = c.get(f"{BASE}/analytics/radio?year_from=2024&segment=Total commercial").json()["data"]
    assert [p["year"] for s in radio["series"] for p in s["points"]] == [2024] and [s["segment"] for s in radio["series"]] == ["Total commercial"]
    tv = c.get(f"{BASE}/analytics/tv?chart=Linear vs online (£)&year_to=2024").json()["data"]
    assert tv["selected"]["chart"] == "Linear vs online (£)" and [p["year"] for p in tv["series"][0]["points"]] == [2024]
    psb = c.get(f"{BASE}/analytics/psb?scope=First-run UK originations&year_from=2024").json()["data"]
    assert {p["year"] for s in psb["hours_by_channel"] for p in s["points"]} == {2024}
    t = c.get(f"{BASE}/analytics/telecoms?title=Summary of UK telecoms revenues: Retail mobile").json()["data"]
    assert [(p["year"], p["value"]) for p in t["points"]] == [(2024, 14.0), (2025, 14.5)] and t["selected"]["unit"] == "£bn"


@pytest.mark.parametrize("url", ["analytics/radio?segment=Nope", "analytics/tv?metric=Nope", "analytics/tv?chart=Nope",
                                 "analytics/psb?scope=Nope", "analytics/psb?time_of_day=Night", "analytics/telecoms?title=Nope",
                                 "analytics/tv?year_from=1800", "analytics/tv?year_from=abc"])
def test_unknown_filters_are_422_not_silent_empty_results(ctx, url):
    c, *_ = ctx
    r = c.get(f"{BASE}/{url}")
    assert r.status_code == 422 and (r.json()["detail"] if isinstance(r.json()["detail"], str) else r.json()["detail"][0]["msg"])


def test_unknown_dataset_is_404_and_known_dataset_exposes_schema_and_sample(ctx):
    c, *_ = ctx
    assert c.get(f"{BASE}/datasets/nope").status_code == 404 and c.get(f"{BASE}/datasets/nope/schema").status_code == 404
    body = c.get(f"{BASE}/datasets/telecoms").json()
    assert body["schema"]["issues"] and body["schema"]["columns"] and body["sample"] and body["dataset"]["status"] != "invalid"
    schema = c.get(f"{BASE}/datasets/commercial-radio/schema").json()
    assert [e["name"] for e in schema["expected"]] == ["Year", "Segment", "Nominal"]


def test_outage_with_cached_data_is_served_flagged_stale(ctx):
    c, svc, fake = ctx
    c.get(f"{BASE}/analytics/radio")
    fake.fail = ClientError("AccessDenied")
    svc.clock = lambda: 4_000_000_000
    r = c.get(f"{BASE}/analytics/radio")
    assert r.status_code == 200 and r.json()["datasets"][0]["freshness"]["state"] == "stale"
    assert r.json()["datasets"][0]["freshness"]["error"] == "access_denied"


def test_outage_without_cache_is_503_with_retry_after_and_no_internals(ctx):
    c, _, fake = ctx
    fake.fail = ClientError("AccessDenied")
    r = c.get(f"{BASE}/analytics/radio")
    assert r.status_code == 503 and r.headers["retry-after"] == "60" and r.json()["detail"] == "Ofcom data unavailable (access_denied)"


def test_invalid_source_file_is_502_and_other_datasets_still_work(ctx):
    c, _, fake = ctx
    fake.set("commercial-radio-revenue-spend-stats-calendar.csv", b"Year\n2024\n")
    r = c.get(f"{BASE}/analytics/radio")
    assert r.status_code == 502 and "missing_columns" in r.json()["detail"]
    assert c.get(f"{BASE}/analytics/tv").status_code == 200


def test_psb_degrades_when_one_of_its_two_files_is_missing(ctx):
    c, _, fake = ctx
    del fake.objects["psb-spend-by-source.xlsx"]
    body = c.get(f"{BASE}/analytics/psb").json()
    assert body["data"]["available"] == {"hours_spend": True, "spend_by_source": False}
    assert body["warnings"] == ["PSB spend by source is unavailable"] and len(body["datasets"]) == 1


def test_status_exposes_no_bucket_profile_or_credentials(ctx):
    c, *_ = ctx
    text = c.get(f"{BASE}/status").text
    for secret in ("test-ofcom-bucket", "media-platform", "AKIA", "aws_secret", "session_token"):
        assert secret not in text
    assert c.get(f"{BASE}/status").json()["credentials"] == "iam-role"


def test_refresh_requires_operator_credentials_and_reports_per_dataset_results(ctx):
    c, _, fake = ctx
    assert c.post(f"{BASE}/refresh").status_code == 401 and fake.calls == []
    assert c.post(f"{BASE}/refresh", headers={"X-API-Key": "wrong"}).status_code in (401, 403)
    first = c.post(f"{BASE}/refresh", headers=OP).json()["results"]
    assert {r["result"] for r in first} == {"ingested"} and len(first) == 5
    again = c.post(f"{BASE}/refresh", headers=OP).json()["results"]
    assert {r["result"] for r in again} == {"unchanged"}
    assert {r["result"] for r in c.post(f"{BASE}/refresh?force=true&dataset_id=telecoms", headers=OP).json()["results"]} == {"ingested"}
    assert c.post(f"{BASE}/refresh?dataset_id=nope", headers=OP).status_code == 404


def test_cron_endpoint_also_checks_ofcom_and_never_fails_the_tv_refresh(ctx):
    c, _, fake = ctx
    r = c.get("/api/v1/ingestion/cron", headers={"Authorization": "Bearer cron-key"})
    assert r.status_code == 200 and len(r.json()["ofcom"]) == 5
    fake.fail = RuntimeError("boom")
    r = c.get("/api/v1/ingestion/cron", headers={"Authorization": "Bearer cron-key"})
    assert r.status_code == 200 and all(x["result"] == "error" for x in r.json()["ofcom"])
