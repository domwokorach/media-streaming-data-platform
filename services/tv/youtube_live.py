"""Concurrent livestream viewers from the official UK news channels on YouTube (YouTube Data API v3).

These are *platform-reported* viewers of individual YouTube streams. They are NOT UK television audience measurement,
are never added to or compared with BARB figures, and are stored and served separately from audience observations.

Quota design (default allowance 10,000 units/day; costs: channels/playlistItems/videos = 1, search = 100):
  * every poll (60 s):            one videos.list call for all tracked streams            ~1,440 units/day
  * discovery (5 min, per channel): playlistItems on the uploads playlist (new streams)     ~1,440 units/day
  * search (3 h, per channel):     search.list eventType=live, finds long-running 24/7 streams ~4,000 units/day
Polling pauses at 90 % of the configured quota and resumes after the quota resets (midnight Pacific time).
The API key is sent only from the server, is never logged and never appears in any response.
"""
import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from . import platform
from .client import USER_AGENT
from .logging_setup import log
from .timeutil import iso, utcnow, zone

logger = logging.getLogger("tv.youtube")
API = "https://www.googleapis.com/youtube/v3"
PACIFIC = ZoneInfo("America/Los_Angeles")          # Google resets the daily quota at midnight Pacific time
COST = {"channels": 1, "playlistItems": 1, "videos": 1, "search": 100}
QUOTA_CEILING = 0.90                                # stop polling at 90 % so manual calls keep headroom
EXPECTED_COUNTRY = "GB"
MAX_TRACKED_PER_CHANNEL = 12

# Official channels, resolved by handle and verified (country must be GB) before any figure is shown.
CHANNELS = (
    {"key": "bbc-news", "name": "BBC News", "handle": "@BBCNews", "domain": "bbc.co.uk"},
    {"key": "itv-news", "name": "ITV News", "handle": "@itvnews", "domain": "itv.com"},
    {"key": "channel-4-news", "name": "Channel 4 News", "handle": "@Channel4News", "domain": "channel4.com"},
    {"key": "5-news", "name": "5 News", "handle": "@5NewsUK", "domain": "channel5.com"},   # @5News is a US local station
    {"key": "sky-news", "name": "Sky News", "handle": "@SkyNews", "domain": "sky.com"},
)
NOTE = ("Platform-reported concurrent viewers of individual YouTube livestreams. Not UK television audience measurement "
        "and not comparable with BARB figures.")


class YouTubeError(Exception):
    """kind: auth | rate | connection | notfound | bad. Messages never contain the URL or the API key."""

    def __init__(self, kind: str, message: str, status: int | None = None, reason: str | None = None):
        super().__init__(message)
        self.kind, self.status, self.reason = kind, status, reason


def classify(status: int | None, body: bytes) -> YouTubeError:
    reason, message = None, ""
    try:
        err = json.loads(body or b"{}").get("error", {})
        reason = (err.get("errors") or [{}])[0].get("reason")
        message = str(err.get("message") or "")[:160]
    except (ValueError, AttributeError, IndexError):
        pass
    if status is None:
        return YouTubeError("connection", "Could not reach the YouTube API")
    if status == 429 or reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"):
        return YouTubeError("rate", "YouTube API quota or rate limit reached", status, reason)
    if status >= 500:
        return YouTubeError("connection", f"YouTube API returned {status}", status, reason)
    if status == 401 or reason in ("keyInvalid", "keyExpired", "forbidden", "accessNotConfigured", "ipRefererBlocked",
                                   "apiKeyNotValid", "API_KEY_INVALID") or "API key" in message:
        why = {"accessNotConfigured": "the YouTube Data API v3 is not enabled for this key's Google Cloud project",
               "ipRefererBlocked": "the key's restrictions block requests from this server",
               "keyExpired": "the API key has expired"}.get(reason or "", "the API key was rejected")
        return YouTubeError("auth", f"Authentication failed: {why}", status, reason)
    if status == 404:
        return YouTubeError("notfound", "Resource not found", status, reason)
    return YouTubeError("bad", f"YouTube API rejected the request ({status}{', ' + reason if reason else ''})", status, reason)


