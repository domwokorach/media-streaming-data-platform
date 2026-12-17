"""Broadcaster brands, broadcaster aggregation, news feeds and platform-engineering views.

Everything here is derived from real stored data or a real upstream feed; nothing is fabricated. Sensitive details
(runtime configuration, secret presence, deployment history) are only returned to authorised roles by the API layer.
"""
from __future__ import annotations

import html
import os
import re
import xml.etree.ElementTree as ET  # nosec B405 - DOCTYPE/ENTITY rejected before parsing, see parse_feed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

from .cache import TTLCache
from .client import UpstreamError, urllib_transport
from .store_ext import slug

# ---- broadcaster brands -----------------------------------------------------------------------------
# A domain logo is the broadcaster's brand, not an individual channel's logo (BBC One, ITV2 ...).
BROADCASTERS = (
    {"id": "bbc", "name": "BBC", "domain": "bbc.co.uk", "prefixes": ("bbc",), "exact": ()},
    {"id": "itv", "name": "ITV", "domain": "itv.com", "prefixes": ("itv",), "exact": ()},
    {"id": "channel4", "name": "Channel 4", "domain": "channel4.com", "prefixes": ("channel 4", "more4", "film4"),
     "exact": ("e4",)},
    {"id": "channel5", "name": "Channel 5", "domain": "channel5.com", "prefixes": ("channel 5",), "exact": ()},
    {"id": "sky", "name": "Sky", "domain": "sky.com", "prefixes": ("sky",), "exact": ()},
)


def broadcaster_for(channel_name: str) -> dict | None:
    low = (channel_name or "").lower().strip()
    for b in BROADCASTERS:
        if low in b["exact"] or any(low.startswith(p) for p in b["prefixes"]):
            return b
    return None


def logo(settings, domain: str) -> dict | None:
    if not (settings.brandfetch_enabled and settings.brandfetch_client_id):
        return None
    return {"url": f"{settings.brandfetch_api_url}/{domain}?c={settings.brandfetch_client_id}", "domain": domain,
            "scope": "broadcaster", "source": "Brandfetch"}


def brands(service, names: list[str]) -> dict:
    s = service.settings
    return {"enabled": bool(s.brandfetch_enabled and s.brandfetch_client_id),
            "attribution": "Logos via Brandfetch. Broadcaster names and logos are trademarks of their owners.",
            "scope_note": "Logos are broadcaster-level, not the logo of each individual channel.",
            "broadcasters": [{"id": b["id"], "name": b["name"], "domain": b["domain"], "logo": logo(s, b["domain"])}
                             for b in BROADCASTERS],
            "channels": {n: b["id"] for n in names if (b := broadcaster_for(n))}}


def broadcaster_cards(service, q, rng, prev, analytics) -> list[dict]:
    """One card per broadcaster group, aggregated from the discovered channels (no double-counted programmes)."""
    ext = analytics.ext
    stats = ext.channel_stats(rng, "tv")
    pstats = {c["channel"]: c for c in ext.channel_stats(prev, "tv")}
    daily = ext.daily_by_channel(rng, "tv")
    out = []
    for b in BROADCASTERS:
        chans = [c for c in stats if (g := broadcaster_for(c["channel"])) and g["id"] == b["id"]]
        names = [c["channel"] for c in chans]
        by_day: dict[str, int] = {}
        for r in daily:
            if r["channel"] in names:
                by_day[r["date"]] = by_day.get(r["date"], 0) + r["broadcasts"]
        broadcasts = sum(c["broadcasts"] for c in chans)
        prev_b = sum(pstats[n]["broadcasts"] for n in names if n in pstats) if q.compare else None
        out.append({"id": b["id"], "name": b["name"], "domain": b["domain"], "logo": logo(service.settings, b["domain"]),
                    "channels": sorted(names), "channel_count": len(names),
                    "programmes": ext.distinct_programmes(rng, names) if names else 0, "broadcasts": broadcasts,
                    "scheduled_hours": round(sum(c["minutes"] for c in chans) / 60, 1),
                    "previous_broadcasts": prev_b,
                    "change_pct": (round(100 * (broadcasts - prev_b) / prev_b, 1) if prev_b else None),
                    "sparkline": [by_day[d] for d in sorted(by_day)],
                    "audience_viewers": None, "audience_share_pct": None,
                    "audience_note": "Channel audiences overlap and are never summed into a broadcaster total."})
    return out


# ---- news (RSS) -------------------------------------------------------------------------------------
RANKINGS_SOURCE = "Netflix Top 10"      # source label of the weekly Netflix rows (store and warehouse)

