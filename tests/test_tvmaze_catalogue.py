"""Catalogue: validation, search and ambiguity, lookups, embedding, persistence, null handling, caching, rate limits."""
import sqlite3

import pytest

from services.tv import validate as v
from services.tv.brands import broadcaster_for
from services.tv.catalogue import RateLimited, clean, norm_title, truncate_embedded
from services.tv.client import NotFound, UpstreamError
from tests import tvmaze_support as t


def cat(tmp_path, routes, **kw):
    svc, transport = t.make(tmp_path, routes, **kw)
    return svc.catalogue, svc, transport


# -- validation --------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["0", "-1", "abc", "1.5", "", "999999999999"])
def test_ids_are_bounded_integers(bad):
    with pytest.raises(v.ParamError):
        v.positive_id(bad)


def test_dates_must_be_real_calendar_dates():
    assert v.iso_date("2026-02-28") == "2026-02-28"
    for bad in ("2026-02-30", "26-01-01", "2026/01/01", "tomorrow", "2026-1-1"):
        with pytest.raises(v.ParamError):
            v.iso_date(bad)


def test_embed_vocabulary_is_enforced():
    assert v.embeds("show", "episodes, cast,episodes") == ["episodes", "cast"]
    with pytest.raises(v.ParamError):
        v.embeds("show", "episodes,../../etc")
    with pytest.raises(v.ParamError):
        v.embeds("person", "episodes")


def test_external_ids_and_search_text():
    assert v.external_id("imdb", "tt0944947") == "tt0944947"
    for kind, bad in (("imdb", "0944947"), ("thetvdb", "abc"), ("tvrage", "-3"), ("other", "1")):
        with pytest.raises(v.ParamError):
            v.external_id(kind, bad)
    with pytest.raises(v.ParamError):
        v.search_text("a\x00b")
    with pytest.raises(v.ParamError):
        v.search_text("x" * 101)


def test_only_https_tvmaze_links_are_followed(tmp_path):
    c, _, transport = cat(tmp_path, {"/shows/1": t.SHOW})
    assert v.safe_link("https://api.tvmaze.com/shows/1") and v.safe_link("https://static.tvmaze.com/x.jpg")
    for bad in ("http://api.tvmaze.com/shows/1", "https://evil.example/shows/1", "https://api.tvmaze.com@evil.example/", None, 5):
        assert v.safe_link(bad) is None
    assert c.follow("https://api.tvmaze.com/shows/1")["id"] == 1
    for bad in ("https://evil.example/shows/1", "https://api.tvmaze.com/updates/shows", "https://api.tvmaze.com/shows/1/../../x"):
        with pytest.raises(v.ParamError):
            c.follow(bad)
    assert transport.calls == ["https://api.tvmaze.com/shows/1"]


def test_endpoint_template_bounds_cardinality():
    assert v.endpoint_template("/shows/82/cast") == "/shows/:id/cast"
    assert v.endpoint_template("/episodes/5/guestcast?x=1") == "/episodes/:id/guestcast"


# -- sanitising --------------------------------------------------------------------------------------
def test_clean_strips_html_and_foreign_artwork():
    out = clean({"summary": "<p>Hi <script>x</script>&amp; bye</p>", "image": {"medium": "https://evil.example/a.jpg", "original": "https://static.tvmaze.com/o.jpg"},
                 "resolutions": {"original": {"url": "http://static.tvmaze.com/x.jpg", "width": 1}}})
    assert "<" not in out["summary"] and out["summary"].endswith("& bye")
    assert out["image"] == {"medium": None, "original": "https://static.tvmaze.com/o.jpg"}
    assert out["resolutions"]["original"]["url"] is None


def test_null_fields_are_preserved_not_invented(tmp_path):
    c, *_ = cat(tmp_path, {"/shows/9": {"id": 9, "name": "Bare", "image": None, "summary": None, "network": None, "webChannel": None,
                                        "rating": {"average": None}, "genres": []}})
    data = c.get("show", 9)["data"]
    assert data["image"] is None and data["summary"] is None and data["rating"]["average"] is None


