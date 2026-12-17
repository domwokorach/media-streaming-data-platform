import pytest

from services.tv.client import NotFound, TVmazeClient, UpstreamError
from services.tv.ratelimit import UpstreamThrottle
from tests.tv_support import Transport, settings


def client(routes, **kw):
    sleeps = []
    c = TVmazeClient(settings(**kw), transport=Transport(routes), sleep=sleeps.append,
                     on_request=lambda r: sleeps.append(("req", r["status"])))
    return c, sleeps


def test_success_and_url_building():
    c, _ = client({"/schedule": [(200, [{"id": 1}])]})
    assert c.schedule("GB", "2026-07-01") == [{"id": 1}]
    assert "country=GB" in c.transport.calls[0] and "date=2026-07-01" in c.transport.calls[0]


def test_global_web_schedule_sends_empty_country():
    c, _ = client({"/schedule/web": [(200, [])]})
    c.web_schedule("")
    assert c.transport.calls[0].endswith("/schedule/web?country=")


def test_retries_429_honouring_retry_after_then_succeeds():
    c, sleeps = client({"/schedule": [(429, {}, {"Retry-After": "7"}), (200, [])]})
    assert c.schedule("GB") == []
    assert 7.0 in sleeps


def test_retries_5xx_with_exponential_backoff_then_fails():
    c, sleeps = client({"/schedule": [(503, {})]})
    with pytest.raises(UpstreamError) as err:
        c.schedule("GB")
    assert err.value.status == 503 and len(c.transport.calls) == 3  # 1 try + 2 retries
    delays = [s for s in sleeps if isinstance(s, float)]
    assert delays[0] < delays[1] and 1 <= delays[0] < 2 and 2 <= delays[1] < 3


def test_network_errors_are_retried():
    calls = {"n": 0}

    def flaky(url, timeout):
        calls["n"] += 1
        if calls["n"] < 3:
            raise TimeoutError("boom")
        return 200, {}, b"[]"
    c = TVmazeClient(settings(), transport=flaky, sleep=lambda s: None)
    assert c.schedule("GB") == [] and calls["n"] == 3


def test_404_not_retried_and_other_4xx_not_retried():
    c, _ = client({"/shows/9": [(404, {})], "/shows/8": [(400, {})]})
    with pytest.raises(NotFound):
        c.show(9)
    with pytest.raises(UpstreamError):
        c.show(8)
    assert len(c.transport.calls) == 2


def test_invalid_json_is_an_error():
    c, _ = client({"/schedule": [(200, b"<html>")]})
    with pytest.raises(UpstreamError):
        c.schedule("GB")


def test_requests_are_recorded_for_monitoring():
    c, sleeps = client({"/schedule": [(500, {}), (200, [])]})
    c.schedule("GB")
    assert [s for s in sleeps if isinstance(s, tuple)] == [("req", 500), ("req", 200)]


def test_upstream_throttle_blocks_when_window_full():
    now = {"t": 0.0}
    slept = []

    def sleep(d):
        slept.append(d)
        now["t"] += d
    th = UpstreamThrottle(2, 10.0, clock=lambda: now["t"], sleep=sleep)
    th.acquire()
    th.acquire()
    assert slept == []
    th.acquire()  # third call must wait for the window to clear
    assert slept and slept[0] == pytest.approx(10.0)
