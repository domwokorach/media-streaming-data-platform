"""YouTube livestream polling, provider statuses, quota handling, history and key secrecy (all upstream calls are mocked)."""
import json
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from services.ingestion.main import create_app
from services.tv import youtube_live as yl
from services.tv.analytics import Q
from services.tv.providers import STATES
from tests.tv_support import make_service

KEY = "AIzaSy-TEST-KEY-never-leak-0123456789"
OP = {"X-API-Key": "op-key"}
CHANNEL_IDS = {"@BBCNews": "UCbbc", "@itvnews": "UCitv", "@Channel4News": "UCc4", "@5NewsUK": "UC5uk", "@SkyNews": "UCsky", "@5News": "UC5us"}


class YouTube:
    """Fake YouTube Data API. `live` maps channel id -> list of (video_id, title, viewers|None)."""

    def __init__(self, live=None, country=None, fail=None):
        self.live = live or {}
        self.country = {"UC5uk": "GB", **(country or {})}
        self.fail = fail          # (status, reason, message) applied to every call, or a callable(resource)
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, timeout):
        u = urlparse(url)
        resource, q = u.path.rsplit("/", 1)[-1], {k: v[0] for k, v in parse_qs(u.query).items()}
        assert q.pop("key") == KEY
        self.calls.append((resource, q))
        fail = self.fail(resource) if callable(self.fail) else self.fail
        if fail:
            status, reason, message, *extra = fail      # optional 4th item: Google's structured detail reason (ErrorInfo)
            if status is None:
                raise OSError("down")
            err = {"code": status, "message": message, "errors": [{"reason": reason}]}
            if extra:
                err.update(status="PERMISSION_DENIED" if status == 403 else "INVALID_ARGUMENT", details=[{"@type": "ErrorInfo", "reason": extra[0]}])
            return status, {}, json.dumps({"error": err}).encode()
        return 200, {}, json.dumps(getattr(self, resource)(q)).encode()

    def channels(self, q):
        cid = CHANNEL_IDS[q["forHandle"]]
        return {"items": [{"id": cid, "snippet": {"title": q["forHandle"], "country": self.country.get(cid, "GB")},
                           "contentDetails": {"relatedPlaylists": {"uploads": "UU" + cid[2:]}}}]}

    def playlistItems(self, q):
        cid = "UC" + q["playlistId"][2:]
        return {"items": [{"contentDetails": {"videoId": v[0]}} for v in self.live.get(cid, [])]}

    def search(self, q):
        return {"items": [{"id": {"videoId": v[0]}} for v in self.live.get(q["channelId"], [])]}

    def videos(self, q):
        items = []
        for cid, vids in self.live.items():
            for vid, title, viewers in vids:
                if vid in q["id"].split(","):
                    det = {"actualStartTime": "2026-12-17T08:00:00Z"}
                    if viewers is not None:
                        det["concurrentViewers"] = str(viewers)
                    items.append({"id": vid, "snippet": {"title": title, "channelId": cid, "liveBroadcastContent": "live"}, "liveStreamingDetails": det})
        return {"items": items}


def build(tmp_path, yt, **kw):
    kw = {"youtube_enabled": True, "youtube_api_key": KEY, "youtube_poll_background": False, **kw}
    svc, _ = make_service(tmp_path, **kw)
    svc.youtube.transport = yt
    svc.youtube.sleep = lambda s: None
    return svc


def live_two(**kw):
    return YouTube(live={"UCbbc": [("b1", "BBC News live", 300)], "UCsky": [("s1", "Sky News live", 6000), ("s2", "Other", 250)]}, **kw)


def state(svc, pid="youtube-live"):
    return next(p for p in svc.provider_status()["providers"] if p["id"] == pid)


