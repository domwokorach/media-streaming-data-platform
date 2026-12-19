"""Incremental sync, checkpoints, index pagination, schedule coverage/backfill, scope separation, migrations, monitoring."""
import sqlite3
from datetime import timedelta

import pytest

from services.tv import migrations
from services.tv import validate as v
from services.tv.analytics import Q
from services.tv.models import Show
from services.tv.pipeline import availability_scope, transform
from services.tv.store import Store
from services.tv.timeutil import utcnow
from tests import tvmaze_support as t
from tests.tv_support import BAD_ITEMS, SHOW_WEB, TV_SCHEDULE, WEB_SCHEDULE, episode


def rows(svc, sql, *p):
    with svc.store.conn() as db:
        return [tuple(r) for r in db.execute(sql, p)]


def seeded(tmp_path, routes, known=((1, 1_000), (2, 1_000)), **kw):
    svc, transport = t.make(tmp_path, routes, **kw)
    svc.store.upsert_programmes([{"programme_id": i, "name": f"S{i}", "genres": "", "ingested_at": "2026-01-01T00:00:00Z", "source_updated": ts}
                                 for i, ts in known])
    return svc, transport


# -- /updates: compare timestamps, refresh only what changed ---------------------------------------------------------
def test_updates_refresh_only_known_changed_shows(tmp_path):
    feed = {"1": 2_000, "2": 1_000, "3": 5_000}          # 1 changed, 2 current, 3 unknown locally
    svc, transport = seeded(tmp_path, {"/updates/shows": feed, "/shows/1": t.show(1, updated=2_000)})
    out = svc.syncer.updates("shows", "week")
    assert (out["examined"], out["refreshed"], out["unchanged"], out["skipped_unknown"], out["pending"]) == (3, 1, 1, 1, 0)
    assert [c.split("tvmaze.com")[1] for c in transport.calls] == ["/updates/shows?since=week", "/shows/1"]   # no request for 2 or 3
    assert rows(svc, "SELECT source_updated FROM tv_programmes WHERE programme_id=1") == [(2_000,)]
    assert rows(svc, "SELECT change FROM tv_change_log WHERE entity_id=1") == [("updated",)]
    assert svc.syncer.updates("shows", "week")["refreshed"] == 0          # second run: stored timestamp is now current


@pytest.mark.parametrize("since", ["day", "week", "month", None])
def test_updates_since_windows(tmp_path, since):
    svc, transport = seeded(tmp_path, {"/updates/shows": {}})
    assert svc.syncer.updates("shows", since)["status"] == "success"
    assert transport.calls[0].endswith("/updates/shows" + (f"?since={since}" if since else ""))


def test_updates_reject_invalid_parameters(tmp_path):
    svc, _ = seeded(tmp_path, {})
    with pytest.raises(v.ParamError):
        svc.syncer.updates("shows", "year")
    with pytest.raises(v.ParamError):
        svc.syncer.updates("episodes", "day")


def test_updates_queue_is_bounded_and_resumes_from_checkpoint(tmp_path):
    feed = {str(i): 9_000 for i in range(1, 6)}
    routes = {"/updates/shows": feed, **{f"/shows/{i}": t.show(i, updated=9_000) for i in range(1, 6)}}
    svc, transport = seeded(tmp_path, routes, known=[(i, 1_000) for i in range(1, 6)])
    first = svc.syncer.updates("shows", "day", max_refresh=2)
    assert (first["refreshed"], first["pending"], first["status"]) == (2, 3, "partial")
    assert svc.syncer.db.get_state("updates:shows")["cursor"]["pending"] == [3, 4, 5]
    second = svc.syncer.updates("shows", "day", max_refresh=10)
    assert second["refreshed"] == 3 and second["pending"] == 0 and second["status"] == "success"
    shows_fetched = [c for c in transport.calls if "/shows/" in c]
    assert len(shows_fetched) == 5 and len(set(shows_fetched)) == 5         # nothing fetched twice