# -- search, ambiguity and lookups ----------------------------------------------------------------------
def test_search_returns_normalised_hits_with_ids(tmp_path):
    c, *_ = cat(tmp_path, {"/search/shows": [t.hit(5, "Girls", 0.9), t.hit(6, "Girls5eva", 0.5)],
                           "/search/people": [{"score": 1, "person": t.PERSON}]})
    res = c.search("girls")
    assert [s["id"] for s in res["shows"]] == [5, 6] and res["shows"][0]["year"] == "2020"
    assert res["people"][0]["name"] == "Ada Actor" and res["source"]["licence"] == "CC BY-SA 4.0"
    assert c.search("girls", "shows")["people"] == []


def test_ambiguous_titles_are_never_auto_selected(tmp_path):
    two = [t.hit(5, "Girls", 0.9, premiered="2012-04-15"), t.hit(6, "Girls", 0.88, premiered="2020-01-01")]
    c, *_ = cat(tmp_path, {"/search/shows": two, "/singlesearch/shows": t.show(5, name="Girls")})
    res = c.resolve_show("girls")
    assert res["state"] == "ambiguous" and res["match"] is None
    assert [x["id"] for x in res["candidates"]] == [5, 6]
    assert res["tvmaze_best_guess"]["verified"] is False       # TVmaze's guess is offered, flagged, never used


def test_unique_exact_title_resolves_to_a_verified_id(tmp_path):
    hits = [t.hit(5, "Girls", 0.9), t.hit(6, "Girls5eva", 0.7)]
    c, *_ = cat(tmp_path, {"/search/shows": hits, "/singlesearch/shows": t.show(5, name="Girls")})
    res = c.resolve_show("Girls")
    assert res["state"] == "resolved" and res["match"]["id"] == 5


def test_no_match_and_unknown_singlesearch(tmp_path):
    c, *_ = cat(tmp_path, {"/search/shows": []})
    res = c.resolve_show("zzzz nothing")
    assert res["state"] == "not_found" and res["match"] is None and res["tvmaze_best_guess"] is None


@pytest.mark.parametrize("kind,value", [("imdb", "tt0000001"), ("thetvdb", "5678"), ("tvrage", "1234")])
def test_lookup_by_each_external_id(tmp_path, kind, value):
    c, _, transport = cat(tmp_path, {"/lookup/shows": t.SHOW})
    res = c.lookup(**{kind: value})
    assert res["data"]["id"] == 1 and res["lookup"]["type"] == kind
    assert res["lookup"]["legacy"] is (kind == "tvrage")
    assert f"{kind}={value}" in transport.calls[0]


def test_lookup_requires_exactly_one_id(tmp_path):
    c, *_ = cat(tmp_path, {"/lookup/shows": t.SHOW})
    with pytest.raises(v.ParamError):
        c.lookup()
    with pytest.raises(v.ParamError):
        c.lookup(imdb="tt0000001", thetvdb="5")
    with pytest.raises(v.ParamError):
        c.lookup(imdb="nope")


def test_lookup_not_found_raises(tmp_path):
    c, *_ = cat(tmp_path, {})
    with pytest.raises(NotFound):
        c.lookup(imdb="tt9999999")


# -- embedding ------------------------------------------------------------------------------------------
def test_embedding_is_encoded_as_repeated_embed_params(tmp_path):
    c, _, transport = cat(tmp_path, {"/shows/1": t.SHOW_EMBEDDED})
    c.get("show", 1, embed=["episodes", "cast"])
    assert transport.calls[0].endswith("/shows/1?embed%5B%5D=episodes&embed%5B%5D=cast")


def test_embedded_lists_are_capped_and_flagged():
    many = {"_embedded": {"episodes": [{"id": i} for i in range(v.MAX_EMBEDDED_ITEMS + 50)], "cast": [{"id": 1}]}}
    out = truncate_embedded(many)
    assert len(out["_embedded"]["episodes"]) == v.MAX_EMBEDDED_ITEMS
    assert out["_embedded_truncated"]["episodes"]["total"] == v.MAX_EMBEDDED_ITEMS + 50 and "cast" not in out["_embedded_truncated"]


def test_programme_page_uses_one_embedded_request_and_splits_upcoming_previous(tmp_path):
    c, _, transport = cat(tmp_path, {"/shows/1": t.SHOW_EMBEDDED})
    page = c.programme_page(1)
    assert len(transport.calls) == 1 and "embed%5B%5D=akas" in transport.calls[0]
    assert [e["id"] for e in page["upcoming"]] == [101] and {e["id"] for e in page["previous"]} == {100, 102}
    assert page["broadcaster"] == {"id": "bbc", "name": "BBC"} and page["channel"]["kind"] == "network"
    assert page["images"] and "community score" in page["rating_note"]
    assert page["images"][1]["resolutions"]["original"]["url"] is None      # non-TVmaze artwork dropped


