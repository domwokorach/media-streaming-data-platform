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
    (dict(last_state="authentication_failed"), "api_error"),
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
