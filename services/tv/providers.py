"""Data-provider connection status.

Every external source reports one of eleven states with a human-readable message, so the dashboard can say *why* data is
missing ("API key required", "No active livestream", "Licence required") instead of a generic "Unavailable".
Nothing here contains a secret: only whether one is configured.
"""
import json
import threading
from datetime import datetime

from .timeutil import iso, to_local, utcnow

# state -> (label, severity, material icon). Severity drives colour; the icon and label carry the meaning too.
STATES: dict[str, tuple[str, str, str]] = {
    "connected": ("Connected", "ok", "check_circle"),
    "connecting": ("Connecting", "info", "pending"),
    "synchronising": ("Synchronising", "info", "sync"),
    "api_key_required": ("API key required", "warn", "key"),
    "authentication_failed": ("Authentication failed", "bad", "lock"),            # legacy alias of api_key_rejected
    "api_key_rejected": ("API key rejected", "bad", "lock"),
    "api_access_restricted": ("API access restricted", "bad", "block"),
    "rate_limit_exceeded": ("Rate limit exceeded", "warn", "speed"),
    "no_active_livestream": ("No active livestream", "neutral", "videocam_off"),
    "licence_required": ("Licence required", "warn", "badge"),
    "stale_data": ("Stale data", "warn", "schedule"),
    "provider_disabled": ("Provider disabled", "neutral", "block"),
    "connection_failed": ("Connection failed", "bad", "cloud_off"),
}
# Overall status = the most important provider state: problems outrank healthy, neutral states rank lowest.
SEVERITY_RANK = {"bad": 4, "warn": 3, "info": 2, "ok": 1, "neutral": 0}


