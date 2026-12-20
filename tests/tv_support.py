"""Shared fixtures: mocked TVmaze payloads and a scripted transport (no network in tests)."""
import json
from urllib.parse import urlparse

from services.tv.client import TVmazeClient
from services.tv.config import Settings
from services.tv.ratelimit import UpstreamThrottle
from services.tv.service import TVService
from services.tv.store import Store

SHOW_BBC = {"id": 1, "name": "Mock Drama", "url": "https://www.tvmaze.com/shows/1/mock-drama", "language": "English",
            "genres": ["Drama", "Crime"], "status": "Running", "runtime": None, "averageRuntime": 45,
            "premiered": "2020-01-01", "rating": {"average": 7.5}, "updated": 1_790_000_000,
            "network": {"id": 12, "name": "BBC One", "country": {"name": "United Kingdom", "code": "GB",
                                                                 "timezone": "Europe/London"}},
            "webChannel": None, "image": {"medium": "https://static.tvmaze.com/m.jpg",
                                          "original": "https://static.tvmaze.com/o.jpg"},
            "summary": "<p>A <b>gripping</b> drama &amp; more.</p>"}
SHOW_WEB = {"id": 2, "name": "Mock Stream", "genres": ["Comedy"], "status": "Ended", "language": "English",
            "rating": {"average": None}, "network": None, "image": None, "summary": None,
            "webChannel": {"id": 5, "name": "Mock Player", "country": {"name": "United Kingdom", "code": "GB"}}}


def episode(ep_id, show, airstamp="2026-07-01T19:00:00+00:00", **extra):
    return {"id": ep_id, "name": f"Episode {ep_id}", "season": 1, "number": ep_id, "airdate": "2026-07-01",
            "airtime": "20:00", "airstamp": airstamp, "runtime": 30, "url": f"https://www.tvmaze.com/episodes/{ep_id}",
            "image": None, "summary": "<p>Plot.</p>", "show": show, **extra}


TV_SCHEDULE = [episode(10, SHOW_BBC), episode(11, SHOW_BBC, "2026-07-02T19:00:00+00:00"), episode(10, SHOW_BBC)]
WEB_SCHEDULE = [{**episode(20, None), "show": None, "_embedded": {"show": SHOW_WEB}}]
BAD_ITEMS = [{"name": "no id"}, {"id": 99, "name": "no show"}, "garbage"]


class Transport:
    """Route by path; each route holds a list of (status, body[, headers]) consumed in order, last repeats."""

    def __init__(self, routes: dict):
        self.routes = {k: list(v) if isinstance(v, list) and v and isinstance(v[0], tuple) else [(200, v)]
                       for k, v in routes.items()}
        self.calls: list[str] = []

    def __call__(self, url, timeout):
        self.calls.append(url)
        parsed = urlparse(url)
        key = parsed.path + ("?country=" if "country=&" in url or url.endswith("country=") else "")
        steps = self.routes.get(key) or self.routes.get(parsed.path)
        if steps is None:
            return 404, {}, b"{}"
        step = steps.pop(0) if len(steps) > 1 else steps[0]
        status, body, *rest = step
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        return status, (rest[0] if rest else {}), raw


class VirtualClock:
    """Sleeping advances time instantly, so back-off and cooldown logic runs without real waiting or busy loops."""

    def __init__(self):
        self.t = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


def settings(**kw) -> Settings:
    base = {"db_path": ":memory:", "max_retries": 2, "lazy_refresh": False, "rate_limit_per_minute": 1000,
            "admin_api_key": "admin-key", "operator_api_key": "op-key", "cron_secret": "cron-key",
            "upstream_requests_per_10s": 1000, "ons_enabled": False}     # tests never reach the real ONS; opt in with a mocked transport
    return Settings(**{**base, **kw})


def make_service(tmp_path, routes=None, **kw) -> tuple[TVService, Transport]:
    st = settings(db_path=str(tmp_path / "tv.db"), **kw)
    transport = Transport(routes if routes is not None else {
        "/schedule": TV_SCHEDULE, "/schedule/web": WEB_SCHEDULE, "/updates/shows": {},
        "/shows/1": {**SHOW_BBC, "_embedded": {
            "episodes": [{"id": 10, "name": "E", "season": 1, "number": 1}],
            "cast": [{"person": {"id": 3, "name": "A Actor"}, "character": {"id": 4, "name": "Role"}}],
            "images": [{"id": 5, "type": "poster", "main": True, "resolutions": {"original": {"url": "https://static.tvmaze.com/p.jpg"}}}]}},
        "/search/shows": [{"score": 0.9, "show": SHOW_BBC}]})
    store = Store(st.db_path)
    clock = VirtualClock()
    client = TVmazeClient(st, transport=transport, sleep=clock.sleep, on_request=store.record_request,
                          throttle=UpstreamThrottle(st.upstream_requests_per_10s, 10.0, clock=clock.now, sleep=clock.sleep))
    return TVService(st, store, client, sink=None), transport
