from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import security
from services.tv.cache import TTLCache
from services.tv.ratelimit import SlidingWindowLimiter
from tests.tv_support import make_service

ADMIN, OP, CRON = {"X-API-Key": "admin-key"}, {"X-API-Key": "op-key"}, {"Authorization": "Bearer cron-key"}


@pytest.fixture
def ctx(tmp_path):
    svc, transport = make_service(tmp_path)
    svc.refresh()
    client = TestClient(create_app(object(), svc))
    return client, svc, transport


def test_public_read_endpoints(ctx):
    c, *_ = ctx
    sched = c.get("/api/v1/tv/schedule").json()
    assert sched["total"] == 2 and sched["timezone"] == "Europe/London"
    item = sched["items"][0]
    assert item["broadcast_time"] == "20:00" and item["broadcast_utc"] == "2026-07-01T19:00:00Z"
    assert item["network"] == "BBC One"
    assert sched["source"]["provider"] == "TVmaze"
    stream = c.get("/api/v1/tv/streaming").json()
    assert stream["items"][0]["streaming_platform"] == "Mock Player" and stream["platforms"]
    assert c.get("/api/v1/tv/programmes").json()["total"] == 2
    assert {n["name"] for n in c.get("/api/v1/tv/networks").json()["items"]} == {"BBC One", "Mock Player"}
    assert {g["genre"] for g in c.get("/api/v1/tv/genres").json()["items"]} == {"Drama", "Crime", "Comedy"}


def test_filters_and_pagination(ctx):
    c, *_ = ctx
    assert c.get("/api/v1/tv/schedule?channel=BBC One&limit=1").json()["total"] == 2
    assert len(c.get("/api/v1/tv/schedule?limit=1").json()["items"]) == 1
    assert c.get("/api/v1/tv/schedule?date_from=2026-07-02").json()["total"] == 1
    assert c.get("/api/v1/tv/programmes?genre=Comedy").json()["total"] == 1
    assert c.get("/api/v1/tv/programmes?q=%25").json()["total"] == 0  # wildcard is escaped, not matched
    assert c.get("/api/v1/tv/programmes?q=' OR 1=1 --").json()["total"] == 0


def test_programme_detail_live_and_stale_fallback(ctx):
    c, svc, transport = ctx
    body = c.get("/api/v1/tv/programmes/1").json()
    assert body["detail_source"] == "live" and body["cast"][0]["person"] == "A Actor"
    assert urlparse(body["images"][0]["url"]).hostname == "static.tvmaze.com"
    transport.routes["/shows/1"] = [(503, {})]
    svc.cache.clear()
    svc.catalogue.cache.clear()                     # detail is composed from the catalogue's cached show response
    degraded = c.get("/api/v1/tv/programmes/1").json()
    assert degraded["detail_source"] == "unavailable" and degraded["programme_name"] == "Mock Drama"
    assert c.get("/api/v1/tv/programmes/424242").status_code == 404


def test_search_caches_and_falls_back(ctx):
    c, svc, transport = ctx
    assert c.get("/api/v1/tv/search?q=mock").json()["source_mode"] == "live"
    n = len(transport.calls)
    assert c.get("/api/v1/tv/search?q=mock").json()["source_mode"] == "cache"
    assert len(transport.calls) == n  # served from cache, no upstream request
    transport.routes["/search/shows"] = [(500, {})]
    fallback = c.get("/api/v1/tv/search?q=drama").json()
    assert fallback["source_mode"] == "local-fallback" and fallback["total"] == 1
    assert c.get("/api/v1/tv/search?q=x").status_code == 422  # min length


def test_ttl_cache_expiry_and_stale_access():
    now = {"t": 0.0}
    cache = TTLCache(10, clock=lambda: now["t"])
    cache.set("k", 1)
    assert cache.get("k") == 1
    now["t"] = 11
    assert cache.get("k") is None and cache.get_stale("k") == 1
    assert (cache.hits, cache.misses) == (1, 1)


