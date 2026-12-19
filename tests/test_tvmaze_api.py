"""HTTP layer for /api/v1/tvmaze: every endpoint family, error states, auth, CORS, exports, and report consistency."""
import csv
import io
import os

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv.catalogue import SPECS
from services.tv.tvmaze_coverage import COVERAGE
from tests import tvmaze_support as t

OP = {"X-API-Key": "op-key"}
B = "/api/v1/tvmaze"
ROUTES = {
    "/search/shows": [t.hit(5, "Girls", 0.9), t.hit(6, "Girls", 0.8)], "/search/people": [{"score": 1, "person": t.PERSON}],
    "/singlesearch/shows": t.show(5, name="Girls"), "/lookup/shows": t.SHOW,
    "/schedule": [], "/schedule/web": [], "/schedule/full": [], "/shows": [t.SHOW], "/people": [t.PERSON],
    "/shows/1": t.SHOW_EMBEDDED, "/shows/1/episodes": t.EPISODES, "/shows/1/alternatelists": [{"id": 3, "name": "DVD"}],
    "/alternatelists/3": {"id": 3, "name": "DVD"}, "/alternatelists/3/alternateepisodes": [{"id": 1, "season": 1, "number": 1}],
    "/shows/1/episodebynumber": t.EPISODES[0], "/shows/1/seasons": t.SEASONS, "/seasons/55/episodes": t.EPISODES,
    "/shows/1/cast": t.CAST, "/shows/1/crew": t.CREW, "/shows/1/akas": t.AKAS, "/shows/1/images": t.IMAGES,
    "/episodes/100": t.EPISODE, "/episodes/100/guestcast": t.CAST, "/episodes/100/guestcrew": t.CREW,
    "/people/7": t.PERSON, "/people/7/castcredits": t.CREDITS, "/people/7/crewcredits": [], "/people/7/guestcastcredits": [],
    "/updates/shows": {"1": 5_000, "9": 4_000}, "/updates/people": {"7": 5_000},
}


@pytest.fixture
def ctx(tmp_path):
    svc, transport = t.make(tmp_path, ROUTES)
    return TestClient(create_app(object(), svc)), svc, transport


# every upstream endpoint family has a working local route ---------------------------------------------------------------
GET_CASES = [
    ("search_shows", "/search?q=girls&type=shows", lambda r: len(r["shows"]) == 2),
    ("search_people", "/search?q=ada&type=people", lambda r: r["people"][0]["id"] == 7),
    ("singlesearch", "/search/resolve?q=girls", lambda r: r["state"] == "ambiguous"),
    ("lookup", "/lookup?imdb=tt0000001", lambda r: r["data"]["id"] == 1),
    ("schedule", "/schedule/tv?date=2026-07-01", lambda r: r["data"] == []),
    ("schedule_web", "/schedule/streaming?date=2026-07-01&scope=global", lambda r: r["meta"]["scope"] == "global"),
    ("schedule_full", "/schedule/full", lambda r: r["data"]["total"] == 0),
    ("show_index", "/shows?page=0", lambda r: r["data"]["items"][0]["id"] == 1),
    ("show", "/shows/1?embed=episodes,cast", lambda r: r["data"]["id"] == 1),
    ("show_episodes", "/shows/1/episodes?specials=true", lambda r: len(r["data"]) == 3),
    ("show_alternatelists", "/shows/1/alternatelists", lambda r: r["data"][0]["id"] == 3),
    ("alternatelist", "/alternatelists/3", lambda r: r["data"]["name"] == "DVD"),
    ("alternateepisodes", "/alternatelists/3/alternateepisodes?embed=episodes", lambda r: r["data"][0]["id"] == 1),
    ("episodebynumber", "/shows/1/episodebynumber?season=1&number=1", lambda r: r["data"]["id"] == 100),
    ("episodesbydate", "/shows/1/episodesbydate?date=2020-01-01", lambda r: r["data"] == [] and "No episode" in r["meta"]["note"]),
    ("show_seasons", "/shows/1/seasons", lambda r: r["data"][0]["id"] == 55),
    ("season_episodes", "/seasons/55/episodes", lambda r: len(r["data"]) == 3),
    ("show_cast", "/shows/1/cast", lambda r: r["data"][0]["person"]["name"] == "Ada Actor"),
    ("show_crew", "/shows/1/crew", lambda r: r["data"][0]["type"] == "Creator"),
    ("show_akas", "/shows/1/akas", lambda r: len(r["data"]) == 2),
    ("show_images", "/shows/1/images", lambda r: r["data"][1]["resolutions"]["original"]["url"] is None),
    ("episode", "/episodes/100", lambda r: r["data"]["id"] == 100 and "<" not in (r["data"]["summary"] or "")),
    ("guestcast", "/episodes/100/guestcast", lambda r: len(r["data"]) == 1),
    ("guestcrew", "/episodes/100/guestcrew", lambda r: len(r["data"]) == 1),
    ("person", "/people/7?embed=castcredits", lambda r: r["data"]["name"] == "Ada Actor"),
    ("castcredits", "/people/7/castcredits?embed=show", lambda r: len(r["data"]) == 2),
    ("crewcredits", "/people/7/crewcredits", lambda r: r["data"] == []),
    ("guestcastcredits", "/people/7/guestcastcredits", lambda r: r["data"] == []),
    ("people_index", "/people?page=0", lambda r: r["data"]["items"][0]["id"] == 7),
    ("updates_shows", "/updates/shows?since=day", lambda r: r["data"]["total"] == 2),
    ("updates_people", "/updates/people?since=month", lambda r: r["data"]["total"] == 1),
]