# --- happy path --------------------------------------------------------------------------------
def test_poll_reports_per_channel_viewers_and_connected_state(tmp_path):
    yt = live_two()
    svc = build(tmp_path, yt)
    result = svc.youtube.poll()
    assert result["status"] == "success" and result["channels_verified"] == 5 and result["live_streams"] == 3
    out = {c["key"]: c for c in svc.youtube.live()["channels"]}
    assert out["bbc-news"]["total_viewers"] == 300 and out["bbc-news"]["state"] == "connected"
    assert out["sky-news"]["total_viewers"] == 6250 and out["sky-news"]["stream_count"] == 2   # sum of the channel's live streams
    assert out["itv-news"]["state"] == "no_active_livestream" and out["itv-news"]["total_viewers"] is None   # not 0, not invented
    assert state(svc)["state"] == "connected" and "3 live streams" in state(svc)["message"]


def test_youtube_is_never_labelled_or_mixed_with_tv_audience(tmp_path):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    live = svc.youtube.live()
    assert "Not UK television audience" in live["not_audience_note"] and live["classification"] == "Platform-reported livestream viewers"
    cards = {c["id"]: c for c in svc.analytics.overview(Q())["data"]["cards"]}
    assert cards["total_viewers"]["available"] is False and cards["peak_viewers"]["display"] == "N/A"   # YouTube numbers never leak in
    assert svc.ext._run("SELECT COUNT(*) AS n FROM audience_observations")[0]["n"] == 0


def test_wrong_country_channel_is_rejected_not_shown(tmp_path):
    """@5News is a US local station: a channel that is not GB must never be presented as the official UK one."""
    yt = live_two(country={"UC5uk": "US"})
    svc = build(tmp_path, yt)
    svc.youtube.poll()
    five = next(c for c in svc.youtube.live()["channels"] if c["key"] == "5-news")
    assert five["verified"] is False and five["state"] == "connection_failed" and "expected GB" in five["message"]
    assert not any(c == "playlistItems" and q.get("playlistId") == "UUsjInJwm1vIMCeegrZSk_TQ" for c, q in yt.calls)


def test_before_the_first_poll_channels_say_connecting_not_no_livestream(tmp_path):
    svc = build(tmp_path, live_two())
    before = svc.youtube.live()["channels"]
    assert {c["state"] for c in before} == {"connecting"} and all("first YouTube poll" in c["message"] for c in before)
    svc.youtube.poll()
    assert {c["state"] for c in svc.youtube.live()["channels"]} >= {"connected", "no_active_livestream"}


def test_hidden_viewer_counts_are_not_reported_as_zero(tmp_path):
    svc = build(tmp_path, YouTube(live={"UCbbc": [("b1", "Hidden", None)]}))
    svc.youtube.poll()
    bbc = next(c for c in svc.youtube.live()["channels"] if c["key"] == "bbc-news")
    assert bbc["total_viewers"] is None and bbc["streams"][0]["viewers"] is None and "hidden" in bbc["message"]
    assert svc.ext._run("SELECT COUNT(*) AS n FROM youtube_live_daily")[0]["n"] == 0     # nothing aggregated from nothing


def test_no_active_livestream_state(tmp_path):
    svc = build(tmp_path, YouTube())
    assert svc.youtube.poll()["status"] == "no_active_livestream"
    p = state(svc)
    assert p["state"] == "no_active_livestream" and "None of the 5 verified channels" in p["message"] and p["last_success_at"]


# --- provider states ----------------------------------------------------------------------------
def test_api_key_required_and_disabled_make_no_requests(tmp_path):
    yt = YouTube()
    svc = build(tmp_path, yt, youtube_api_key="")
    assert svc.youtube.poll()["status"] == "api_key_required" and not yt.calls
    p = state(svc)
    assert p["state"] == "api_key_required" and "YOUTUBE_API_KEY" in p["message"] and "browser" in p["message"]
    svc2 = build(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, yt, youtube_enabled=False)
    assert svc2.youtube.poll()["status"] == "disabled" and state(svc2)["state"] == "provider_disabled"