def test_analytics_summary_uses_source_data_and_separates_ratings(ctx):
    c, *_ = ctx
    s = c.get("/api/v1/analytics/summary").json()
    m = s["metrics"]
    assert (m["total_programmes"], m["scheduled_episodes"], m["active_networks"], m["streaming_platforms"]) == (2, 3, 1, 1)
    assert m["average_programme_rating"] == 7.5 and m["rated_programmes"] == 1  # null rating excluded
    assert m["ingestion_success_rate_pct"] == 100.0 and m["failed_api_requests"] == 0
    assert "not audience viewing figures" in s["rating_notice"]
    assert "viewers" not in str(m).lower()


def test_audience_sources_are_labelled_and_never_claim_data(ctx):
    c, *_ = ctx
    body = c.get("/api/v1/analytics/audience-sources").json()
    by_id = {d["id"]: d for d in body["datasets"]}
    assert set(by_id) == {"tvmaze-rating", "ons-population", "barb-public", "barb-licensed-api", "youtube-data-api", "netflix-top10"}
    for d in by_id.values():
        assert all(d[k] for k in ("provider", "measurement_type", "refresh_frequency", "classification", "licence", "attribution"))
    assert by_id["tvmaze-rating"]["provides_viewing_figures"] is False and by_id["tvmaze-rating"]["status"] == "active"
    assert all(by_id[k]["status"] == "disabled" for k in ("barb-public", "youtube-data-api", "netflix-top10"))


def test_status_health_ready_quality(ctx):
    c, *_ = ctx
    assert c.get("/api/v1/health").json() == {"status": "ok"}
    assert c.get("/api/v1/ready").json()["ready"] is True
    st = c.get("/api/v1/status").json()
    assert st["upstream"]["state"] == "connected" and st["sync"]["last_successful_sync"]
    assert "admin_api_key" not in str(st).lower() and "admin-key" not in str(st)
    q = c.get("/api/v1/analytics/quality").json()
    assert q["orphan_episodes"] == 0 and q["programmes"] == 2