def default_transport(url: str, timeout: float) -> tuple[int, dict, bytes]:
    from urllib.error import HTTPError
    if not url.startswith("https://"):
        raise OSError("refusing non-HTTPS upstream URL")
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})  # noqa: S310
    try:
        with urlopen(request, timeout=timeout) as r:  # noqa: S310  # nosec B310 - https enforced above
            return r.status, dict(r.headers), r.read()
    except HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read() or b""


class YouTubeClient:
    def __init__(self, api_key: str, transport=default_transport, timeout: float = 15, retries: int = 2, sleep=time.sleep):
        self._key = api_key                         # kept private; never logged or returned
        self.transport, self.timeout, self.retries, self.sleep = transport, timeout, retries, sleep
        self.spent = 0

    def get(self, resource: str, **params) -> dict:
        url = f"{API}/{resource}?{urlencode({**params, 'key': self._key})}"
        for attempt in range(self.retries + 1):
            try:
                status, _, body = self.transport(url, self.timeout)
            except (OSError, TimeoutError):
                status, body = None, b""
            self.spent += COST.get(resource, 1)
            if status is not None and 200 <= status < 300:
                try:
                    return json.loads(body)
                except ValueError:
                    raise YouTubeError("bad", "Invalid JSON from the YouTube API", status) from None
            err = classify(status, body)
            if err.kind == "connection" and attempt < self.retries:
                delay = min(2 ** attempt, 8)
                log(logger, logging.WARNING, "youtube_retry", endpoint=resource, status=status, attempt=attempt + 1, delay_s=delay)
                self.sleep(delay)
                continue
            raise err
        raise YouTubeError("connection", "Could not reach the YouTube API")


def pacific_day(now: datetime) -> str:
    return now.astimezone(PACIFIC).date().isoformat()


def next_quota_reset(now: datetime) -> datetime:
    p = now.astimezone(PACIFIC)
    return (p.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc)