NEWS_FEEDS = (
    {"id": "bbc", "name": "BBC News", "domain": "bbc.co.uk", "url": "https://feeds.bbci.co.uk/news/rss.xml",
     "hosts": ("bbc.co.uk", "bbc.com"), "terms": "https://www.bbc.co.uk/news/10628494"},
    {"id": "sky", "name": "Sky News", "domain": "sky.com", "url": "https://feeds.skynews.com/feeds/rss/home.xml",
     "hosts": ("news.sky.com", "sky.com", "skynews.com"), "terms": "https://news.sky.com/info/rss"},
    {"id": "channel4", "name": "Channel 4 News", "domain": "channel4.com", "url": "https://www.channel4.com/news/feed",
     "hosts": ("channel4.com",), "terms": "https://www.channel4.com/news"},
)
NEWS_UNAVAILABLE = ({"id": "itv", "name": "ITV News", "domain": "itv.com",
                     "reason": "ITV does not publish a working public RSS feed; not available."},)
MAX_FEED_BYTES = 2_000_000
_DOCTYPE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(text: str | None, limit: int = 280) -> str | None:
    if not text:
        return None
    p = _Text()
    p.feed(text)
    p.close()
    out = re.sub(r"\s+", " ", html.unescape("".join(p.parts))).strip()
    if not out:
        return None
    return out if len(out) <= limit else out[: limit - 1].rstrip() + "…"


def _safe_link(url: str | None, hosts: tuple[str, ...]) -> str | None:
    if not url:
        return None
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    if u.scheme == "https" and any(host == h or host.endswith("." + h) for h in hosts):
        return u.geturl()
    return None


def parse_feed(body: bytes, feed: dict) -> list[dict]:
    if len(body) > MAX_FEED_BYTES:
        raise UpstreamError("news feed too large")
    if _DOCTYPE.search(body[:4096]) or _DOCTYPE.search(body):  # blocks entity-expansion attacks outright
        raise UpstreamError("news feed rejected: DTD/entities not allowed")
    try:
        root = ET.fromstring(body)  # nosec B314 - DOCTYPE/ENTITY already rejected, input size capped
    except ET.ParseError as exc:
        raise UpstreamError(f"news feed is not valid XML: {exc}") from exc
    items = []
    for it in root.iter("item"):
        title = plain(it.findtext("title"), 220)
        link = _safe_link(it.findtext("link"), feed["hosts"])
        if not title or not link:
            continue  # skip rather than invent
        published = None
        raw = it.findtext("pubDate")
        if raw:
            try:
                dt = parsedate_to_datetime(raw.strip()).astimezone(timezone.utc)
                # A publication time in the future is a publisher data error: show no date rather than a wrong one.
                published = None if dt > datetime.now(timezone.utc) + timedelta(hours=1) else dt.isoformat().replace("+00:00", "Z")
            except (TypeError, ValueError):
                published = None
        cats = [c.text.strip() for c in it.findall("category") if c.text and c.text.strip()]
        items.append({"publisher_id": feed["id"], "publisher": feed["name"], "domain": feed["domain"], "headline": title,
                      "description": plain(it.findtext("description")), "published_at": published,
                      "category": cats[0] if cats else None, "url": link, "thumbnail": None})
    return items


class NewsService:
    def __init__(self, transport=urllib_transport, ttl: float = 900.0, clock=None):
        self.transport = transport
        self.cache = TTLCache(ttl) if clock is None else TTLCache(ttl, clock=clock)

    def _fetch(self, feed: dict) -> list[dict]:
        status, _, body = self.transport(feed["url"], 10.0)
        if status != 200:
            raise UpstreamError(f"{feed['name']} feed returned HTTP {status}")
        return parse_feed(body, feed)

    def latest(self, publisher: str | None = None) -> dict:
        items: list[dict] = []
        pubs = []
        for feed in NEWS_FEEDS:
            if publisher and feed["id"] != publisher:
                continue
            key = f"news:{feed['id']}"
            state, err = "ok", None
            data = self.cache.get(key)
            if data is None:
                try:
                    data = self._fetch(feed)
                    self.cache.set(key, data)
                except (UpstreamError, OSError) as exc:
                    data = self.cache.get_stale(key)
                    state, err = ("stale", str(exc)[:160]) if data is not None else ("unavailable", str(exc)[:160])
            items.extend(data or [])
            pubs.append({"id": feed["id"], "name": feed["name"], "domain": feed["domain"], "state": state, "error": err,
                         "terms_url": feed["terms"], "count": len(data or [])})
        pubs.extend({"id": u["id"], "name": u["name"], "domain": u["domain"], "state": "unavailable", "error": u["reason"],
                     "terms_url": None, "count": 0} for u in NEWS_UNAVAILABLE if not publisher or publisher == u["id"])
        items.sort(key=lambda i: i["published_at"] or "", reverse=True)
        return {"items": items, "publishers": pubs}