def test_rate_limit_stops_the_run_and_keeps_remaining_work(tmp_path):
    routes = {"/updates/shows": {"1": 9_000, "2": 9_000}, "/shows/1": [(429, {})], "/shows/2": t.show(2)}
    svc, _ = seeded(tmp_path, routes, max_retries=0)
    out = svc.syncer.updates("shows", "day")
    assert out["status"] == "partial" and out["refreshed"] == 0 and out["pending"] == 2    # stopped at the first 429
    routes_ok = {"/shows/1": t.show(1, updated=9_000), "/shows/2": t.show(2, updated=9_000)}
    svc.client.transport.routes.update({k: [(200, val)] for k, val in routes_ok.items()})
    again = svc.syncer.updates("shows", "day")
    assert again["refreshed"] == 2 and again["pending"] == 0


def test_missing_upstream_is_recorded_and_failures_give_up_after_five_attempts(tmp_path):
    routes = {"/updates/shows": {"1": 9_000, "2": 9_000}, "/shows/2": [(500, {})]}      # 1 -> 404, 2 -> always 500
    svc, _ = seeded(tmp_path, routes, max_retries=0)
    for _ in range(5):
        svc.syncer.updates("shows", "day")
    assert ("1", "missing_upstream") in [(str(r[0]), r[1]) for r in rows(svc, "SELECT entity_id, change FROM tv_change_log")]
    assert rows(svc, "SELECT change FROM tv_change_log WHERE entity_id=2") == [("gave_up",)]
    assert svc.syncer.db.get_state("updates:shows")["cursor"]["pending"] == []


def test_updates_feed_failure_is_reported_not_raised(tmp_path):
    svc, _ = seeded(tmp_path, {"/updates/shows": [(503, {})]}, max_retries=0)
    out = svc.syncer.updates("shows", "day")
    assert out["status"] == "failed" and rows(svc, "SELECT status FROM tv_sync_log") == [("failed",)]


def test_people_updates_use_person_timestamps(tmp_path):
    svc, transport = t.make(tmp_path, {"/updates/people": {"7": 2_000_000_000, "9": 1}, "/people/7": {**t.PERSON, "updated": 2_000_000_000}})
    svc.catalogue.db.upsert("tv_people", [{"person_id": 7, "name": "Old", "source_updated": 1, "first_seen_at": "x", "fetched_at": "x"}])
    out = svc.syncer.updates("people", "month")
    assert (out["refreshed"], out["skipped_unknown"]) == (1, 1)
    assert rows(svc, "SELECT name, source_updated FROM tv_people") == [("Ada Actor", 2_000_000_000)]


# -- paginated indexes -------------------------------------------------------------------------------------------------
def test_index_ingestion_is_bounded_resumable_and_deduplicated(tmp_path):
    routes = {"/shows": [(200, [t.show(1), t.show(2)]), (200, [t.show(2), t.show(3)]), (404, {})]}
    svc, transport = t.make(tmp_path, routes)
    first = svc.syncer.index("shows", max_pages=1)
    assert first["new_records"] == 2 and first["next_page"] == 1 and not first["complete"]
    second = svc.syncer.index("shows", max_pages=1)
    assert second["records_seen"] == 2 and second["new_records"] == 1 and second["duplicates_prevented"] == 1
    last = svc.syncer.index("shows", max_pages=5)
    assert last["complete"] and last["next_page"] == 0                      # 404 past the end resets the cursor
    assert [c.rsplit("?", 1)[1] for c in transport.calls] == ["page=0", "page=1", "page=2"]
    assert rows(svc, "SELECT COUNT(*) FROM tv_programmes") == [(3,)]


def test_index_upstream_failure_keeps_the_cursor(tmp_path):
    svc, _ = t.make(tmp_path, {"/people": [(200, [t.PERSON]), (503, {})]}, max_retries=0)
    out = svc.syncer.index("people", max_pages=3)
    assert out["status"] == "partial" and out["next_page"] == 1 and out["errors"] == 1
    assert svc.syncer.db.get_state("index:people")["cursor"] == {"page": 1}


