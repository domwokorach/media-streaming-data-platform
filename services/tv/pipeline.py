"""Extract -> validate -> transform -> deduplicate -> load for TVmaze data."""
import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from .brands import broadcaster_for
from .client import NotFound, TVmazeClient, UpstreamError
from .config import Settings
from .logging_setup import log
from .models import Episode, Show
from .store import Store, genres_text
from .timeutil import iso, to_local, utcnow

logger = logging.getLogger("tv.pipeline")
_TAGS = re.compile(r"<[^>]+>")
MAX_DETAIL_REFRESH = 25


def plain_text(value: str | None) -> str | None:
    """TVmaze summaries are HTML; store plain text so the UI never injects markup."""
    if not value:
        return None
    text = html.unescape(_TAGS.sub("", value)).replace("\xa0", " ").strip()
    return text or None


def utc_stamp(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return iso(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))


def epoch_to_iso(value: int | None) -> str | None:
    return iso(datetime.fromtimestamp(value, timezone.utc)) if value else None


def availability_scope(show: Show, kind: str) -> str | None:
    """Where a broadcast is available, from the channel's own country. Never inferred from the schedule queried.

    A streaming service with no country is a *global* service: TVmaze listing it in the UK schedule does not confirm
    it can be watched in the UK, so it is not reported as UK availability.
    """
    ch = (show.webChannel or show.network) if kind == "streaming" else (show.network or show.webChannel)
    if ch is None:
        return None
    code = (ch.country.code if ch.country and ch.country.code else None)
    if code is None:
        return "global" if ch is show.webChannel else "unknown"
    return "uk" if code.upper() == "GB" else "other_local"


def programme_row(show: Show, ingested_at: str) -> dict:
    channel = show.network or show.webChannel
    country = None
    for ch in (show.network, show.webChannel):
        if ch and ch.country and ch.country.code:
            country = ch.country.code
            break
    return {
        "programme_id": show.id, "name": show.name, "network": show.network.name if show.network else None,
        "streaming_platform": show.webChannel.name if show.webChannel else None, "country": country,
        "genres": genres_text(show.genres), "language": show.language,
        "runtime": show.runtime or show.averageRuntime,
        "rating": show.rating.average if show.rating else None, "status": show.status,
        "description": plain_text(show.summary),
        "image": (show.image.original or show.image.medium) if show.image else None,
        "source_url": show.url, "premiered": show.premiered, "ingested_at": ingested_at,
        "last_updated": epoch_to_iso(show.updated), "_has_channel": channel is not None,
        "source_updated": show.updated, "official_site": show.officialSite, "show_type": show.type, "ended": show.ended,
        "imdb_id": show.externals.imdb if show.externals else None,
        "thetvdb_id": show.externals.thetvdb if show.externals else None,
        "tvrage_id": show.externals.tvrage if show.externals else None,
        "image_medium": show.image.medium if show.image else None,
        "channel_id": channel.id if channel else None,
        "channel_kind": ("network" if show.network else "web") if channel else None,
    }


def episode_row(ep: Episode, show: Show, kind: str, tz: str, ingested_at: str) -> dict:
    prog = programme_row(show, ingested_at)
    airstamp = utc_stamp(ep.airstamp)
    local_date, local_time = to_local(airstamp, tz) if airstamp else (ep.airdate, ep.airtime)
    return {
        "episode_id": ep.id, "programme_id": show.id, "title": ep.name, "season": ep.season,
        "number": ep.number, "network": prog["network"], "streaming_platform": prog["streaming_platform"],
        "country": prog["country"], "schedule_kind": kind, "airstamp": airstamp,
        "broadcast_date": local_date, "broadcast_time": local_time,
        "runtime": ep.runtime or prog["runtime"], "description": plain_text(ep.summary),
        "image": (ep.image.original or ep.image.medium) if ep.image else None, "source_url": ep.url,
        "ingested_at": ingested_at, "last_updated": prog["last_updated"],
        "channel_id": (show.webChannel.id if kind == "streaming" and show.webChannel else
                       show.network.id if show.network else show.webChannel.id if show.webChannel else None),
        "channel_kind": ("web" if kind == "streaming" and show.webChannel else "network" if show.network else
                         "web" if show.webChannel else None),
        "availability_scope": availability_scope(show, kind),
        "broadcaster_id": (b["id"] if (b := broadcaster_for(
            prog["streaming_platform"] if kind == "streaming" else prog["network"],
            "web" if kind == "streaming" else "network",
            show.webChannel.id if kind == "streaming" and show.webChannel else show.network.id if show.network else None)) else None),
    }