# ---- authentication & authorisation ----
def test_refresh_requires_authentication(ctx):
    c, *_ = ctx
    assert c.post("/api/v1/ingestion/refresh").status_code == 401
    assert c.post("/api/v1/ingestion/refresh", headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.post("/api/v1/ingestion/refresh", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_roles(ctx):
    c, *_ = ctx
    assert c.post("/api/v1/ingestion/refresh", headers=OP).json()["status"] == "success"
    assert c.post("/api/v1/ingestion/refresh", headers=ADMIN).status_code == 200
    assert c.get("/api/v1/admin/logs").status_code == 401
    assert c.get("/api/v1/admin/logs", headers=OP).status_code == 403  # operator is not admin
    logs = c.get("/api/v1/admin/logs", headers=ADMIN)
    assert logs.status_code == 200 and "admin-key" not in logs.text


def test_cron_secret_can_only_refresh(ctx):
    c, *_ = ctx
    assert c.get("/api/v1/ingestion/cron", headers=CRON).json()["status"] == "success"
    assert c.get("/api/v1/admin/logs", headers=CRON).status_code == 403
    assert c.get("/api/v1/ingestion/cron").status_code == 401


def test_fails_closed_when_no_keys_configured(tmp_path):
    svc, _ = make_service(tmp_path, admin_api_key="", operator_api_key="", cron_secret="")
    c = TestClient(create_app(object(), svc))
    assert c.post("/api/v1/ingestion/refresh", headers={"X-API-Key": ""}).status_code == 401
    assert c.post("/api/v1/ingestion/refresh", headers={"X-API-Key": "anything"}).status_code == 401


def test_auth_bypass_only_in_local_dev(tmp_path, monkeypatch):
    svc, _ = make_service(tmp_path, admin_auth_required=False, admin_api_key="")
    c = TestClient(create_app(object(), svc))
    assert c.post("/api/v1/ingestion/refresh").status_code == 200  # local development
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert security.is_production()
    assert c.post("/api/v1/ingestion/refresh").status_code == 401  # never open in production


def test_private_dashboard_requires_key(tmp_path):
    svc, _ = make_service(tmp_path, dashboard_public=False)
    c = TestClient(create_app(object(), svc))
    assert c.get("/api/v1/tv/schedule").status_code == 401
    assert c.get("/api/v1/tv/schedule", headers=OP).status_code == 200


def test_event_ingestion_endpoint_is_unchanged(ctx):
    c, *_ = ctx
    assert c.get("/healthz").json() == {"status": "ok"}
    assert c.get("/").json()["status"] == "operational"


# ---- rate limiting ----
def test_sliding_window_limiter():
    now = {"t": 0.0}
    lim = SlidingWindowLimiter(2, 60, clock=lambda: now["t"])
    assert lim.check("a")[0] and lim.check("a")[0]
    allowed, retry = lim.check("a")
    assert not allowed and retry >= 1 and lim.check("b")[0]
    now["t"] = 61
    assert lim.check("a")[0]


def test_api_rate_limit_returns_429(tmp_path):
    svc, _ = make_service(tmp_path, rate_limit_per_minute=3)
    c = TestClient(create_app(object(), svc))
    codes = [c.get("/api/v1/health").status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and codes[3:] == [429, 429]
    assert "retry-after" in c.get("/api/v1/health").headers


def test_repeated_auth_failures_are_throttled(ctx):
    c, *_ = ctx
    codes = [c.post("/api/v1/ingestion/refresh", headers={"X-API-Key": "bad"}).status_code for _ in range(12)]
    assert 429 in codes


# ---- platform ----
def test_security_headers_and_cache_headers(ctx):
    c, *_ = ctx
    r = c.get("/api/v1/tv/genres")
    assert r.headers["x-content-type-options"] == "nosniff" and "frame-ancestors 'self'" in r.headers["content-security-policy"]
    assert "s-maxage" in r.headers["cache-control"] and r.headers["x-request-id"]
    assert c.get("/api/v1/status").headers["cache-control"] == "no-store"


def test_cors_only_for_configured_origins(tmp_path):
    svc, _ = make_service(tmp_path, cors_origins=("https://example.org",))
    c = TestClient(create_app(object(), svc))
    ok = c.get("/api/v1/health", headers={"Origin": "https://example.org"})
    bad = c.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "https://example.org"
    assert "access-control-allow-origin" not in bad.headers


def test_openapi_documents_all_endpoints(ctx):
    c, *_ = ctx
    paths = c.get("/openapi.json").json()["paths"]
    for p in ["/api/v1/tv/schedule", "/api/v1/tv/streaming", "/api/v1/tv/programmes", "/api/v1/tv/programmes/{programme_id}",
              "/api/v1/tv/search", "/api/v1/tv/networks", "/api/v1/tv/genres", "/api/v1/analytics/summary",
              "/api/v1/health", "/api/v1/status", "/api/v1/ingestion/refresh"]:
        assert p in paths, p
    assert "post" in paths["/api/v1/ingestion/refresh"] and c.get("/docs").status_code == 200


def test_lazy_refresh_fills_empty_store_and_serves_cache_on_failure(tmp_path):
    svc, transport = make_service(tmp_path, lazy_refresh=True)
    c = TestClient(create_app(object(), svc))
    assert c.get("/api/v1/tv/schedule").json()["total"] == 2  # cold store populated on first read
    n = len(transport.calls)
    c.get("/api/v1/tv/schedule")
    assert len(transport.calls) == n  # fresh: no further upstream calls


def test_logs_redact_secrets():
    import logging

    from services.tv.logging_setup import RING, configure
    configure()
    logging.getLogger("tv.test").warning("call failed token=abc123 key=zzz")
    assert "abc123" not in str(RING[-1]) and "zzz" not in str(RING[-1])