def test_full_schedule_stores_only_uk_relevant_future_entries(tmp_path):
    def entry(i, show, day):
        return {**episode(i, None), "airdate": day, "_embedded": {"show": show}}
    far = (utcnow() + timedelta(days=3)).date().isoformat()
    uk = t.show(1)
    us = {**t.show(2), "network": {"id": 9, "name": "NBC", "country": {"code": "US"}}}
    glob = {**t.show(3), "network": None, "webChannel": {"id": 5, "name": "Netflix", "country": None}}
    svc, _ = t.make(tmp_path, {"/schedule/full": [entry(1, uk, far), entry(2, us, far), entry(3, glob, far), entry(4, uk, "2000-01-01")]})
    out = svc.syncer.full_schedule()
    assert out["upstream_entries"] == 4 and out["future_entries"] == 3 and out["stored_uk_or_global"] == 2
    assert rows(svc, "SELECT episode_id, availability_scope FROM tv_episodes ORDER BY 1") == [(1, "uk"), (3, "global")]


# -- schedule scope, linear vs streaming, dedupe ---------------------------------------------------------------------------
def test_scope_distinguishes_uk_local_other_local_and_global_streaming():
    uk_web = Show.model_validate({"id": 1, "name": "A", "webChannel": {"id": 1, "name": "iPlayer", "country": {"code": "GB"}}})
    glob = Show.model_validate({"id": 2, "name": "B", "webChannel": {"id": 2, "name": "Netflix", "country": None}})
    us_web = Show.model_validate({"id": 3, "name": "C", "webChannel": {"id": 3, "name": "Hulu", "country": {"code": "US"}}})
    net = Show.model_validate({"id": 4, "name": "D", "network": {"id": 4, "name": "BBC One", "country": {"code": "GB"}}})
    assert [availability_scope(s, "streaming") for s in (uk_web, glob, us_web)] == ["uk", "global", "other_local"]
    assert availability_scope(net, "tv") == "uk" and availability_scope(Show.model_validate({"id": 5, "name": "E"}), "tv") is None


def test_overlapping_episode_records_are_deduplicated_across_schedules():
    seen: set[int] = set()
    a = transform(TV_SCHEDULE, "tv", "Europe/London", "now", seen)
    b = transform([{**episode(10, t.SHOW), "show": t.SHOW}, *WEB_SCHEDULE], "streaming", "Europe/London", "now", seen)
    assert a["duplicates"] == 1 and len(a["episodes"]) == 2 and b["duplicates"] == 1 and set(b["episodes"]) == {20}
    assert b["episodes"][20]["availability_scope"] == "uk" and b["episodes"][20]["network"] is None
    assert transform(BAD_ITEMS, "tv", "Europe/London", "now", set())["rejected"] == 3


def test_pipeline_stores_scope_channel_ids_and_broadcaster(tmp_path):
    svc, _ = t.make(tmp_path, {"/schedule": TV_SCHEDULE, "/schedule/web": WEB_SCHEDULE, "/updates/shows": {}})
    svc.refresh("test", "incremental")
    got = rows(svc, "SELECT episode_id, channel_kind, channel_id, availability_scope, broadcaster_id FROM tv_episodes ORDER BY 1")
    assert (10, "network", 12, "uk", "bbc") in got and (20, "web", 5, "uk", None) in got
    assert SHOW_WEB["webChannel"]["id"] == 5


# -- coverage and backfill ----------------------------------------------------------------------------------------------------
def test_coverage_records_each_fetched_date_and_failures_do_not_erase_success(tmp_path):
    svc, _ = t.make(tmp_path, {"/schedule": [(200, TV_SCHEDULE), (500, {})], "/schedule/web": []}, max_retries=0)
    svc.refresh("test", "backfill", ["2026-07-01"])
    svc.refresh("test", "backfill", ["2026-07-01"])               # second fetch fails; first success must stand
    cov = svc.store.coverage("2026-07-01", "2026-07-02")
    assert cov["kinds"]["tv"]["complete_days"] == 1 and cov["kinds"]["tv"]["missing"] == ["2026-07-02"] and cov["state"] == "partial"
    assert rows(svc, "SELECT status, items FROM tv_schedule_coverage WHERE kind='tv'") == [("complete", 2)]