@pytest.mark.parametrize("name,path,check", GET_CASES, ids=[c[0] for c in GET_CASES])
def test_endpoint_family_works_and_carries_attribution(ctx, name, path, check):
    client, *_ = ctx
    res = client.get(B + path)
    assert res.status_code == 200, res.text
    body = res.json()
    assert check(body), body
    assert "tvmaze" in str(body.get("meta", body)).lower() or body.get("source")


def test_every_spec_has_a_get_case_and_a_coverage_row():
    assert {c[0] for c in GET_CASES} == set(SPECS) == set(COVERAGE)


def test_coverage_report_matches_real_routes_and_test_files(ctx):
    client, *_ = ctx
    import re
    paths = {re.sub(r"\{[a-z_]+\}", "{id}", p) for p in client.get("/openapi.json").json()["paths"]}
    for name, row in COVERAGE.items():
        route = re.sub(r"\{[a-z_]+\}", "{id}", row["route"].split(" ", 1)[1].split("?")[0])
        assert route in paths, (name, route)
        assert os.path.exists(row["tests"]) and row["status"] in ("implemented", "deferred", "unavailable")
    body = client.get(f"{B}/endpoints").json()
    assert sum(len(g["endpoints"]) for g in body["groups"]) == len(SPECS)


# -- search ergonomics -------------------------------------------------------------------------------------------------
def test_search_requires_two_characters_and_bounds_length(ctx):
    client, *_ = ctx
    assert client.get(f"{B}/search?q=a").status_code == 422
    assert client.get(f"{B}/search?q={'x' * 101}").status_code == 422
    assert client.get(f"{B}/search").status_code == 422


def test_resolved_state_returns_the_id(ctx):
    client, svc, transport = ctx
    transport.routes["/search/shows"] = [(200, [t.hit(5, "Girls", 0.9), t.hit(6, "Girls5eva", 0.5)])]
    body = client.get(f"{B}/search/resolve?q=Girls").json()
    assert body["state"] == "resolved" and body["match"]["id"] == 5


# -- errors are explicit ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/shows/0", "/shows/abc", "/shows/1?embed=nope", "/episodes/1?embed=cast", "/lookup",
                                  "/lookup?imdb=x", "/lookup?imdb=tt0000001&tvrage=1", "/schedule/tv?date=2026-13-40",
                                  "/schedule/tv?date=2026-07-01&country=GBR", "/schedule/streaming?date=2026-07-01&scope=bogus",
                                  "/shows/1/episodebynumber?season=-1&number=1", "/updates/shows?since=year", "/people/9999999999",
                                  "/shows?page=-1", "/schedule/coverage?start=2026-07-02&end=2026-07-01"])
def test_invalid_parameters_are_422(ctx, path):
    client, _, transport = ctx
    res = client.get(B + path)
    assert res.status_code == 422, (path, res.status_code)
    assert transport.calls == []                       # rejected before any upstream request