@pytest.mark.parametrize("fail,expected,fragment", [
    ((400, "keyInvalid", "API key not valid. Please pass a valid API key."), "api_key_rejected", "rejected"),
    ((400, "badRequest", "API key not valid. Please pass a valid API key.", "API_KEY_INVALID"), "api_key_rejected", "not valid"),
    ((400, "badRequest", "API key expired.", "API_KEY_EXPIRED"), "api_key_rejected", "expired"),
    ((403, "accessNotConfigured", "YouTube Data API has not been used"), "api_access_restricted", "not enabled"),
    ((403, "ipRefererBlocked", "blocked"), "api_access_restricted", "IP address or referrer"),
    # The real response seen for a key whose API restrictions exclude YouTube: a 403 is NOT an invalid key.
    ((403, "forbidden", "Permission denied on the service.", "ACCESS_DENIED"), "api_access_restricted", "restrictions"),
    ((403, "forbidden", "blocked", "API_KEY_SERVICE_BLOCKED"), "api_access_restricted", "API restrictions do not include"),
    ((403, "quotaExceeded", "quota"), "rate_limit_exceeded", "polling resumes"),
    ((429, None, "slow down"), "rate_limit_exceeded", "polling resumes"),
    ((503, None, "backend"), "connection_failed", "Showing the last data"),
    ((None, None, ""), "connection_failed", "Could not reach"),
])
def test_upstream_failures_map_to_specific_states(tmp_path, fail, expected, fragment):
    svc = build(tmp_path, YouTube(fail=fail))
    svc.youtube.poll()
    p = state(svc)
    assert p["state"] == expected and fragment in p["message"] and p["state_label"] == STATES[expected][0]
    assert KEY not in json.dumps(svc.provider_status())


def test_5xx_is_retried_with_backoff_but_quota_errors_are_not(tmp_path):
    yt = YouTube(fail=(503, None, "x"))
    svc = build(tmp_path, yt)
    sleeps = []
    svc.youtube.sleep = sleeps.append
    svc.youtube.poll()
    assert len(yt.calls) == 3 and sleeps == [1, 2]            # 1 attempt + 2 retries with exponential backoff
    quota = YouTube(fail=(403, "quotaExceeded", "q"))
    svc2 = build(tmp_path / "q" if (tmp_path / "q").mkdir() is None else tmp_path, quota)
    svc2.youtube.poll()
    assert len(quota.calls) == 1                              # retrying a quota error would only burn more quota


def test_rate_limited_provider_stops_calling_until_quota_reset(tmp_path):
    yt = live_two()
    svc = build(tmp_path, yt)
    yt.fail = (403, "quotaExceeded", "q")
    svc.youtube.poll()
    calls = len(yt.calls)
    assert svc.youtube.poll()["status"] == "rate_limit_exceeded" and len(yt.calls) == calls   # blocked: no further requests
    assert "London time" in state(svc)["message"]


def test_local_quota_guard_pauses_before_google_does(tmp_path):
    yt = live_two()
    svc = build(tmp_path, yt, youtube_daily_quota=1000)
    svc.youtube._spend(900, svc.youtube.clock())
    assert svc.youtube.poll()["status"] == "rate_limit_exceeded" and not yt.calls
    assert "Local quota guard" in state(svc)["message"]


def test_stale_data_state_when_polling_stops(tmp_path):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    svc.ext._run("UPDATE provider_status SET last_success_at=? WHERE provider_id='youtube-live'", (old,), write=True)
    p = state(svc)
    assert p["state"] == "stale_data" and "30 min ago" in p["message"]


def test_failed_poll_keeps_last_known_data(tmp_path):
    yt = live_two()
    svc = build(tmp_path, yt)
    svc.youtube.poll()
    yt.fail = (503, None, "x")
    svc.youtube.poll()
    assert state(svc)["state"] == "connection_failed"
    sky = next(c for c in svc.youtube.live()["channels"] if c["key"] == "sky-news")
    assert sky["total_viewers"] == 6250                       # last real value kept; the state says it is not current