def test_ensure_range_fetches_only_missing_dates_and_is_bounded(tmp_path):
    svc, transport = t.make(tmp_path, {"/schedule": [], "/schedule/web": []})
    out = svc.syncer.ensure_range("2026-07-01", "2026-07-10", limit=3)
    assert out["fetched_days"] == 3 and out["status"] == "partial" and out["coverage"]["kinds"]["tv"]["complete_days"] == 3
    again = svc.syncer.ensure_range("2026-07-01", "2026-07-03", limit=5)
    assert again["fetched_days"] == 0 and again["status"] == "complete"
    assert sum("date=2026-07-0" in c for c in transport.calls) == 6          # 3 days x 2 kinds, never repeated


def test_backfill_validates_the_date_range(tmp_path):
    svc, _ = t.make(tmp_path, {"/schedule": [], "/schedule/web": []})
    with pytest.raises(v.ParamError):
        svc.syncer.backfill("2026-07-10", "2026-07-01")
    with pytest.raises(v.ParamError):
        svc.syncer.backfill("2026-01-01", "2026-03-01")
    assert svc.syncer.backfill("2026-07-01", "2026-07-02")["status"] == "success"


# -- broadcaster cards: no false zeros -----------------------------------------------------------------------------------------
def bc(svc, start, end):
    cards = svc.analytics.broadcasters(Q(preset="custom", start=__import__("datetime").date.fromisoformat(start),
                                         end=__import__("datetime").date.fromisoformat(end), compare=True))
    return {c["id"]: c for c in cards["data"]["items"]}, cards["data"]


def test_unfetched_period_is_not_ingested_not_zero(tmp_path):
    svc, _ = t.make(tmp_path, {"/schedule": [], "/schedule/web": []}, lazy_refresh=False)
    cards, _ = bc(svc, "2026-07-01", "2026-07-03")
    bbc = cards["bbc"]
    assert bbc["data_state"] == "not_ingested" and bbc["broadcasts"] is None and bbc["programmes"] is None
    assert "not a confirmed absence" in bbc["coverage_note"]


def test_card_figures_and_coverage_when_ingested(tmp_path):
    svc, _ = t.make(tmp_path, {"/schedule": TV_SCHEDULE, "/schedule/web": WEB_SCHEDULE, "/updates/shows": {}}, lazy_refresh=False)
    svc.refresh("test", "backfill", ["2026-07-01", "2026-07-02"])
    cards, data = bc(svc, "2026-07-01", "2026-07-02")
    bbc = cards["bbc"]
    assert bbc["data_state"] == "complete" and bbc["broadcasts"] == 2 and bbc["programmes"] == 1 and bbc["channels"] == ["BBC One"]
    assert bbc["genres"][0]["genre"] in ("Drama", "Crime") and bbc["coverage"]["tv_pct"] == 100.0
    assert cards["itv"]["broadcasts"] == 0 and cards["itv"]["data_state"] == "complete"       # genuinely none, with full coverage
    assert data["backfill"] is None


def test_partial_period_is_flagged_as_lower_bound(tmp_path):
    svc, _ = t.make(tmp_path, {"/schedule": TV_SCHEDULE, "/schedule/web": [], "/updates/shows": {}}, lazy_refresh=False)
    svc.refresh("test", "backfill", ["2026-07-01"])
    cards, _ = bc(svc, "2026-07-01", "2026-07-02")
    assert cards["bbc"]["data_state"] == "partial" and "lower bounds" in cards["bbc"]["coverage_note"]


def test_lazy_refresh_fills_the_selected_period_in_bounded_steps(tmp_path):
    svc, transport = t.make(tmp_path, {"/schedule": TV_SCHEDULE, "/schedule/web": [], "/updates/shows": {}}, lazy_refresh=True)
    start = (utcnow().date() + timedelta(days=1)).isoformat()
    end = (utcnow().date() + timedelta(days=9)).isoformat()
    _, data = bc(svc, start, end)
    assert data["backfill"]["periods"][0]["fetched_days"] == 5 and data["backfill"]["periods"][0]["missing_days"] > 0
    _, data2 = bc(svc, start, end)
    assert data2["backfill"]["periods"][0]["fetched_days"] == 4            # converges on the remaining days


