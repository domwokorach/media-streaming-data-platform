"""Per-channel YouTube status: a failed or stale poll must never be presented as 'not live'."""
from datetime import timedelta

import pytest

from services.tv import youtube_live as yl
from tests.test_tv_youtube_providers import KEY, YouTube, build, live_two


def statuses(svc):
    return {c["key"]: c for c in svc.youtube.live()["channels"]}


@pytest.mark.parametrize("kwargs,expected", [
    (dict(enabled=False), "disabled"),
    (dict(has_key=False), "api_key_missing"),
    (dict(last_state=None), "pending"),
    (dict(last_state="rate_limit_exceeded"), "quota_exceeded"),
    (dict(last_state="authentication_failed"), "api_key_rejected"),
    (dict(last_state="api_key_rejected"), "api_key_rejected"),
    (dict(last_state="api_access_restricted"), "api_access_restricted"),
    (dict(last_state="connection_failed"), "connection_error"),
    (dict(verified=False), "unverified"),
    (dict(last_success_age=10_000), "stale"),
    (dict(live_viewers=[5, None]), "live"),
    (dict(live_viewers=[None]), "viewers_unavailable"),
    (dict(upcoming=1), "scheduled"),
    (dict(), "not_live"),
])
def test_channel_status_matrix(kwargs, expected):
    base = dict(enabled=True, has_key=True, verified=True, last_state="no_active_livestream", last_success_age=30,
                stale_after=300, live_viewers=[], upcoming=0)
    assert yl.channel_status(**{**base, **kwargs}) == expected


def test_failed_poll_is_never_not_live(tmp_path):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    assert statuses(svc)["itv-news"]["status"] == "not_live"
    svc.youtube.transport = YouTube(fail=(429, "quotaExceeded", "quota"))
    svc.youtube.poll(force=True)
    out = statuses(svc)
    assert {c["status"] for c in out.values()} == {"quota_exceeded"}
    assert all(c["stale"] for c in out.values())


def test_connection_failure_status(tmp_path):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    svc.youtube.transport = YouTube(fail=(None, None, None))
    svc.youtube.poll(force=True)
    assert statuses(svc)["bbc-news"]["status"] == "connection_error"


def test_old_success_is_stale_not_not_live(tmp_path):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    real = svc.youtube.clock
    svc.youtube.clock = lambda: real() + timedelta(hours=2)
    assert statuses(svc)["itv-news"]["status"] == "stale"


def test_missing_key_status_and_no_key_in_output(tmp_path):
    svc = build(tmp_path, YouTube(), youtube_api_key="")
    body = str(svc.youtube.live())
    assert {c["status"] for c in statuses(svc).values()} == {"api_key_missing"}
    assert KEY not in body


def test_thumbnail_host_allowlist():
    ok = {"thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/x/mqdefault.jpg"}}}
    bad = {"thumbnails": {"medium": {"url": "https://evil.example/x.jpg"}, "default": {"url": "http://i.ytimg.com/x.jpg"}}}
    assert yl.thumbnail_url(ok) == "https://i.ytimg.com/vi/x/mqdefault.jpg"
    assert yl.thumbnail_url(bad) is None


@pytest.mark.parametrize("fail,status", [((403, "forbidden", "Permission denied on the service.", "ACCESS_DENIED"), "api_access_restricted"),
                                         ((400, "badRequest", "API key not valid.", "API_KEY_INVALID"), "api_key_rejected")])
def test_auth_failures_are_never_not_live_and_expose_the_upstream_reason(tmp_path, fail, status):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    svc.youtube.transport = YouTube(fail=fail)
    svc.youtube.poll(force=True)
    out = svc.youtube.live()
    assert {c["status"] for c in out["channels"]} == {status}
    assert out["diagnostic"]["upstream_status"] == fail[0] and out["diagnostic"]["upstream_reason"] == fail[3]
    assert KEY not in str(out)


def test_failed_poll_keeps_last_known_viewers_with_their_observation_time(tmp_path):
    svc = build(tmp_path, live_two())
    svc.youtube.poll()
    fresh = next(c for c in svc.youtube.live()["channels"] if c["key"] == "bbc-news")
    st = fresh["streams"][0]
    assert st["is_current"] and st["observed_at"] and st["viewers"] is not None
    svc.youtube.transport = YouTube(fail=(403, "forbidden", "x", "ACCESS_DENIED"))
    svc.youtube.poll(force=True)
    bbc = next(c for c in svc.youtube.live()["channels"] if c["key"] == "bbc-news")
    assert bbc["streams"][0]["viewers"] == st["viewers"] and bbc["streams"][0]["observed_at"] == st["observed_at"]
    assert not bbc["streams"][0]["is_current"] and bbc["stale"] and "not current" in bbc["message"]
    assert bbc["last_successful_check"] == fresh["last_successful_check"] and bbc["last_checked"] >= bbc["last_successful_check"]


def test_concurrent_read_waits_for_the_running_poll_instead_of_showing_checking(tmp_path):
    """Cold serverless instance: request B arrives while request A's first poll is running. B must see A's result."""
    import threading
    gate, started = threading.Event(), threading.Event()
    inner = live_two()

    def slow(url, timeout):
        started.set()
        gate.wait(5)
        return inner(url, timeout)

    svc = build(tmp_path, slow)
    a = threading.Thread(target=svc.youtube.ensure_polled)
    a.start()
    assert started.wait(5)
    threading.Timer(0.3, gate.set).start()
    svc.youtube.ensure_polled(wait=5)                       # B: blocks until A finishes
    a.join(5)
    assert {c["status"] for c in svc.youtube.live()["channels"]} == {"live", "not_live"}


def test_unsettled_and_failed_states_are_not_edge_cacheable(tmp_path):
    from fastapi.testclient import TestClient

    from services.ingestion.main import create_app
    svc = build(tmp_path, YouTube(), dashboard_public=True)
    c = TestClient(create_app(object(), svc))
    svc.youtube.transport = YouTube(fail=(403, "forbidden", "x", "ACCESS_DENIED"))
    r = c.get("/api/youtube/live")
    assert r.headers["cache-control"] == "no-store" and {x["status"] for x in r.json()["channels"]} == {"api_access_restricted"}
    svc.youtube.transport = live_two()
    svc.youtube._last_attempt = 0
    r = c.get("/api/youtube/live")
    assert r.headers["cache-control"].startswith("public") and r.json()["diagnostic"]["state"] == "connected"


def test_provider_status_warms_tvmaze_and_youtube_on_a_cold_instance(tmp_path):
    """The header status must not report 'connecting' just because no data endpoint has run on this instance yet."""
    svc = build(tmp_path, YouTube(), tvmaze_enabled=False)
    assert svc.youtube.book.row("youtube-live") is None
    out = svc.provider_status()
    yt = next(p for p in out["providers"] if p["id"] == "youtube-live")
    assert yt["state"] == "no_active_livestream" and out["overall"]["state"] != "connecting"


def test_providers_route_is_not_edge_cacheable_while_connecting(tmp_path):
    from fastapi.testclient import TestClient

    from services.ingestion.main import create_app
    svc = build(tmp_path, YouTube(), dashboard_public=True, youtube_enabled=False, tvmaze_enabled=True, lazy_refresh=False)
    c = TestClient(create_app(object(), svc))
    r = c.get("/api/v1/providers")
    state = r.json()["overall"]["state"]
    assert (state in ("connecting", "synchronising")) == (r.headers["cache-control"] == "no-store")