# -- persistence --------------------------------------------------------------------------------------------
def rows(svc, sql):
    with svc.store.conn() as db:
        return [tuple(r) for r in db.execute(sql)]


def test_show_page_persists_entities_idempotently(tmp_path):
    c, svc, _ = cat(tmp_path, {"/shows/1": t.SHOW_EMBEDDED})
    c.get("show", 1, embed=["episodes", "seasons", "cast", "crew", "akas", "images"])
    c.cache.clear()
    c.get("show", 1, embed=["episodes", "seasons", "cast", "crew", "akas", "images"])      # second fetch: upserts, not duplicates
    assert rows(svc, "SELECT COUNT(*) FROM tv_show_episodes") == [(3,)]
    assert rows(svc, "SELECT COUNT(*) FROM tv_seasons") == [(1,)]
    assert rows(svc, "SELECT COUNT(*) FROM tv_people") == [(2,)]
    assert rows(svc, "SELECT COUNT(*) FROM tv_credits") == [(2,)]
    assert rows(svc, "SELECT COUNT(*) FROM tv_akas") == [(2,)]
    assert rows(svc, "SELECT COUNT(*) FROM tv_images") == [(2,)]
    assert rows(svc, "SELECT imdb_id, thetvdb_id, tvrage_id FROM tv_programmes WHERE programme_id=1") == [("tt0000001", 5678, 1234)]
    assert rows(svc, "SELECT url_original FROM tv_images WHERE image_id=2") == [(None,)]
    assert rows(svc, "SELECT change FROM tv_change_log WHERE entity_type='show'") == [("inserted",)]


def test_person_credits_resolve_ids_only_from_genuine_links(tmp_path):
    c, svc, _ = cat(tmp_path, {"/people/7": t.PERSON, "/people/7/castcredits": t.CREDITS})
    c.get("person", 7)
    c.get("castcredits", 7)
    got = rows(svc, "SELECT programme_id, character_id, character_name FROM tv_credits WHERE person_id=7")
    assert got == [(1, 900, "Hero")]                 # the evil.example link is ignored, not stored


def test_episode_embed_persists_show_and_guest_credits(tmp_path):
    ep = {**t.EPISODE, "_embedded": {"show": t.SHOW, "guestcast": t.CAST}}
    c, svc, _ = cat(tmp_path, {"/episodes/100": ep})
    res = c.get("episode", 100, embed=["show", "guestcast"])
    assert res["data"]["_embedded"]["show"]["id"] == 1
    assert rows(svc, "SELECT credit_type, episode_id FROM tv_credits") == [("guestcast", 100)]
    assert rows(svc, "SELECT COUNT(*) FROM tv_programmes WHERE programme_id=1") == [(1,)]


def test_persist_failure_does_not_break_the_response(tmp_path, monkeypatch):
    c, *_ = cat(tmp_path, {"/shows/1": t.SHOW})
    monkeypatch.setattr(c.db, "persist_show", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("disk full")))
    assert c.get("show", 1)["data"]["id"] == 1


# -- caching, stale data, rate limits ---------------------------------------------------------------------------
def test_standard_responses_are_cached_and_counted(tmp_path):
    c, _, transport = cat(tmp_path, {"/shows/1": t.SHOW})
    assert c.get("show", 1)["meta"]["state"] == "live"
    assert c.get("show", 1)["meta"]["state"] == "cache"
    assert len(transport.calls) == 1
    assert c.stats["/shows/:id"]["hits"] == 1 and c.stats["/shows/:id"]["misses"] == 1


def test_long_lived_endpoints_use_the_24h_cache(tmp_path):
    c, *_ = cat(tmp_path, {"/schedule/full": [], "/shows": [t.SHOW]})
    c.get("schedule_full")
    c.get("show_index", page=0)
    assert c.long_cache.ttl == 86_400 and len(c.long_cache._data) == 2 and not c.cache._data