def test_unknown_record_is_404_and_not_an_upstream_error(ctx):
    client, *_ = ctx
    assert client.get(f"{B}/shows/999").status_code == 404
    assert client.get(f"{B}/people/999").status_code == 404


def test_upstream_failure_is_502_and_rate_limit_is_429_with_retry_after(tmp_path):
    svc, _ = t.make(tmp_path, {"/shows/1": [(500, {})], "/shows/2": [(429, {})]}, max_retries=0)
    client = TestClient(create_app(object(), svc))
    assert client.get(f"{B}/shows/1").status_code == 502
    limited = client.get(f"{B}/shows/2")
    assert limited.status_code == 429 and limited.headers["Retry-After"]


def test_stale_data_is_flagged_not_hidden(tmp_path):
    svc, _ = t.make(tmp_path, {"/shows/1": [(200, t.SHOW), (500, {})]}, max_retries=0)
    client = TestClient(create_app(object(), svc))
    client.get(f"{B}/shows/1")
    svc.catalogue.cache._data = {k: (-1e12, v[1]) for k, v in svc.catalogue.cache._data.items()}
    res = client.get(f"{B}/shows/1")
    assert res.status_code == 200 and res.json()["meta"]["state"] == "stale"
    assert "stale" in res.headers["Warning"] and res.headers["Cache-Control"] == "no-store"


def test_disabled_integration_returns_503(tmp_path):
    svc, _ = t.make(tmp_path, ROUTES, tvmaze_enabled=False)
    assert TestClient(create_app(object(), svc)).get(f"{B}/shows/1").status_code == 503


# -- embedding & composite ---------------------------------------------------------------------------------------------------
def test_embed_is_forwarded_once_as_embed_array_and_responses_are_sanitised(ctx):
    client, _, transport = ctx
    body = client.get(f"{B}/shows/1?embed=episodes,cast").json()
    assert transport.calls[0].endswith("embed%5B%5D=episodes&embed%5B%5D=cast")
    assert body["data"]["_embedded"]["episodes"][0]["summary"] == "First."


def test_programme_page_endpoint(ctx):
    client, *_ = ctx
    body = client.get(f"{B}/shows/1/page").json()
    assert body["show"]["name"] == "Mock Drama" and body["upcoming"][0]["id"] == 101 and body["source"]["licence"] == "CC BY-SA 4.0"


# -- people directory --------------------------------------------------------------------------------------------------------------
def test_people_directory_lists_stored_people_and_searches_live(ctx):
    client, svc, transport = ctx
    assert client.get(f"{B}/people/directory").json()["data"]["total"] == 0           # nothing fetched yet: empty, honestly
    body = client.get(f"{B}/people/directory?q=ada").json()
    assert body["meta"]["live_search"] == "live" and body["data"]["items"][0]["name"] == "Ada Actor"
    client.get(f"{B}/people/7/castcredits")
    credits = svc.catalogue.db.person_credits(7)
    assert credits[0]["programme_id"] == 1 and credits[0]["programme_name"] is None or credits[0]["programme_name"]
    assert client.get(f"{B}/people/directory?q=a").status_code == 422
    transport.routes["/search/people"] = [(500, {})]
    svc.catalogue.cache.clear()
    assert client.get(f"{B}/people/directory?q=zed").json()["meta"]["live_search"] == "unavailable"


# -- sync endpoints are operator-only ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/sync/updates", "/sync/index", "/sync/full-schedule", "/sync/schedule-range?start=2026-07-01&end=2026-07-02"])
def test_sync_requires_operator_key(ctx, path):
    client, *_ = ctx
    assert client.post(B + path).status_code == 401
    assert client.post(B + path, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post(B + path, headers=OP).status_code == 200


def test_sync_status_and_monitoring_are_public_and_uncached(ctx):
    client, *_ = ctx
    client.post(f"{B}/sync/updates", headers=OP)
    for path in ("/sync/status", "/monitoring"):
        res = client.get(B + path)
        assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"
    assert client.get(f"{B}/monitoring").json()["upstream"]["state"] == "connected"


def test_sync_routes_are_not_get_routes(ctx):
    client, *_ = ctx
    assert client.get(f"{B}/sync/updates").status_code == 405


# -- no open proxy, CORS ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/proxy?url=https://api.tvmaze.com/shows/1", "/raw/shows/1", "/shows/1/%2e%2e/%2e%2e/updates/shows",
                                  "/fetch?path=/shows/1", "/characters/1"])