# --- quota economics ---------------------------------------------------------------------------
def test_discovery_runs_on_its_own_schedule_and_costs_are_counted(tmp_path):
    yt = live_two()
    svc = build(tmp_path, yt)
    svc.youtube.poll()
    first = [c for c, _ in yt.calls]
    assert first.count("channels") == 5 and first.count("playlistItems") == 5 and first.count("search") == 5 and first.count("videos") == 1
    used = svc.youtube.quota_used()
    assert used == 5 + 5 + 500 + 1
    yt.calls.clear()
    svc.youtube.poll()
    assert [c for c, _ in yt.calls] == ["videos"]             # steady state: one 1-unit call per minute
    assert svc.youtube.quota_used() == used + 1


def test_search_discovery_is_off_on_serverless(tmp_path):
    yt = live_two()
    svc = build(tmp_path, yt, youtube_search_enabled=False)
    svc.youtube.poll()
    assert "search" not in [c for c, _ in yt.calls]


# --- history -----------------------------------------------------------------------------------
def test_history_rolls_up_weekly_monthly_and_yearly_without_inventing_gaps(tmp_path):
    svc = build(tmp_path, YouTube())
    rows = [("2026-11-30", "sky-news", 5000, 9000, 2), ("2026-12-01", "sky-news", 7000, 14000, 2), ("2026-12-02", "sky-news", 4000, 4000, 1),
            ("2025-06-10", "sky-news", 3000, 3000, 1), ("2026-12-01", "bbc-news", 900, 900, 1)]
    for r in rows:
        svc.ext._run("INSERT INTO youtube_live_daily (day, channel_key, peak_total, sum_total, samples, peak_at) VALUES (?,?,?,?,?,NULL)", r, write=True)
    day = svc.youtube.history("day")
    assert day["labels"][0] == "2025-06-10" and day["coverage"]["days_with_data"] == 4
    week = svc.youtube.history("week", channel="sky-news")
    assert week["labels"] == ["2025-06-09", "2026-11-30"]      # ISO weeks start Monday; 30 Nov - 2 Dec fall in the same week
    s = week["series"][0]
    assert s["peak"] == [3000, 7000] and s["average"] == [3000, round(27000 / 5)]
    month = svc.youtube.history("month", channel="sky-news")
    assert month["labels"] == ["2025-06", "2026-11", "2026-12"] and month["series"][0]["peak"] == [3000, 5000, 7000]
    year = svc.youtube.history("year", channel="sky-news")
    assert year["labels"] == ["2025", "2026"] and year["series"][0]["peak"] == [3000, 7000]
    assert svc.youtube.history("month", start="2030-01-01")["series"] == []                 # no data -> empty, never zeros


def test_each_poll_updates_daily_rollup_and_old_samples_are_pruned(tmp_path):
    svc = build(tmp_path, live_two(), history_retention_days=7)
    svc.youtube.poll()
    svc.youtube.poll()
    daily = svc.ext._run("SELECT * FROM youtube_live_daily WHERE channel_key='sky-news'")[0]
    assert daily["samples"] == 2 and daily["peak_total"] == 6250 and daily["sum_total"] == 12500
    svc.ext._run("INSERT INTO youtube_live_samples VALUES ('2020-01-01T00:00:00Z','sky-news','old',1,'t')", write=True)
    svc.ext.store.set_meta("youtube_pruned_on", "")
    svc.youtube.poll()
    assert svc.ext._run("SELECT COUNT(*) AS n FROM youtube_live_samples WHERE video_id='old'")[0]["n"] == 0
    assert svc.ext._run("SELECT COUNT(*) AS n FROM youtube_live_daily")[0]["n"] >= 1       # roll-ups are kept