def human_age(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    s = int(seconds)
    if s < 90:
        return f"{s}s ago"
    if s < 5400:
        return f"{round(s / 60)} min ago"
    if s < 172800:
        return f"{round(s / 3600)} h ago"
    return f"{round(s / 86400)} days ago"


def _age(ts: str | None, now: datetime) -> float | None:
    if not ts:
        return None
    try:
        return (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        return None


class ProviderBook:
    """Persisted per-provider outcome (state + message) written by each adapter after every attempt."""

    def __init__(self, ext):
        self.ext = ext
        self._syncing: set[str] = set()
        self._guard = threading.Lock()

    # -- writes ---------------------------------------------------------------------------
    def syncing(self, provider_id: str, on: bool) -> None:
        with self._guard:
            (self._syncing.add if on else self._syncing.discard)(provider_id)

    def is_syncing(self, provider_id: str) -> bool:
        with self._guard:
            return provider_id in self._syncing

    def report(self, provider_id: str, state: str, message: str, *, ok: bool, published_at: str | None = None,
               details: dict | None = None) -> None:
        if state not in STATES:
            raise ValueError(f"unknown provider state {state!r}")
        now = iso(utcnow())
        self.ext._run(
            "INSERT INTO provider_status (provider_id, state, message, last_attempt_at, last_success_at, last_error, published_at, details) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(provider_id) DO UPDATE SET state=excluded.state, message=excluded.message, "
            "last_attempt_at=excluded.last_attempt_at, "
            "last_success_at=COALESCE(excluded.last_success_at, provider_status.last_success_at), "
            "last_error=CASE WHEN excluded.last_success_at IS NOT NULL THEN NULL ELSE excluded.last_error END, "
            "published_at=COALESCE(excluded.published_at, provider_status.published_at), details=excluded.details",
            (provider_id, state, message, now, now if ok else None, None if ok else message, published_at,
             json.dumps(details) if details else None), write=True)

    def row(self, provider_id: str) -> dict | None:
        rows = self.ext._run("SELECT * FROM provider_status WHERE provider_id=?", (provider_id,))
        return rows[0] if rows else None

    # -- reads ----------------------------------------------------------------------------
    def build(self, svc) -> list[dict]:
        """Effective status of every provider, combining settings, stored outcomes and data age."""
        now, tz = utcnow(), svc.settings.timezone
        out = [self._tvmaze(svc, now), self._ons(svc, now), self._youtube(svc, now), self._barb(svc, now),
               self._netflix(svc, now)]
        for p in out:
            label, severity, icon = STATES[p["state"]]
            p.update(state_label=label, severity=severity, icon=icon, syncing=self.is_syncing(p["id"]))
            p["last_success_local"] = (" ".join(x for x in to_local(p["last_success_at"], tz) if x) or None) if p["last_success_at"] else None
            p["age_seconds"] = _age(p["last_success_at"], now)
        return out

    def overall(self, providers: list[dict]) -> dict:
        """One headline state for the header indicator: the most severe among *enabled* providers."""
        active = [p for p in providers if p["state"] != "provider_disabled"] or providers
        top = max(active, key=lambda p: SEVERITY_RANK[p["severity"]])
        counts = {}
        for p in providers:
            counts[p["state"]] = counts.get(p["state"], 0) + 1
        return {"state": top["state"], "state_label": top["state_label"], "severity": top["severity"], "icon": top["icon"],
                "message": f"{top['name']}: {top['message']}", "counts": counts}

    # -- individual providers -------------------------------------------------------------
    def _base(self, pid, name, source, refresh, classification, **kw) -> dict:
        d = {"id": pid, "name": name, "source": source, "refresh_frequency": refresh, "classification": classification,
             "state": "connecting", "message": "", "last_attempt_at": None, "last_success_at": None, "published_at": None,
             "details": {}, "licence": None, "attribution": None, "audience_data": False}
        d.update(kw)
        stored = self.row(pid)
        if stored:
            d.update(last_attempt_at=stored["last_attempt_at"], last_success_at=stored["last_success_at"],
                     published_at=stored["published_at"], details=json.loads(stored["details"]) if stored["details"] else {})
        d["_stored"] = stored
        return d

    def _finish(self, d: dict) -> dict:
        d.pop("_stored", None)
        return d

    def _tvmaze(self, svc, now) -> dict:
        s = svc.settings
        d = self._base("tvmaze", "TVmaze", "TVmaze REST API", f"Hourly ({s.refresh_interval // 60} min interval)",
                       "Live API metadata", licence="CC BY-SA 4.0 (attribution required)",
                       attribution="Schedules and programme data provided by TVmaze.com")
        last = svc.store.last_success()
        runs = svc.store.runs(1)
        d["last_success_at"] = last["finished_at"] if last else None
        d["last_attempt_at"] = runs[0].get("finished_at") or runs[0].get("started_at") if runs else None
        age = _age(d["last_success_at"], now)
        bounds = svc.store.coverage_bounds()
        recent = svc.store.recent_requests(20)
        limited = sum(1 for r in recent if r["status"] == 429 and (_age(r["ts"], now) or 1e9) < 600)
        d["details"] = {"schedule_days_fetched": bounds["complete"], "first_schedule_day": bounds["first"],
                        "last_schedule_day": bounds["last"], "failed_slices": bounds["failed"], "rate_limited_recently": limited,
                        "storage": ("per-instance store restored from the shared warehouse archive"
                                    if svc.pipeline.sink is not None and hasattr(svc.pipeline.sink, "read_schedule_slices")
                                    and s.schedule_archive else "this instance only (not shared; history is lost on restart)")}
        if not s.tvmaze_enabled:
            d.update(state="provider_disabled", message="TVmaze is switched off (TVMAZE_ENABLED=false). No UK schedule data will be loaded.")
        elif limited and (not runs or runs[0]["status"] != "success"):
            d.update(state="rate_limit_exceeded", message="TVmaze is rate limiting this server. Requests are throttled and retried with back-off; "
                                                          + (f"the schedule on screen was refreshed {human_age(age)}." if age is not None else "no schedule is loaded yet."))
        elif self.is_syncing("tvmaze") or svc._lock.locked():
            d.update(state="synchronising", message="Fetching the latest schedule from TVmaze.")
        elif not runs:
            d.update(state="connecting", message="Waiting for the first ingestion run. The schedule loads automatically on first read.")
        elif age is None:
            d.update(state="connection_failed", message="TVmaze could not be reached and no schedule has been loaded yet. Retrying automatically.")
        elif runs[0]["status"] == "failed" and age > s.refresh_interval:
            d.update(state="connection_failed", message=f"The latest ingestion run failed. Showing the schedule from {human_age(age)}.")
        elif age > 2.5 * s.refresh_interval:
            d.update(state="stale_data", message=f"The schedule was last refreshed {human_age(age)} (expected every {s.refresh_interval // 60} min).")
        else:
            d.update(state="connected", message=f"Schedule refreshed {human_age(age)}.")
        return self._finish(d)

    def _ons(self, svc, now) -> dict:
        s = svc.settings
        d = self._base("ons", "Office for National Statistics", "ONS Beta API (mid-year population estimates)",
                       "Annual (ONS release)", "Official population statistics", licence="Open Government Licence v3.0",
                       attribution="Contains public sector information licensed under the Open Government Licence v3.0")
        loaded = svc.store.get_meta("population_loaded_at")
        d["last_success_at"] = loaded or d["last_success_at"]
        stored, age = d["_stored"], _age(d["last_success_at"], now)
        if not s.ons_enabled:
            d.update(state="provider_disabled", message="ONS population is switched off (ONS_ENABLED=false). UK population and reach show N/A.")
        elif self.is_syncing("ons"):
            d.update(state="synchronising", message="Loading mid-year population estimates from the ONS.")
        elif loaded is None and stored and stored["state"] == "connection_failed":
            d.update(state="connection_failed", message=stored["message"])
        elif loaded is None:
            d.update(state="connecting", message="Population estimates have not been loaded yet. They load automatically in the background.")
        elif age is not None and age > 400 * 86400:
            d.update(state="stale_data", message=f"Population estimates were loaded {human_age(age)}; the ONS publishes annually.")
        else:
            d.update(state="connected", message=f"Population loaded {human_age(age)}.")
        return self._finish(d)

    def _youtube(self, svc, now) -> dict:
        s = svc.settings
        d = self._base("youtube-live", "YouTube livestreams", "YouTube Data API v3 (official broadcaster channels)",
                       f"Every {s.youtube_poll_seconds}s (subject to API quota)", "Platform-reported livestream viewers",
                       licence="YouTube API Services Terms of Service",
                       attribution="Livestream data via YouTube API Services. Not UK television audience measurement.")
        stored, age = d["_stored"], _age(d["last_success_at"], now)
        if not s.youtube_enabled:
            d.update(state="provider_disabled", message="YouTube is switched off (YOUTUBE_ENABLED=false).")
        elif not s.youtube_api_key:
            d.update(state="api_key_required", message="Set YOUTUBE_API_KEY (server-side secret) to load livestream viewers. Never place it in the browser.")
        elif self.is_syncing("youtube-live"):
            d.update(state="synchronising", message="Polling YouTube for concurrent viewers.")
        elif not stored:
            d.update(state="connecting", message="Waiting for the first YouTube poll.")
        else:
            d.update(state=stored["state"], message=stored["message"])
            # A healthy state whose data stopped refreshing is stale, never silently "connected".
            if stored["state"] in ("connected", "no_active_livestream") and age is not None and age > 3 * s.youtube_poll_seconds + 30:
                d.update(state="stale_data", message=f"Last successful YouTube poll was {human_age(age)} (expected every {s.youtube_poll_seconds}s).")
        return self._finish(d)

    def _barb(self, svc, now) -> dict:
        s = svc.settings
        d = self._base("barb", "BARB", "BARB audience measurement (public datasets / licensed API)",
                       "Per BARB licence (typically daily)", "Official audience measurement", audience_data=True,
                       licence="Commercial BARB licence required for the API; public datasets carry their own terms",
                       attribution="Source: BARB")
        obs = [o for o in svc.ext.observation_sources() if o["classification"] in ("Official audience measurement", "Historical viewing data")]
        from . import barb_weekly  # the authorised weekly-summary import is Barb data too
        weekly = barb_weekly.audience(svc.ext, barb_weekly.resolve_type(svc.ext))
        if weekly["available"]:
            imported = weekly["last_updated"]
            age = _age(imported, now)
            d["last_success_at"] = imported
            d["published_at"] = weekly["period"]["end"] if weekly.get("period") else None
            d["details"] = {"latest_period": d["published_at"], "update_method": "authorised import"}
            d.update(state="connected", message=f"Barb weekly summary imported {human_age(age)}"
                                                 + (f" (period ending {d['published_at']})." if d["published_at"] else "."))
        elif obs:
            newest = max(o["updated_at"] for o in obs if o["updated_at"])
            d["last_success_at"] = newest
            age = _age(newest, now)
            if age is not None and age > 3 * 86400:
                d.update(state="stale_data", message=f"The newest imported BARB data is {human_age(age)} old.")
            else:
                d.update(state="connected", message=f"BARB data imported {human_age(age)} ({len(obs)} dataset{'s' if len(obs) != 1 else ''}).")
        elif not s.barb_enabled:
            d.update(state="provider_disabled", message="BARB is optional and disabled (BARB_ENABLED=false). Without it, UK audience figures show N/A.")
        else:
            d.update(state="licence_required", message="BARB is enabled but no licensed credentials or imported datasets were found. A BARB licence is required for viewing figures.")
        return self._finish(d)

    def _netflix(self, svc, now) -> dict:
        s = svc.settings
        d = self._base("netflix-top10", "Netflix Top 10", "Netflix Tudum Top 10 (published weekly)", "Weekly",
                       "Streaming popularity rankings", licence="Netflix published-data terms apply",
                       attribution="Source: Netflix Top 10. Rankings are not viewer counts.")
        ranks = svc.ext.rankings(source="Netflix Top 10") if s.netflix_enabled else []
        shared = svc.pipeline.sink is not None and hasattr(svc.pipeline.sink, "read_rankings")
        store = "BigQuery (shared by all instances)" if shared else "this instance only (not shared)"
        d["details"] = {"storage": store}
        if not s.netflix_enabled:
            d.update(state="provider_disabled", message="Netflix Top 10 is switched off (NETFLIX_ENABLED=false). Rankings are popularity, never viewers.")
        elif self.is_syncing("netflix-top10"):
            d.update(state="synchronising", message="Downloading the Netflix weekly Top 10 file.")
        elif ranks:
            loaded = max((r["ingested_at"] for r in ranks), default=None)
            week = max((r["week"] for r in ranks), default=None)
            d["last_success_at"] = loaded
            d["details"]["latest_week"] = week
            age = _age(loaded, now)
            where = f" Stored in {store}."
            if age is not None and age > 14 * 86400:
                d.update(state="stale_data", message=f"The newest Netflix rankings (week of {week}) were loaded {human_age(age)}.{where}")
            elif svc.rankings_error:        # served from the last good copy while the warehouse is unreachable
                d.update(state="stale_data", message=f"Showing the last loaded rankings (week of {week}); BigQuery could not be read ({svc.rankings_error}).{where}")
            else:
                d.update(state="connected", message=f"Rankings for the week of {week}, loaded {human_age(age)}.{where}")
        elif svc.rankings_error:
            d.update(state="connection_failed", message=f"Rankings are stored in BigQuery, which could not be read ({svc.rankings_error}). Retrying every minute.")
        elif shared:
            d.update(state="connecting", message="No Netflix rankings in BigQuery yet. An operator needs to run the Netflix refresh once; every instance then reads them.")
        else:
            d.update(state="connecting", message="No rankings loaded yet. Run the Netflix refresh (a ~33 MB download, so it is never run on page load). Without a warehouse they exist on this instance only.")
        return self._finish(d)


def audience_reason(providers: list[dict]) -> str:
    """Specific explanation for N/A audience metrics, derived from the real provider states."""
    barb = next(p for p in providers if p["id"] == "barb")
    if barb["state"] in ("connected", "stale_data"):
        return "No audience figures match the selected channel, region, age group and date range."
    if barb["state"] == "licence_required":
        return "No UK audience data: BARB is enabled but a licence or data import is required."
    return "No UK audience source connected. BARB is optional and disabled; a BARB licence is required for viewing figures."