# ---- platform engineering views ---------------------------------------------------------------------
DATASETS = (
    ("tv_schedule", "UK TV and streaming schedule", "tv_episodes", "TVmaze", "Live API metadata", "Schedule listing",
     "Hourly", "fact_tv_schedule", "ingested_at"),
    ("programmes", "Programme metadata", "tv_programmes", "TVmaze", "Live API metadata", "Programme metadata",
     "Hourly (incremental)", "dim_programme", "ingested_at"),
    ("population", "UK population (ONS mid-year estimates)", "population", "Office for National Statistics",
     "Official population statistics", "Population estimate", "Annual data, refreshed weekly", "fact_population",
     "fetched_at"),
    ("rankings", "Netflix UK Top 10", "streaming_rankings", "Netflix Top 10", "Streaming popularity rankings",
     "Weekly ranking (not viewers)", "Weekly", "fact_streaming_rankings", "ingested_at"),
    ("audience", "Imported audience measurements", "audience_observations", "BARB / YouTube (admin import)",
     "Official audience measurement / Historical viewing data", "Panel or platform measurement", "On import",
     "fact_audience_viewing", "imported_at"),
)


def catalogue(service) -> dict:
    ext = service.analytics.ext
    items = []
    for did, name, table, source, cls, mtype, refresh, wh, ts in DATASETS:
        row = ext._run(f"SELECT COUNT(*) AS n, MAX({ts}) AS latest FROM {table}")[0]  # nosec B608 - constants only
        items.append({"id": did, "name": name, "source": source, "classification": cls, "measurement_type": mtype,
                      "refresh_frequency": refresh, "rows": row["n"], "latest": row["latest"],
                      "warehouse_table": wh, "status": "populated" if row["n"] else "empty"})
    runs = service.store.run_stats()
    return {"datasets": items, "ingestion": runs,
            "pipelines": [
                {"id": "tv-hourly", "name": "TVmaze schedule refresh", "schedule": "Hourly", "trigger": "GitHub Actions / Cloud Scheduler / Vercel Cron (daily)",
                 "endpoint": "POST /api/v1/ingestion/refresh"},
                {"id": "population", "name": "ONS population refresh", "schedule": "Weekly", "trigger": "GitHub Actions",
                 "endpoint": "POST /api/v1/ingestion/population/refresh"},
                {"id": "rankings", "name": "Netflix Top 10 refresh", "schedule": "Weekly", "trigger": "GitHub Actions",
                 "endpoint": "POST /api/v1/ingestion/rankings/refresh"},
                {"id": "audience-import", "name": "Audience data import", "schedule": "On demand", "trigger": "Administrator",
                 "endpoint": "POST /api/v1/ingestion/audience/import"}]}


def runtime() -> dict:
    kind = ("vercel" if os.getenv("VERCEL") else "cloud-run" if os.getenv("K_SERVICE") else "local")
    sha = os.getenv("VERCEL_GIT_COMMIT_SHA") or os.getenv("GIT_COMMIT") or ""
    return {"runtime": kind, "environment": os.getenv("VERCEL_ENV") or ("production" if kind == "cloud-run" else "development"),
            "commit": sha[:7] or None, "branch": os.getenv("VERCEL_GIT_COMMIT_REF") or None}


def public_info(service) -> dict:
    return {"service": "media-streaming-data-platform", "version": "0.3.0", **runtime(), "timezone": service.settings.timezone,
            "slug": slug("media-streaming-data-platform")}


def infrastructure(service) -> dict:
    """Admin only: which integrations and secrets are configured (booleans only, never values)."""
    s = service.settings
    return {**public_info(service),
            "secrets_configured": {"ADMIN_API_KEY": bool(s.admin_api_key), "OPERATOR_API_KEY": bool(s.operator_api_key),
                                   "CRON_SECRET": bool(s.cron_secret), "YOUTUBE_API_KEY": bool(s.youtube_api_key),
                                   "BRANDFETCH_CLIENT_ID": bool(s.brandfetch_client_id)},
            "integrations": {"tvmaze": s.tvmaze_enabled, "bigquery": service.pipeline.sink is not None,
                             "brandfetch": s.brandfetch_enabled, "demo_mode_available": s.demo_mode_enabled,
                             "dashboard_public": s.dashboard_public},
            "store": {"engine": "sqlite", "ephemeral": runtime()["runtime"] == "vercel"},
            "limits": {"rate_limit_per_minute": s.rate_limit_per_minute, "refresh_interval_seconds": s.refresh_interval}}


def deployments(transport=urllib_transport, repo: str | None = None, limit: int = 15) -> dict:
    """Operator only: recent GitHub deployments of the repository (read-only; public GitHub API)."""
    repo = repo or os.getenv("GITHUB_REPOSITORY") or "domwokorach/media-streaming-data-platform"
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise UpstreamError("invalid repository name")
    status, _, body = transport(f"https://api.github.com/repos/{repo}/deployments?per_page={limit}", 10.0)
    if status != 200:
        raise UpstreamError(f"GitHub returned HTTP {status}")
    import json
    rows = json.loads(body)
    return {"repository": repo, "items": [{"id": d.get("id"), "environment": d.get("environment"),
                                           "ref": d.get("ref"), "sha": (d.get("sha") or "")[:7],
                                           "created_at": d.get("created_at"), "creator": (d.get("creator") or {}).get("login")}
                                          for d in rows]}