def transform(items: object, kind: str, tz: str, ingested_at: str, seen: set[int]) -> dict:
    """Validate raw schedule items and return deduplicated programme/episode rows."""
    out = {"programmes": {}, "episodes": {}, "rejected": 0, "duplicates": 0}
    if not isinstance(items, list):
        raise UpstreamError("unexpected schedule response shape")
    for raw in items:
        try:
            ep = Episode.model_validate(raw)
            show = ep.show or (Show.model_validate(ep.embedded["show"]) if ep.embedded and "show" in ep.embedded
                               else None)
            if show is None:
                raise ValueError("episode without show")
        except (ValidationError, ValueError, TypeError, KeyError):
            out["rejected"] += 1
            continue
        if ep.id in seen:
            out["duplicates"] += 1
            continue
        seen.add(ep.id)
        row = episode_row(ep, show, kind, tz, ingested_at)
        if kind == "streaming" and show.webChannel:
            row["network"] = None  # a web channel is a streaming platform, not a broadcast network
        out["episodes"][ep.id] = row
        prog = programme_row(show, ingested_at)
        prog.pop("_has_channel")
        out["programmes"][show.id] = prog
    return out


class Pipeline:
    def __init__(self, settings: Settings, client: TVmazeClient, store: Store, sink=None, archive=None):
        self.s, self.client, self.store, self.sink, self.archive = settings, client, store, sink, archive

    def _plan(self, mode: str, dates: list[str] | None = None) -> list[tuple[str, str | None, str | None]]:
        """Return (kind, country, date) fetches for the mode."""
        if dates:
            return [(k, self.s.country, d) for d in dates for k in ("tv", "streaming")]
        days = {"lazy": 1, "incremental": 2, "full": 7}.get(mode, 2)
        today = utcnow().date()
        plan: list[tuple[str, str | None, str | None]] = []
        for i in range(days):
            d = (today + timedelta(days=i)).isoformat()
            plan += [("tv", self.s.country, d), ("streaming", self.s.country, d)]
            if mode != "lazy":
                plan.append(("streaming", "", d))  # global streaming schedule
        return plan

    def run(self, trigger: str = "manual", mode: str = "incremental", dates: list[str] | None = None) -> dict:
        if not self.s.tvmaze_enabled:
            return {"status": "disabled", "programmes": 0, "episodes": 0}
        run_id = self.store.start_run(trigger, mode)
        ingested_at = iso(utcnow())
        seen: set[int] = set()
        programmes: dict[int, dict] = {}
        episodes: dict[int, dict] = {}
        rejected = duplicates = failures = 0
        errors: list[str] = []
        slices: list[dict] = []
        plan = self._plan(mode, dates)
        attempted = 0
        rate_limited = False
        for kind, country, date in plan:
            if rate_limited:
                break           # upstream said slow down and retries are spent: leave the rest unfetched (missing, not failed)
            attempted += 1
            try:
                if kind == "tv":
                    items = self.client.schedule(country, date)
                else:
                    items = self.client.web_schedule(country, date)
                part = transform(items, kind, self.s.timezone, ingested_at, seen)
            except UpstreamError as exc:
                failures += 1
                errors.append(str(exc))
                rate_limited = getattr(exc, "status", None) == 429
                self.store.record_coverage(kind, country or "GLOBAL", date, "failed", error=str(exc)[:200])
                continue
            self.store.record_coverage(kind, country or "GLOBAL", date, "complete", items=len(part["episodes"]))
            slices.append({"kind": kind, "country": country or "GLOBAL", "schedule_date": date, "items": len(part["episodes"]),
                           "fetched_at": ingested_at, "payload": json.dumps({"programmes": list(part["programmes"].values()),
                                                                              "episodes": list(part["episodes"].values())})})
            programmes.update(part["programmes"])
            episodes.update(part["episodes"])
            rejected += part["rejected"]
            duplicates += part["duplicates"]
        refreshed = 0
        if mode not in ("lazy", "backfill") and failures == 0:
            refreshed = self._refresh_updated(programmes, ingested_at)
        total_calls = attempted
        have_cache = self.store.counts()["tv_programmes"] > 0
        if failures == total_calls and failures:
            status = "failed"
        elif failures:
            status = "partial"
        else:
            status = "success"
        if programmes or episodes:
            self.store.upsert_programmes(list(programmes.values()))
            self.store.upsert_episodes(list(episodes.values()))
            if self.sink:
                self._sink(list(programmes.values()), list(episodes.values()), errors)
        if slices and self.s.archive_writes and self.archive is not None:
            self._archive(slices, errors)
        self.store.finish_run(run_id, status, programmes=len(programmes), episodes=len(episodes),
                              rejected=rejected, duplicates=duplicates,
                              error="; ".join(errors[:3]) or None,
                              served_from_cache=int(status == "failed" and have_cache))
        log(logger, logging.INFO if status == "success" else logging.WARNING, "ingestion_finished",
            run_id=run_id, status=status, trigger=trigger, mode=mode, programmes=len(programmes),
            episodes=len(episodes), rejected=rejected, duplicates=duplicates, refreshed=refreshed,
            failures=failures)
        return {"run_id": run_id, "status": status, "mode": mode, "programmes": len(programmes),
                "episodes": len(episodes), "rejected": rejected, "duplicates": duplicates,
                "refreshed_programmes": refreshed, "failed_requests": failures,
                "served_from_cache": status == "failed" and have_cache}

    def _refresh_updated(self, fetched: dict[int, dict], ingested_at: str) -> int:
        """Incremental step: re-fetch programmes TVmaze reports as updated that we already hold."""
        try:
            updates = self.client.updates("day")
        except UpstreamError:
            return 0
        if not isinstance(updates, dict):
            return 0
        known = {p["programme_id"]: p["last_updated"] for p in self.store.programmes(limit=100000)[0]}
        stale = [int(sid) for sid, ts in updates.items()
                 if str(sid).isdigit() and int(sid) in known and int(sid) not in fetched
                 and (known[int(sid)] or "") < (epoch_to_iso(ts) or "")]
        rows = []
        for sid in stale[:MAX_DETAIL_REFRESH]:
            try:
                rows.append(programme_row(Show.model_validate(self.client.show(sid)), ingested_at))
            except (UpstreamError, NotFound, ValidationError):
                continue
        for r in rows:
            r.pop("_has_channel")
        self.store.upsert_programmes(rows)
        return len(rows)

    def _archive(self, slices: list[dict], errors: list[str]) -> None:
        """Share fetched slices with every other instance. Failure never fails ingestion; the local store already has the data."""
        try:
            self.archive.write_schedule_slices(slices)
        except Exception as exc:
            errors.append(f"archive: {type(exc).__name__}")
            log(logger, logging.ERROR, "schedule_archive_write_failed", error=type(exc).__name__, detail=str(exc)[:200])

    def _sink(self, programmes: list[dict], episodes: list[dict], errors: list[str]) -> None:
        try:
            self.sink.write(programmes, episodes)
        except Exception as exc:  # BigQuery trouble must not fail local ingestion
            errors.append(f"bigquery: {type(exc).__name__}")
            log(logger, logging.ERROR, "bigquery_sink_failed", error=type(exc).__name__)