class YouTubeLive:
    def __init__(self, settings, ext, book, transport=default_transport, sleep=time.sleep, clock=utcnow):
        self.settings, self.ext, self.book = settings, ext, book
        self.transport, self.sleep, self.clock = transport, sleep, clock
        self._lock = threading.Lock()
        self._last_attempt = 0.0
        self.pid = "youtube-live"

    # -- quota --------------------------------------------------------------------------------
    def quota_used(self, now: datetime | None = None) -> int:
        rows = self.ext._run("SELECT units FROM youtube_quota WHERE day=?", (pacific_day(now or self.clock()),))
        return rows[0]["units"] if rows else 0

    def _spend(self, units: int, now: datetime) -> None:
        if units:
            self.ext._run("INSERT INTO youtube_quota (day, units) VALUES (?, ?) ON CONFLICT(day) DO UPDATE SET units = units + ?",
                          (pacific_day(now), units, units), write=True)

    def _budget_left(self, now: datetime) -> int:
        return int(self.settings.youtube_daily_quota * QUOTA_CEILING) - self.quota_used(now)

    # -- channels -----------------------------------------------------------------------------
    def _channels(self) -> list[dict]:
        have = {r["key"]: r for r in self.ext._run("SELECT * FROM youtube_channels")}
        return [{**c, **(have.get(c["key"]) or {})} for c in CHANNELS]

    def _resolve(self, client: YouTubeClient, c: dict) -> None:
        data = client.get("channels", part="snippet,contentDetails", forHandle=c["handle"])
        items = data.get("items") or []
        now = iso(self.clock())
        if not items:
            self.ext._run("INSERT OR REPLACE INTO youtube_channels (key, handle, verified, note, resolved_at) VALUES (?,?,0,?,?)",
                          (c["key"], c["handle"], f"Handle {c['handle']} did not resolve to a channel", now), write=True)
            return
        it = items[0]
        country = it["snippet"].get("country")
        verified = int(country == EXPECTED_COUNTRY)
        note = None if verified else f"Channel country is {country or 'not published'}, expected {EXPECTED_COUNTRY}; not treated as the official UK channel"
        self.ext._run(
            "INSERT OR REPLACE INTO youtube_channels (key, handle, channel_id, title, country, uploads_playlist, verified, note, resolved_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (c["key"], c["handle"], it["id"], it["snippet"].get("title"), country,
             it["contentDetails"]["relatedPlaylists"]["uploads"], verified, note, now), write=True)

    # -- discovery + polling ------------------------------------------------------------------
    def _due(self, ts: str | None, seconds: int, now: datetime) -> bool:
        if not ts:
            return True
        return (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() >= seconds

    def _discover(self, client: YouTubeClient, c: dict, now: datetime) -> list[str]:
        ids: list[str] = []
        stamp = iso(now)
        if self._due(c.get("last_discovery_at"), self.settings.youtube_discovery_seconds, now) and self._budget_left(now) > 2:
            data = client.get("playlistItems", part="contentDetails", playlistId=c["uploads_playlist"], maxResults=25)
            ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
            self.ext._run("UPDATE youtube_channels SET last_discovery_at=? WHERE key=?", (stamp, c["key"]), write=True)
        if (self.settings.youtube_search_enabled and self._budget_left(now) > 150
                and self._due(c.get("last_search_at"), self.settings.youtube_search_seconds, now)):
            data = client.get("search", part="snippet", channelId=c["channel_id"], eventType="live", type="video", maxResults=10)
            ids += [i["id"]["videoId"] for i in data.get("items", []) if i.get("id", {}).get("videoId")]
            self.ext._run("UPDATE youtube_channels SET last_search_at=? WHERE key=?", (stamp, c["key"]), write=True)
        return ids

    def poll(self, force: bool = False) -> dict:
        s = self.settings
        if not s.youtube_enabled:
            self.book.report(self.pid, "provider_disabled", "YouTube is switched off (YOUTUBE_ENABLED=false).", ok=False)
            return {"status": "disabled"}
        if not s.youtube_api_key:
            self.book.report(self.pid, "api_key_required",
                             "Set YOUTUBE_API_KEY (server-side secret) to load livestream viewers. Never place it in the browser.", ok=False)
            return {"status": "api_key_required"}
        if not self._lock.acquire(blocking=False):
            return {"status": "already_running"}
        self.book.syncing(self.pid, True)
        self._last_attempt = time.monotonic()
        now = self.clock()
        client = YouTubeClient(s.youtube_api_key, self.transport, sleep=self.sleep)
        try:
            blocked = self.ext.store.get_meta("youtube_blocked_until")
            if blocked and now < datetime.fromisoformat(blocked.replace("Z", "+00:00")) and not force:
                return self._rate_state(now, f"YouTube reported its quota is used up; polling resumes {self._reset_text(now)}.")
            if self._budget_left(now) <= 0:
                return self._rate_state(now, f"Local quota guard: {self.quota_used(now):,} of {s.youtube_daily_quota:,} daily units used; "
                                             f"polling paused until {self._reset_text(now)}.")
            self.ext.store.set_meta("youtube_blocked_until", "")
            channels = self._channels()
            for c in channels:
                if not c.get("channel_id") or (not c.get("verified") and self._due(c.get("resolved_at"), 86400, now)):
                    self._resolve(client, c)
            channels = self._channels()
            tracked = {r["video_id"]: r for r in self.ext._run("SELECT * FROM youtube_streams")}
            candidates = set(tracked)
            for c in channels:
                if c.get("verified"):
                    candidates.update(self._discover(client, c, now))
            live_by_channel = self._poll_videos(client, sorted(candidates), tracked, {c["key"]: c for c in channels}, now)
            self._rollup(live_by_channel, now)
            self._prune(now)
            self._spend(client.spent, now)
            client.spent = 0
            n_live = sum(len(vs) for vs in live_by_channel.values())
            verified = [c for c in channels if c.get("verified")]
            published = self.ext._run("SELECT MAX(started_at) AS t FROM youtube_streams WHERE state='live'")[0]["t"]
            details = {"channels_verified": len(verified), "channels_total": len(channels), "live_streams": n_live,
                       "quota_used": self.quota_used(now)}
            if not verified:
                self.book.report(self.pid, "connection_failed",
                                 "None of the configured YouTube channels could be verified as the official UK channel.", ok=False, details=details)
                return {"status": "unverified", **details}
            if n_live:
                self.book.report(self.pid, "connected", f"{n_live} live stream{'s' if n_live != 1 else ''} across "
                                 f"{sum(1 for vs in live_by_channel.values() if vs)} of {len(verified)} channels.", ok=True,
                                 published_at=published, details=details)
                return {"status": "success", **details}
            self.book.report(self.pid, "no_active_livestream", f"None of the {len(verified)} verified channels is broadcasting live right now. "
                             "Checking again automatically.", ok=True, details=details)
            return {"status": "no_active_livestream", **details}
        except YouTubeError as exc:
            self._spend(client.spent, now)
            return self._error_state(exc, now)
        except Exception as exc:  # unexpected: record it so the dashboard shows a real state, then re-raise to logs
            log(logger, logging.ERROR, "youtube_poll_unexpected", error=type(exc).__name__)
            self.book.report(self.pid, "connection_failed", f"Unexpected error while polling YouTube ({type(exc).__name__}). Showing the last data.", ok=False)
            return {"status": "error", "error": type(exc).__name__}
        finally:
            self.book.syncing(self.pid, False)
            self._lock.release()

    def _reset_text(self, now: datetime) -> str:
        t = next_quota_reset(now).astimezone(zone(self.settings.timezone))
        return f"{t:%H:%M} London time (quota resets at midnight Pacific)"

    def _rate_state(self, now: datetime, message: str) -> dict:
        self.ext.store.set_meta("youtube_blocked_until", iso(next_quota_reset(now)))
        self.book.report(self.pid, "rate_limit_exceeded", message, ok=False)
        return {"status": "rate_limit_exceeded", "message": message}

    def _error_state(self, exc: YouTubeError, now: datetime) -> dict:
        log(logger, logging.WARNING, "youtube_poll_failed", kind=exc.kind, status=exc.status, reason=exc.reason)
        if exc.kind == "rate":
            return self._rate_state(now, f"YouTube API quota reached; polling resumes {self._reset_text(now)}. Showing the last data.")
        state = {"auth": "authentication_failed", "connection": "connection_failed"}.get(exc.kind, "connection_failed")
        self.book.report(self.pid, state, f"{exc} Showing the last data." if exc.kind != "auth" else f"{exc}. Check YOUTUBE_API_KEY and its restrictions.", ok=False)
        return {"status": state, "message": str(exc)}

    def _poll_videos(self, client, ids, tracked, chan_by_key, now) -> dict[str, list[dict]]:
        stamp = iso(now)
        live: dict[str, list[dict]] = {}
        by_video_channel = {vid: r["channel_key"] for vid, r in tracked.items()}
        seen: set[str] = set()
        for i in range(0, len(ids), 50):
            batch = ids[i:i + 50]
            data = client.get("videos", part="snippet,liveStreamingDetails", id=",".join(batch))
            for it in data.get("items", []):
                vid, sn = it["id"], it.get("snippet", {})
                seen.add(vid)
                key = next((k for k, c in chan_by_key.items() if c.get("channel_id") == sn.get("channelId")), None)
                if key is None:
                    continue                                    # not one of our verified channels
                state = sn.get("liveBroadcastContent")
                det = it.get("liveStreamingDetails", {})
                if state == "live":
                    cv = det.get("concurrentViewers")
                    viewers = int(cv) if isinstance(cv, str) and cv.isdigit() else None
                    live.setdefault(key, []).append({"video_id": vid, "title": sn.get("title", "")[:200], "viewers": viewers,
                                                     "started_at": det.get("actualStartTime")})
                    self._upsert_stream(vid, key, sn.get("title"), "live", viewers, det.get("actualStartTime"), None, stamp)
                elif state == "upcoming" and sum(1 for v, k in by_video_channel.items() if k == key) < MAX_TRACKED_PER_CHANNEL:
                    self._upsert_stream(vid, key, sn.get("title"), "upcoming", None, None, det.get("scheduledStartTime"), stamp)
                else:
                    self.ext._run("DELETE FROM youtube_streams WHERE video_id=?", (vid,), write=True)   # ended
        for vid in set(tracked) - seen:
            self.ext._run("DELETE FROM youtube_streams WHERE video_id=?", (vid,), write=True)           # removed / private
        return live

    def _upsert_stream(self, vid, key, title, state, viewers, started, scheduled, stamp) -> None:
        self.ext._run(
            "INSERT INTO youtube_streams (video_id, channel_key, title, state, viewers, started_at, scheduled_at, discovered_at, polled_at) "
            "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(video_id) DO UPDATE SET title=excluded.title, state=excluded.state, "
            "viewers=excluded.viewers, started_at=COALESCE(excluded.started_at, youtube_streams.started_at), "
            "scheduled_at=excluded.scheduled_at, polled_at=excluded.polled_at",
            (vid, key, (title or "")[:200], state, viewers, started, scheduled, stamp, stamp), write=True)

    def _rollup(self, live: dict[str, list[dict]], now: datetime) -> None:
        stamp, day = iso(now), now.astimezone(zone(self.settings.timezone)).date().isoformat()
        for key, streams in live.items():
            for st in streams:
                self.ext._run("INSERT OR REPLACE INTO youtube_live_samples (sampled_at, channel_key, video_id, viewers, title) VALUES (?,?,?,?,?)",
                              (stamp, key, st["video_id"], st["viewers"], st["title"]), write=True)
            counts = [st["viewers"] for st in streams if st["viewers"] is not None]
            if not counts:
                continue                                        # viewer counts hidden by the broadcaster: nothing to aggregate
            total = sum(counts)
            self.ext._run(
                "INSERT INTO youtube_live_daily (day, channel_key, peak_total, sum_total, samples, peak_at) VALUES (?,?,?,?,1,?) "
                "ON CONFLICT(day, channel_key) DO UPDATE SET sum_total = sum_total + excluded.sum_total, samples = samples + 1, "
                "peak_at = CASE WHEN excluded.peak_total > peak_total THEN excluded.peak_at ELSE peak_at END, "
                "peak_total = MAX(peak_total, excluded.peak_total)", (day, key, total, total, stamp), write=True)

    def _prune(self, now: datetime) -> None:
        last = self.ext.store.get_meta("youtube_pruned_on")
        if last == now.date().isoformat():
            return
        cutoff = iso(now - timedelta(days=self.settings.history_retention_days))
        self.ext._run("DELETE FROM youtube_live_samples WHERE sampled_at < ?", (cutoff,), write=True)
        self.ext.store.set_meta("youtube_pruned_on", now.date().isoformat())

    # -- lazy polling (serverless) --------------------------------------------------------------
    def ensure_polled(self) -> None:
        """Poll on read when no background thread is running (Vercel). Rate-limited to one poll per interval."""
        s = self.settings
        if not (s.youtube_enabled and s.youtube_api_key) or s.youtube_poll_background:
            return
        if time.monotonic() - self._last_attempt < s.youtube_poll_seconds and self._last_attempt:
            return
        self.poll()

    # -- reads ---------------------------------------------------------------------------------
    def live(self) -> dict:
        s, now = self.settings, self.clock()
        rows = self.ext._run("SELECT * FROM youtube_streams WHERE state='live' ORDER BY viewers DESC")
        by_chan: dict[str, list[dict]] = {}
        for r in rows:
            by_chan.setdefault(r["channel_key"], []).append(r)
        polled = max((r["polled_at"] for r in self.ext._run("SELECT polled_at FROM youtube_streams")), default=None)
        row = self.book.row(self.pid)
        ever_polled = bool(row and row["last_success_at"])           # "no livestream" is only true once a poll has succeeded
        out = []
        for c in self._channels():
            streams = by_chan.get(c["key"], [])
            hidden = [st for st in streams if st["viewers"] is None]
            counted = [st["viewers"] for st in streams if st["viewers"] is not None]
            if not s.youtube_enabled:
                state, msg = "provider_disabled", "YouTube is switched off."
            elif not s.youtube_api_key:
                state, msg = "api_key_required", "YOUTUBE_API_KEY is not set."
            elif not ever_polled:
                state, msg = ("synchronising", "Polling YouTube for the first time.") if self.book.is_syncing(self.pid) else ("connecting", "Waiting for the first YouTube poll.")
            elif not c.get("channel_id") or not c.get("verified"):
                state, msg = "connection_failed", c.get("note") or "Channel identity could not be verified."
            elif streams:
                state, msg = "connected", (f"{len(streams)} live stream{'s' if len(streams) != 1 else ''}"
                                           + (f"; viewer count hidden on {len(hidden)}" if hidden else ""))
            else:
                state, msg = "no_active_livestream", "No livestream is broadcasting right now."
            logo = platform.logo(s, c["domain"])
            out.append({"key": c["key"], "name": c["name"], "handle": c["handle"], "domain": c["domain"], "logo": logo,
                        "channel_id": c.get("channel_id"), "verified": bool(c.get("verified")),
                        "url": f"https://www.youtube.com/channel/{c['channel_id']}" if c.get("channel_id") else None,
                        "state": state, "message": msg,
                        "total_viewers": sum(counted) if counted else None, "stream_count": len(streams),
                        "streams": [{"video_id": st["video_id"], "title": st["title"], "viewers": st["viewers"], "started_at": st["started_at"],
                                     "url": f"https://www.youtube.com/watch?v={st['video_id']}"} for st in streams]})
        used = self.quota_used(now)
        return {"source": "YouTube Data API v3", "classification": "Platform-reported livestream viewers",
                "measurement_type": "Concurrent viewers of individual YouTube livestreams (platform-reported)",
                "refresh_frequency": f"Server polls every {s.youtube_poll_seconds}s; dashboard refreshes every 30s",
                "not_audience_note": NOTE, "polled_at": polled, "channels": out,
                "quota": {"used": used, "limit": s.youtube_daily_quota, "guard_at": int(s.youtube_daily_quota * QUOTA_CEILING),
                          "resets_at": iso(next_quota_reset(now)), "unit": "API quota units (Pacific-day)"},
                "attribution": "Livestream data via YouTube API Services (https://www.youtube.com/t/terms; https://policies.google.com/privacy)."}

    def history(self, granularity: str = "day", start: str | None = None, end: str | None = None, channel: str | None = None) -> dict:
        from datetime import date as _date
        rows = self.ext._run("SELECT * FROM youtube_live_daily WHERE (? IS NULL OR day >= ?) AND (? IS NULL OR day <= ?) "
                             "AND (? IS NULL OR channel_key = ?) ORDER BY day", (start, start, end, end, channel, channel))

        def bucket(day: str) -> str:
            d = _date.fromisoformat(day)
            if granularity == "week":
                return (d - timedelta(days=d.weekday())).isoformat()
            if granularity == "month":
                return d.strftime("%Y-%m")
            if granularity == "quarter":
                return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
            if granularity == "year":
                return str(d.year)
            return day

        agg: dict[tuple[str, str], dict] = {}
        for r in rows:
            a = agg.setdefault((r["channel_key"], bucket(r["day"])), {"peak": 0, "sum": 0, "samples": 0, "peak_at": None})
            if r["peak_total"] >= a["peak"]:
                a["peak"], a["peak_at"] = r["peak_total"], r["peak_at"]
            a["sum"] += r["sum_total"]
            a["samples"] += r["samples"]
        labels = sorted({b for _, b in agg})
        names = {c["key"]: c["name"] for c in CHANNELS}
        series = []
        for key in [c["key"] for c in CHANNELS if channel in (None, c["key"])]:
            if not any(k == key for k, _ in agg):
                continue
            series.append({"channel": key, "name": names[key],
                           "peak": [agg[(key, b)]["peak"] if (key, b) in agg else None for b in labels],
                           "average": [round(agg[(key, b)]["sum"] / agg[(key, b)]["samples"]) if (key, b) in agg else None for b in labels],
                           "samples": [agg[(key, b)]["samples"] if (key, b) in agg else 0 for b in labels]})
        days = sorted({r["day"] for r in rows})
        return {"granularity": granularity, "labels": labels, "series": series,
                "coverage": {"first_day": days[0] if days else None, "last_day": days[-1] if days else None, "days_with_data": len(days)},
                "classification": "Platform-reported livestream viewers", "not_audience_note": NOTE,
                "note": ("Average = mean of the channel's concurrent viewers across polls (live moments only); Peak = highest poll. "
                         "History accumulates from the first poll; periods before it are empty, never estimated."),
                "timezone": self.settings.timezone}


class BackgroundPoller:
    """Polls YouTube on a fixed interval in a daemon thread (local development, Cloud Run). Never used on serverless."""

    def __init__(self, yt: YouTubeLive, interval: int):
        self.yt, self.interval = yt, interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="youtube-poller", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.yt.poll()
            except Exception as exc:  # keep the loop alive; the state is recorded by poll() itself
                log(logger, logging.ERROR, "youtube_background_error", error=type(exc).__name__)
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