def test_stale_copy_is_served_when_upstream_fails(tmp_path):
    c, *_ = cat(tmp_path, {"/shows/1": [(200, t.SHOW), (500, {})]}, max_retries=0)
    c.get("show", 1)
    c.cache._data = {k: (-1e12, val[1]) for k, val in c.cache._data.items()}          # expire
    res = c.get("show", 1)
    assert res["meta"]["state"] == "stale" and res["data"]["id"] == 1 and c.stats["/shows/:id"]["stale"] == 1


def test_rate_limit_retries_with_backoff_then_succeeds(tmp_path):
    c, svc, transport = cat(tmp_path, {"/shows/1": [(429, {}, {"Retry-After": "1"}), (200, t.SHOW)]})
    assert c.get("show", 1)["data"]["id"] == 1 and len(transport.calls) == 2
    assert rows(svc, "SELECT status FROM tv_api_requests ORDER BY id") == [(429,), (200,)]


def test_persistent_429_without_cache_raises_rate_limited(tmp_path):
    c, *_ = cat(tmp_path, {"/shows/1": [(429, {})]}, max_retries=1)
    with pytest.raises(RateLimited):
        c.get("show", 1)
    assert c.stats["/shows/:id"]["rate_limited"] == 1


def test_upstream_5xx_and_404(tmp_path):
    c, *_ = cat(tmp_path, {"/shows/1": [(503, {})]}, max_retries=0)
    with pytest.raises(UpstreamError):
        c.get("show", 1)
    with pytest.raises(NotFound):
        c.get("show", 2)


def test_disabled_integration_is_a_clear_error(tmp_path):
    c, *_ = cat(tmp_path, {"/shows/1": t.SHOW}, tvmaze_enabled=False)
    with pytest.raises(UpstreamError, match="disabled"):
        c.get("show", 1)


# -- schedules: linear vs local vs global streaming -----------------------------------------------------------------
def test_streaming_scopes_map_to_distinct_upstream_queries(tmp_path):
    c, _, transport = cat(tmp_path, {"/schedule/web": []})
    for scope in ("uk", "global", "all"):
        c.schedule_streaming("2026-07-01", scope)
        c.cache.clear()
    calls = transport.calls
    assert "country=GB" in calls[0] and "country=&" in calls[1] + "&" and "country" not in calls[2]
    assert c.schedule_streaming("2026-07-01", "global")["meta"]["scope_note"].startswith("Global streaming services are not confirmed")
    with pytest.raises(v.ParamError):
        c.schedule_streaming("2026-07-01", "country", "UK1")


# -- broadcaster matching ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,expected", [
    ("BBC One", "bbc"), ("BBC One HD", "bbc"), ("BBC Scotland", "bbc"), ("BBC News (Europe)", "bbc"), ("BBC iPlayer", "bbc"),
    ("ITV1", "itv"), ("ITV2", "itv"), ("ITVBe", "itv"), ("ITV Wales", "itv"), ("ITVX", "itv"),
    ("Channel 4", "channel4"), ("E4", "channel4"), ("More4", "channel4"), ("Film4", "channel4"), ("E4 Extra", "channel4"),
    ("5", "channel5"), ("Channel 5", "channel5"), ("5STAR", "channel5"), ("5USA", "channel5"), ("5SELECT", "channel5"), ("5ACTION", "channel5"),
    ("Sky News", "sky"), ("Sky Atlantic", "sky"), ("Sky Max", "sky"), ("Sky Sports Main Event", "sky"), ("Sky Cinema Premiere", "sky"),
    ("Netflix", None), ("TLC", None), ("5 Live", None), ("Skyline", None), ("BBCA", None), ("", None)])
def test_channel_names_map_to_broadcaster_groups(name, expected):
    got = broadcaster_for(name)
    assert (got["id"] if got else None) == expected


def test_verified_ids_beat_names_and_id_spaces_are_separate():
    assert broadcaster_for("Totally Renamed", "network", 12)["id"] == "bbc"
    assert broadcaster_for("Totally Renamed", "web", 54)["id"] == "itv"
    assert broadcaster_for("Totally Renamed", "web", 12) is None          # network 12 is not web channel 12
    assert broadcaster_for("Netflix", "web", 1) is None


def test_norm_title():
    assert norm_title("  The  Office (US)! ") == "the office us" and norm_title(None) == ""