def test_arbitrary_upstream_paths_are_not_reachable(ctx, path):
    client, _, transport = ctx
    assert client.get(B + path).status_code in (404, 422)
    assert transport.calls == []


def test_cors_is_closed_by_default_and_open_only_to_configured_origins(tmp_path):
    svc, _ = t.make(tmp_path, ROUTES)
    res = TestClient(create_app(object(), svc)).get(f"{B}/shows/1", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in res.headers
    svc2, _ = t.make(tmp_path / "b", ROUTES, cors_origins=("https://app.example",))
    ok = TestClient(create_app(object(), svc2))
    assert ok.get(f"{B}/shows/1", headers={"Origin": "https://app.example"}).headers["access-control-allow-origin"] == "https://app.example"
    assert "access-control-allow-origin" not in ok.get(f"{B}/shows/1", headers={"Origin": "https://evil.example"}).headers
    pre = ok.options(f"{B}/sync/updates", headers={"Origin": "https://app.example", "Access-Control-Request-Method": "DELETE"})
    assert pre.status_code == 400                      # only GET/POST are ever allowed


# -- exports -------------------------------------------------------------------------------------------------------------------------------------
def test_exports_are_csv_or_json_with_attribution_and_formula_guard(ctx):
    client, svc, _ = ctx
    svc.store.upsert_programmes([{"programme_id": 77, "name": "=HYPERLINK(\"x\")", "genres": "", "ingested_at": "x"}])
    body = client.get(f"{B}/export?dataset=programmes&format=csv")
    assert body.headers["content-type"].startswith("text/csv") and "attachment" in body.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(body.text)))
    assert rows[0][:2] == ["programme_id", "name"] and rows[1][1].startswith("'=")
    assert "CC BY-SA 4.0" in rows[-1][0]
    js = client.get(f"{B}/export?dataset=programmes&format=json").json()
    assert js["source"]["url"] == "https://www.tvmaze.com/" and js["rows"][0]["programme_id"] == 77
    for ds in ("people", "schedule", "sync_log", "requests"):
        assert client.get(f"{B}/export?dataset={ds}&format=json").status_code == 200
    assert client.get(f"{B}/export?dataset=secrets").status_code == 422
    assert client.get(f"{B}/export?limit=999999").status_code == 422


def test_schedule_full_filters_and_pages_server_side(tmp_path):
    def entry(i, cc):
        net = {"id": 1, "name": "N", "country": {"code": cc}}
        return {"id": i, "name": f"E{i}", "airstamp": f"2030-01-0{i}T10:00:00+00:00", "season": 1, "number": i,
                "_embedded": {"show": {"id": i, "name": f"S{i}", "network": net}}}
    svc, _ = t.make(tmp_path, {"/schedule/full": [entry(1, "GB"), entry(2, "US"), entry(3, "GB")]})
    client = TestClient(create_app(object(), svc))
    body = client.get(f"{B}/schedule/full?country=GB&limit=1&offset=1").json()["data"]
    assert body["total"] == 2 and [i["episode_id"] for i in body["items"]] == [3] and body["items"][0]["scope"] == "uk"


def test_schedule_coverage_endpoint_reports_gaps(ctx):
    client, *_ = ctx
    body = client.get(f"{B}/schedule/coverage?start=2026-07-01&end=2026-07-03").json()
    assert body["data"]["state"] == "none" and "does not mean nothing was broadcast" in body["meta"]["note"]


def test_streaming_scope_filter_on_existing_endpoint(ctx):
    client, svc, transport = ctx
    from tests.tv_support import TV_SCHEDULE, WEB_SCHEDULE
    transport.routes["/schedule"], transport.routes["/schedule/web"] = [(200, TV_SCHEDULE)], [(200, WEB_SCHEDULE)]
    svc.refresh("test", "backfill", ["2026-07-01"])
    assert client.get("/api/v1/tv/streaming?scope=uk").json()["total"] == 1
    assert client.get("/api/v1/tv/streaming?scope=global").json()["total"] == 0
    assert client.get("/api/v1/tv/streaming?scope=nowhere").status_code == 422
    assert client.get("/api/v1/tv/streaming").json()["items"][0]["availability_scope"] == "uk"