# -- migrations ----------------------------------------------------------------------------------------------------------------------
def test_migrations_adopt_an_existing_database_without_losing_data(tmp_path):
    path = str(tmp_path / "old.db")
    from services.tv.store import SCHEMA
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO tv_programmes (programme_id, name, ingested_at) VALUES (1, 'Kept', 'x')")
    db.execute("INSERT INTO tv_episodes (episode_id, programme_id, schedule_kind, ingested_at) VALUES (5, 1, 'tv', 'x')")
    db.commit()
    db.close()
    store = Store(path)
    assert store.counts() == {"tv_programmes": 1, "tv_episodes": 1}
    with store.conn() as c:
        assert [m["version"] for m in migrations.applied(c)] == [1, 2, 3]
        assert {"availability_scope", "broadcaster_id"} <= {r[1] for r in c.execute("PRAGMA table_info(tv_episodes)")}
        assert {"tv_people", "tv_credits", "tv_sync_state"} <= {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert c.execute("SELECT name FROM tv_programmes").fetchone()[0] == "Kept"


def test_migrations_are_idempotent_and_atomic(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "m.db"))
    with store.conn() as c:
        assert migrations.migrate(c) == []                       # already applied on first connect
    db = sqlite3.connect(str(tmp_path / "bad.db"))
    db.execute("CREATE TABLE keep (x)")
    db.commit()
    monkeypatch.setattr(migrations, "MIGRATIONS", ((1, "ok", lambda d: None),
                                                   (2, "boom", lambda d: (d.execute("CREATE TABLE half (x)"), 1 / 0))))
    with pytest.raises(ZeroDivisionError):
        migrations.migrate(db)
    assert [m["version"] for m in migrations.applied(db)] == [1]          # 1 stays, 2 rolled back
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='half'").fetchone()


def test_credit_and_image_tables_enforce_uniqueness(tmp_path):
    svc, _ = t.make(tmp_path, {})
    db = svc.catalogue.db
    row = {"credit_key": "cast:1:2::3", "credit_type": "cast", "person_id": 1, "programme_id": 2, "fetched_at": "x"}
    db.upsert("tv_credits", [row, {**row, "character_name": "Updated"}])
    assert rows(svc, "SELECT COUNT(*), MAX(character_name) FROM tv_credits") == [(1, "Updated")]


# -- monitoring -------------------------------------------------------------------------------------------------------------------------
def test_monitoring_separates_connectivity_from_ingestion(tmp_path):
    svc, _ = t.make(tmp_path, {"/shows/1": t.SHOW, "/schedule": [(500, {})], "/schedule/web": [(500, {})]}, max_retries=0)
    svc.catalogue.get("show", 1)
    svc.catalogue.get("show", 1)
    svc.refresh("test", "backfill", ["2026-07-01"])               # reachable upstream, but ingestion failed
    m = svc.syncer.monitoring()
    assert m["upstream"]["requests"] == 3 and m["upstream"]["failed"] == 2
    assert m["ingestion"]["last_run_status"] == "failed" and m["ingestion"]["last_successful_sync"] is None
    assert m["cache"]["hits"] == 1 and m["cache"]["misses"] == 1 and m["cache"]["hit_rate_pct"] == 50.0
    assert {e["endpoint"] for e in m["endpoints"]} == {"/shows/:id", "/schedule", "/schedule/web"}
    assert m["status_codes"] == {"200": 1, "500": 2} and m["coverage"]["failed"] == 2


def test_monitoring_counts_rate_limit_responses_and_duplicates_prevented(tmp_path):
    svc, _ = t.make(tmp_path, {"/shows/1": [(429, {}), (200, t.SHOW)], "/schedule": TV_SCHEDULE, "/schedule/web": []})
    svc.catalogue.get("show", 1)
    svc.refresh("test", "backfill", ["2026-07-01"])
    m = svc.syncer.monitoring()
    assert m["upstream"]["rate_limited"] == 1 and m["ingestion"]["duplicates_prevented"] == 1
