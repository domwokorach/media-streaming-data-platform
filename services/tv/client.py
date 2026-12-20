"""TVmaze HTTP client: throttled, retried with exponential backoff, instrumented.

The transport is injectable so tests run deterministically against mocked responses.
"""
import json
import logging
import random
import time
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import Settings
from .logging_setup import log
from .ratelimit import UpstreamThrottle
from .validate import endpoint_template

logger = logging.getLogger("tv.client")
USER_AGENT = "media-streaming-data-platform/0.2 (+https://github.com/domwokorach/media-streaming-data-platform)"

# transport(url, timeout) -> (status, headers, body)
Transport = Callable[[str, float], tuple[int, dict, bytes]]


class UpstreamError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class NotFound(UpstreamError):
    pass


class _SameHostHttps(HTTPRedirectHandler):
    """TVmaze answers /lookup/shows with a 301 to /shows/:id. Follow redirects only to https on the same host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlparse(req.full_url), urlparse(newurl)
        if new.scheme != "https" or new.hostname != old.hostname:
            raise HTTPError(req.full_url, code, "refusing cross-host or non-HTTPS redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = build_opener(_SameHostHttps)
MAX_BODY_BYTES = 40_000_000     # /schedule/full is ~2 MB today; anything an order of magnitude larger is refused


def urllib_transport(url: str, timeout: float) -> tuple[int, dict, bytes]:
    if not url.startswith("https://"):
        raise OSError("refusing non-HTTPS upstream URL")  # also rules out file:// and custom schemes
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with _opener.open(request, timeout=timeout) as response:  # noqa: S310  # nosec B310 - https enforced above
            body = response.read(MAX_BODY_BYTES + 1)
            if len(body) > MAX_BODY_BYTES:
                raise OSError("upstream response too large")
            return response.status, dict(response.headers), body
    except HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read() or b""


class TVmazeClient:
    def __init__(self, settings: Settings, transport: Transport = urllib_transport,
                 sleep: Callable[[float], None] = time.sleep, throttle: UpstreamThrottle | None = None,
                 on_request: Callable[[dict], None] | None = None):
        self.settings = settings
        self.transport = transport
        self.sleep = sleep
        self.throttle = throttle or UpstreamThrottle(settings.upstream_requests_per_10s, 10.0, sleep=sleep)
        self.on_request = on_request or (lambda record: None)

    # -- core ---------------------------------------------------------------------------
    def get(self, path: str, **params) -> object:
        query = {k: v for k, v in params.items() if v is not None}
        url = f"{self.settings.tvmaze_url}{path}" + (f"?{urlencode(query, doseq=True)}" if query else "")
        attempts = self.settings.max_retries + 1
        last: Exception | None = None
        slept = 0.0
        for attempt in range(attempts):
            self.throttle.acquire()
            started = time.monotonic()
            status, headers, body, error = None, {}, b"", None
            try:
                status, headers, body = self.transport(url, self.settings.request_timeout)
            except (URLError, OSError, TimeoutError) as exc:
                error = type(exc).__name__
            latency = (time.monotonic() - started) * 1000
            self.on_request({"endpoint": endpoint_template(path), "status": status, "latency_ms": round(latency, 1),
                             "ok": status is not None and 200 <= status < 300, "error": error})
            if status is not None and 200 <= status < 300:
                try:
                    return json.loads(body)
                except ValueError:
                    raise UpstreamError(f"invalid JSON from {path}", status) from None
            if status == 404:
                raise NotFound(f"{path} not found", 404)
            retryable = status is None or status == 429 or status >= 500
            last = UpstreamError(f"{path} failed: {status or error}", status)
            if not retryable:
                raise last
            if attempt + 1 < attempts:
                delay = self._backoff(attempt, headers.get("Retry-After") or headers.get("retry-after"),
                                      self.settings.max_backoff_seconds)
                if slept + delay > self.settings.max_wait_seconds:
                    break           # bounded: a serverless request must not sleep through its own timeout
                if status == 429:
                    self.throttle.cooldown(delay)   # every concurrent caller backs off, not just this one
                slept += delay
                log(logger, logging.WARNING, "upstream_retry", endpoint=path, status=status,
                    attempt=attempt + 1, delay_s=round(delay, 2))
                self.sleep(delay)
        raise last or UpstreamError(f"{path} failed")

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None, ceiling: float = 30.0) -> float:
        if retry_after:
            try:
                return max(0.0, min(float(retry_after), ceiling))
            except ValueError:
                pass
        return min(2 ** attempt, ceiling) + random.uniform(0, 0.25)  # noqa: S311 - jitter, not security

    # -- endpoints ----------------------------------------------------------------------
    def schedule(self, country: str, date: str | None = None) -> object:
        return self.get("/schedule", country=country, date=date)

    def web_schedule(self, country: str | None, date: str | None = None) -> object:
        # country="" requests the global streaming schedule.
        return self.get("/schedule/web", country=country if country is not None else "", date=date)

    def search_shows(self, q: str) -> object:
        return self.get("/search/shows", q=q)

    def show(self, show_id: int) -> object:
        return self.get(f"/shows/{int(show_id)}")

    def episodes(self, show_id: int) -> object:
        return self.get(f"/shows/{int(show_id)}/episodes")

    def cast(self, show_id: int) -> object:
        return self.get(f"/shows/{int(show_id)}/cast")

    def images(self, show_id: int) -> object:
        return self.get(f"/shows/{int(show_id)}/images")

    def updates(self, since: str = "day") -> object:
        return self.get("/updates/shows", since=since)