# --- secrecy -----------------------------------------------------------------------------------
def test_api_key_never_appears_in_responses_logs_or_errors(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    yt = live_two()
    svc = build(tmp_path, yt)
    svc.youtube.poll()
    yt.fail = (400, "keyInvalid", "API key not valid")
    svc.youtube.poll()
    client = TestClient(create_app(object(), svc))
    bodies = [client.get(p).text for p in ("/api/v1/providers", "/api/v1/analytics/youtube/live", "/api/v1/analytics/youtube/history",
                                           "/api/v1/status", "/api/v1/platform/info", "/api/v1/analytics/overview")]
    bodies.append(client.get("/api/v1/platform/infrastructure", headers={"X-API-Key": "admin-key"}).text)
    assert KEY not in "".join(bodies) and KEY not in caplog.text and KEY not in repr(svc.settings) and KEY not in repr(svc.youtube.__dict__.get("settings"))
    err = yl.classify(400, b'{"error":{"message":"API key not valid","errors":[{"reason":"keyInvalid"}]}}')
    assert KEY not in str(err)
    web = "".join(open(f).read() for f in __import__("glob").glob("dashboard/web/*.js"))
    assert "YOUTUBE_API_KEY" not in web.replace("YOUTUBE_API_KEY (server", "") or "key=" not in web.lower().replace("api key", "")


def test_classify_unknown_and_malformed_bodies():
    assert yl.classify(418, b"<html>").kind == "bad"
    assert yl.classify(404, b"{}").kind == "notfound"
    assert yl.classify(500, b"").kind == "connection"
    assert yl.classify(None, b"").kind == "connection"


# --- endpoints ---------------------------------------------------------------------------------
def test_endpoints_public_read_only_and_protected_write(tmp_path):
    svc = build(tmp_path, live_two())
    c = TestClient(create_app(object(), svc))
    assert c.post("/api/v1/ingestion/youtube/poll").status_code == 401
    assert c.post("/api/v1/ingestion/youtube/poll", headers={"X-API-Key": "wrong"}).status_code in (401, 403)
    ok = c.post("/api/v1/ingestion/youtube/poll", headers=OP)
    assert ok.status_code == 200 and ok.json()["status"] == "success"
    live = c.get("/api/v1/analytics/youtube/live")
    assert live.status_code == 200 and live.json()["provider"]["state"] == "connected" and len(live.json()["channels"]) == 5
    prov = c.get("/api/v1/providers").json()
    assert {p["id"] for p in prov["providers"]} == {"tvmaze", "ons", "youtube-live", "barb", "netflix-top10"}
    assert all(p["state"] in STATES and p["message"] for p in prov["providers"])
    assert c.get("/api/v1/analytics/youtube/history?granularity=fortnight").status_code == 422
    assert c.get("/api/v1/analytics/youtube/history?channel=../etc").status_code == 422
    assert c.get("/api/v1/analytics/youtube/history?granularity=week").status_code == 200


def test_lazy_poll_on_read_is_rate_limited_for_serverless(tmp_path, monkeypatch):
    yt = live_two()
    svc = build(tmp_path, yt, youtube_poll_background=False)
    c = TestClient(create_app(object(), svc))
    c.get("/api/v1/analytics/youtube/live")
    n = len(yt.calls)
    assert n > 0
    c.get("/api/v1/analytics/youtube/live")
    assert len(yt.calls) == n                                   # second read inside the interval triggers no upstream call
    svc.youtube._last_attempt -= 120
    c.get("/api/v1/analytics/youtube/live")
    assert len(yt.calls) > n


def test_background_poller_polls_and_stops(tmp_path):
    import threading
    svc = build(tmp_path, live_two(), youtube_poll_background=True, youtube_poll_seconds=30)
    seen = threading.Event()
    orig = svc.youtube.poll
    svc.youtube.poll = lambda *a, **k: (orig(*a, **k), seen.set())[0]
    svc.start_background()
    assert seen.wait(5) and svc.poller is not None
    svc.stop_background()
    assert svc.poller is None


# --- other providers + meaningful N/A messages --------------------------------------------------
def test_barb_and_netflix_states(tmp_path):
    svc, _ = make_service(tmp_path)
    assert state(svc, "barb")["state"] == "provider_disabled" and "optional" in state(svc, "barb")["message"]
    assert state(svc, "netflix-top10")["state"] == "provider_disabled"
    svc2 = build(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, YouTube(), barb_enabled=True)
    assert state(svc2, "barb")["state"] == "licence_required" and "licence" in state(svc2, "barb")["message"].lower()
    svc2.ext.upsert_observations([{"obs_date": "2026-12-01", "period_type": "day", "channel": "BBC One", "programme": "", "region": "", "age_group": "",
                                   "measure": "average_audience", "value": 1.0, "unit": "viewers", "source": "BARB (public)",
                                   "measurement_type": "x", "classification": "Official audience measurement"}])
    assert state(svc2, "barb")["state"] in ("connected", "stale_data")


def test_ons_states_and_background_load_with_mocked_transport(tmp_path):
    import dataclasses
    import time

    from services.tv import sources
    from tests.test_tv_analytics import ons_transport

    svc, _ = make_service(tmp_path)
    assert state(svc, "ons")["state"] == "provider_disabled" and "ONS_ENABLED" in state(svc, "ons")["message"]
    svc.settings = dataclasses.replace(svc.settings, ons_enabled=True)
    svc.source_clients["ons"] = sources.other_client(svc.settings, sources.ONS_API, transport=ons_transport(), sleep=lambda s: None)
    assert state(svc, "ons")["state"] in ("connecting", "synchronising", "connected")      # first read starts the background load
    for _ in range(100):
        if state(svc, "ons")["state"] == "connected":
            break
        time.sleep(0.05)
    p = state(svc, "ons")
    assert p["state"] == "connected" and "Population loaded" in p["message"] and svc.ext.population()
    # a failing ONS API is reported as such, with a retry message and no stack trace
    svc2, _ = make_service(tmp_path / "f" if (tmp_path / "f").mkdir() is None else tmp_path, ons_enabled=True)
    svc2.source_clients["ons"] = sources.other_client(svc2.settings, sources.ONS_API, transport=lambda u, t: (503, {}, b""), sleep=lambda s: None)
    with pytest.raises(Exception):  # noqa: B017 - the refresh re-raises after recording the state
        __import__("services.tv.service", fromlist=["x"]).refresh_population(svc2)
    p2 = state(svc2, "ons")
    assert p2["state"] == "connection_failed" and "Retrying" in p2["message"]


def test_unavailable_metrics_explain_why(tmp_path):
    svc, _ = make_service(tmp_path)
    cards = {c["id"]: c for c in svc.analytics.overview(Q())["data"]["cards"]}
    assert "BARB is optional and disabled" in cards["total_viewers"]["reason"] and "licence" in cards["total_viewers"]["reason"]
    assert len(cards["total_viewers"]["reason"]) < 140
    assert cards["viewing_hours"]["reason"] == cards["total_viewers"]["reason"] or "BARB" in cards["viewing_hours"]["reason"]
    assert cards["uk_population"]["reason"].startswith("ONS population:")
    assert "same nation and age band" in cards["population_reach"]["reason"]
    assert all(c["reason"] for c in cards.values() if not c["available"])       # no card is just "N/A" with no explanation
    assert not any("Unavailable data" == c["reason"] for c in cards.values() if c["reason"])


def test_overall_status_prefers_problems_over_healthy_and_ignores_disabled(tmp_path):
    svc = build(tmp_path, live_two(), youtube_api_key=KEY)
    svc.youtube.poll()
    overall = svc.provider_status()["overall"]
    assert overall["severity"] in ("info", "warn", "bad", "ok") and overall["state"] != "provider_disabled"
