"""Local/production parity: missing days are not zeros, comparisons are like-for-like, cold instances restore from the archive,
and TVmaze rate limiting is bounded."""
import json
from datetime import date, timedelta

import pytest

from services.tv import periods
from services.tv.analytics import Q
from services.tv.client import TVmazeClient, UpstreamError
from services.tv.ratelimit import UpstreamThrottle
from tests.tv_support import VirtualClock, make_service, settings


def _today() -> date:
    return periods.today_in("Europe/London")


def _mark(svc, start: date, days: int, kinds=("tv", "streaming"), country="GB"):
    for i in range(days):
        for k in kinds:
            svc.store.record_coverage(k, country, (start + timedelta(days=i)).isoformat(), "complete", items=0)


class FakeSink:
    def __init__(self, slices=None, fail=False):
        self.slices, self.fail, self.written, self.reads = slices or [], fail, [], 0

    def write(self, programmes, episodes):
        pass

    def write_schedule_slices(self, slices):
        self.written.extend(slices)
        return len(slices)

    def read_schedule_slices(self, date_from, date_to, timeout=25):
        self.reads += 1
        if self.fail:
            raise RuntimeError("boom")
        return [s for s in self.slices if date_from <= s["schedule_date"] <= date_to]


def test_unfetched_days_are_unknown_not_zero(tmp_path):
    svc, _ = make_service(tmp_path)
    t = _today()
    _mark(svc, t - timedelta(days=2), 2)                      # fetched, genuinely empty
    rng = periods.Range(t - timedelta(days=4), t - timedelta(days=1))
    res = svc.analytics.series(Q(start=rng.start, end=rng.end, preset="custom"))["data"]
    by = {p["bucket"]: p for p in res["points"]}
    assert by[(t - timedelta(days=2)).isoformat()]["broadcasts"] == 0          # genuine zero
    assert by[(t - timedelta(days=2)).isoformat()]["coverage"] == "complete"
    assert by[(t - timedelta(days=4)).isoformat()]["broadcasts"] is None       # never fetched
    assert by[(t - timedelta(days=4)).isoformat()]["coverage"] == "missing"
    assert res["coverage"]["missing_days"] == 2 and res["coverage"]["complete"] is False


def test_comparison_needs_complete_history_on_both_sides(tmp_path):
    svc, _ = make_service(tmp_path)
    t = _today()
    cur = periods.Range(t - timedelta(days=6), t)
    prev = periods.previous(cur)
    _mark(svc, cur.start, 7)
    frame = svc.analytics.comparison_frame(cur, prev)
    assert frame["available"] is False and "previous period" in frame["reason"]
    _mark(svc, prev.start, 7)
    frame = svc.analytics.comparison_frame(cur, prev)
    assert frame["available"] is True and frame["basis"] == "full"


def test_month_in_progress_compares_the_elapsed_days_only(tmp_path):
    svc, _ = make_service(tmp_path)
    t = _today()
    rng = periods.Range(t.replace(day=1), periods.month_end(t.year, t.month))
    prev = periods.previous(rng)
    elapsed = (t - rng.start).days + 1
    _mark(svc, rng.start, elapsed)
    _mark(svc, prev.start, elapsed)
    frame = svc.analytics.comparison_frame(rng, prev)
    assert frame["available"] is True
    assert frame["days"] == elapsed and frame["current_range"]["end_date"] == t.isoformat()
    assert frame["previous_range"]["days"] == elapsed
    assert frame["basis"] == ("full" if elapsed == rng.days else "elapsed")


def test_future_days_are_pending_not_missing(tmp_path):
    svc, _ = make_service(tmp_path)
    t = _today()
    st = svc.analytics.states(periods.Range(t + timedelta(days=40), t + timedelta(days=41)))
    assert set(st.values()) == {"pending"}


def test_pipeline_archives_fetched_slices_when_writes_enabled(tmp_path):
    sink = FakeSink()
    svc, _ = make_service(tmp_path, archive_writes=True)
    svc.pipeline.archive = sink
    d = (_today() - timedelta(days=3)).isoformat()
    assert svc.refresh("api", "backfill", [d])["status"] == "success"
    assert {(s["kind"], s["schedule_date"]) for s in sink.written} == {("tv", d), ("streaming", d)}
    payload = json.loads(sink.written[0]["payload"])
    assert set(payload) == {"programmes", "episodes"}


def test_pipeline_never_archives_by_default(tmp_path):
    sink = FakeSink()
    svc, _ = make_service(tmp_path)          # archive_writes defaults to off: local development never writes to production storage
    svc.pipeline.archive = sink
    svc.refresh("api", "backfill", [(_today() - timedelta(days=3)).isoformat()])
    assert sink.written == []


def test_cold_instance_restores_slices_from_the_archive(tmp_path):
    src, _ = make_service(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path, archive_writes=True)
    sink = FakeSink()
    src.pipeline.archive = sink
    d = (_today() - timedelta(days=3)).isoformat()
    src.refresh("api", "backfill", [d])
    cold_dir = tmp_path / "cold"
    cold_dir.mkdir()
    cold, transport = make_service(cold_dir)
    cold.pipeline.archive = FakeSink(sink.written)
    assert cold.store.day_states(d, d)[d] == "missing"
    res = cold.hydrate_range(d, d)
    assert res["status"] == "restored" and res["restored_slices"] == 2
    assert cold.store.day_states(d, d)[d] == "complete"
    assert transport.calls == []             # nothing was requested from TVmaze
    again = cold.hydrate_range(d, d)
    assert again["status"] == "complete"


def test_archive_failure_is_remembered_and_not_retried_every_view(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.pipeline.archive = FakeSink(fail=True)
    d = (_today() - timedelta(days=3)).isoformat()
    assert svc.hydrate_range(d, d)["status"] == "failed"
    assert svc.hydrate_range(d, d)["status"] == "skipped"
    assert svc.pipeline.archive.reads == 1


def test_rate_limit_stops_the_run_and_leaves_days_missing_not_failed(tmp_path):
    routes = {"/schedule": [(429, {}, {"Retry-After": "1"})], "/schedule/web": [(429, {}, {"Retry-After": "1"})]}
    svc, transport = make_service(tmp_path, routes=routes, max_retries=1)
    dates = [(_today() - timedelta(days=i)).isoformat() for i in range(1, 4)]
    run = svc.refresh("api", "backfill", dates)
    assert run["status"] == "failed"
    assert len(transport.calls) == 2          # one slice, two attempts; the remaining five slices were not requested
    states = svc.store.day_states(min(dates), max(dates))
    assert set(states.values()) <= {"missing"}


def test_retry_after_is_capped_and_total_wait_is_bounded():
    clock = VirtualClock()
    cfg = settings(max_retries=5, max_backoff_seconds=10, max_wait_seconds=25)
    calls = []

    def transport(url, timeout):
        calls.append(url)
        return 429, {"Retry-After": "600"}, b"{}"
    client = TVmazeClient(cfg, transport=transport, sleep=clock.sleep,
                          throttle=UpstreamThrottle(1000, 10.0, clock=clock.now, sleep=clock.sleep))
    with pytest.raises(UpstreamError) as e:
        client.get("/schedule")
    assert e.value.status == 429
    assert max(clock.slept) <= 10 and clock.t <= 25 + 1 and len(calls) <= 3


def test_throttle_cooldown_blocks_every_caller():
    clock = VirtualClock()
    t = UpstreamThrottle(10, 10.0, clock=clock.now, sleep=clock.sleep)
    t.cooldown(7)
    assert t.acquire() == pytest.approx(7)


# ---- provider status -----------------------------------------------------------------------------------------
def _provider(svc, pid):
    return next(p for p in svc.provider_status()["providers"] if p["id"] == pid)


def test_tvmaze_provider_reports_rate_limiting_and_schedule_coverage(tmp_path):
    routes = {"/schedule": [(429, {}, {"Retry-After": "1"})], "/schedule/web": [(429, {}, {"Retry-After": "1"})]}
    svc, _ = make_service(tmp_path, routes=routes, max_retries=1)
    svc.refresh("api", "backfill", [(_today() - timedelta(days=2)).isoformat()])
    p = _provider(svc, "tvmaze")
    assert p["state"] == "rate_limit_exceeded" and p["details"]["rate_limited_recently"] >= 1
    assert p["last_success_at"] is None            # a failed run never fabricates a "last synchronised" time


def test_tvmaze_last_success_is_the_real_run_time(tmp_path):
    svc, _ = make_service(tmp_path)
    svc.refresh("api", "backfill", [(_today() - timedelta(days=2)).isoformat()])
    p = _provider(svc, "tvmaze")
    assert p["state"] == "connected" and p["last_success_at"] == svc.store.last_success()["finished_at"]
    assert p["details"]["schedule_days_fetched"] == 2
