"""Application service tying together client, store, pipeline, caches and metrics."""
import json
import logging
import threading
import time
from datetime import datetime

from pydantic import ValidationError

from . import audience, platform, sources
from .analytics import Analytics
from .archive import build_archive
from .bigquery import build_sink
from .cache import TTLCache
from .catalogue import Catalogue
from .client import NotFound, TVmazeClient, UpstreamError
from .config import Settings
from .logging_setup import log
from .models import Show
from .pipeline import Pipeline, programme_row
from .providers import ProviderBook, audience_reason
from .store import Store, genres_list
from .sync import Syncer
from .timeutil import iso, utcnow
from .youtube_live import BackgroundPoller, YouTubeLive

logger = logging.getLogger("tv.service")
ATTRIBUTION = {"provider": "TVmaze", "url": "https://www.tvmaze.com",
               "licence": "CC BY-SA 4.0", "notice": "Data provided by TVmaze.com"}
LAZY_RETRY_SECONDS = 120


def episode_out(row: dict, tz: str) -> dict:
    return {
        "programme_id": row["programme_id"], "programme_name": row.get("programme_name"),
        "episode_id": row["episode_id"], "episode_title": row.get("title"),
        "season": row.get("season"), "number": row.get("number"),
        "network": row.get("network"), "streaming_platform": row.get("streaming_platform"),
        "channel": row.get("network") or row.get("streaming_platform"),
        "country": row.get("country"), "genres": genres_list(row.get("genres")),
        "language": row.get("language"), "broadcast_date": row.get("broadcast_date"),
        "broadcast_time": row.get("broadcast_time"), "broadcast_timezone": tz,
        "broadcast_utc": row.get("airstamp"), "runtime": row.get("runtime"),
        "programme_rating": row.get("rating"), "programme_status": row.get("programme_status"),
        "description": row.get("description"), "image": row.get("programme_image") or row.get("image"),
        "source_url": row.get("source_url"), "schedule_kind": row.get("schedule_kind"),
        "ingested_at": row.get("ingested_at"), "last_updated": row.get("last_updated"),
        "availability_scope": row.get("availability_scope"), "broadcaster_id": row.get("broadcaster_id"),
        "channel_id": row.get("channel_id"), "channel_kind": row.get("channel_kind"),
    }


def programme_out(row: dict) -> dict:
    return {
        "programme_id": row["programme_id"], "programme_name": row["name"], "network": row.get("network"),
        "streaming_platform": row.get("streaming_platform"), "country": row.get("country"),
        "genres": genres_list(row.get("genres")), "language": row.get("language"),
        "runtime": row.get("runtime"), "programme_rating": row.get("rating"),
        "programme_status": row.get("status"), "description": row.get("description"),
        "image": row.get("image"), "source_url": row.get("source_url"), "premiered": row.get("premiered"),
        "ingested_at": row.get("ingested_at"), "last_updated": row.get("last_updated"),
    }


class TVService:
    def __init__(self, settings: Settings, store: Store | None = None, client: TVmazeClient | None = None,
                 sink=None, archive=None):
        self.settings = settings
        self.store = store or Store(settings.db_path)
        self.client = client or TVmazeClient(settings, on_request=self.store.record_request)
        self.pipeline = Pipeline(settings, self.client, self.store, sink if sink is not None else build_sink(settings),
                                 archive if archive is not None else build_archive(settings))
        self.cache = TTLCache(settings.cache_ttl)          # programme-detail results (composed from catalogue responses)
        self.catalogue = Catalogue(self)
        self.syncer = Syncer(self)
        self.news = platform.NewsService()
        self.analytics = Analytics(self)
        self.ext = self.analytics.ext
        self.source_clients: dict = {}
        self.providers = ProviderBook(self.ext)
        self.youtube = YouTubeLive(settings, self.ext, self.providers)
        self.poller: BackgroundPoller | None = None
        self._last_ons_attempt: float | None = None
        self._last_rankings_sync: float | None = None
        self._rankings_lock = threading.Lock()
        self.rankings_error: str | None = None
        self._lock = threading.Lock()
        self._last_lazy_attempt: float | None = None
        self._hydrated: dict[tuple[str, str], tuple[float, bool]] = {}   # (start, end) -> (monotonic time, still had gaps)
        self._hydrate_lock = threading.Lock()
        self.started_at = utcnow()

    # -- ingestion ----------------------------------------------------------------------
    def refresh(self, trigger: str = "manual", mode: str = "incremental", dates: list[str] | None = None) -> dict:
        if not self._lock.acquire(blocking=False):
            return {"status": "already_running"}
        try:
            result = self.pipeline.run(trigger, mode, dates)
            if result.get("status") in ("success", "partial"):
                self.cache.clear()
            return result
        finally:
            self._lock.release()

    def ensure_fresh(self) -> None:
        """Read-through refresh for serverless hosts where no background process can run."""
        s = self.settings
        if not (s.tvmaze_enabled and s.lazy_refresh):
            return
        last = self.store.last_success()
        if last and (utcnow() - datetime.fromisoformat(last["finished_at"].replace("Z", "+00:00"))
                     ).total_seconds() < s.refresh_interval:
            return
        if self._last_lazy_attempt is not None and time.monotonic() - self._last_lazy_attempt < LAZY_RETRY_SECONDS:
            return  # upstream recently failed; keep serving cached data
        self._last_lazy_attempt = time.monotonic()
        self.refresh("lazy", "lazy")

    def hydrate_range(self, start: str, end: str) -> dict:
        """Restore schedule slices other instances already fetched from the shared warehouse archive (read-only).

        A cold serverless instance has an empty SQLite file; the archive is how it recovers history without asking TVmaze
        for every day again. Failures and empty answers are remembered for a while so a page view never hammers BigQuery.
        """
        sink, s = self.pipeline.archive, self.settings
        if sink is None:
            return {"status": "disabled", "restored_slices": 0}
        missing = [d for d, st in self.store.day_states(start, end, country=s.country).items() if st != "complete"]
        if not missing:
            return {"status": "complete", "restored_slices": 0}
        key = (start, end)
        seen = self._hydrated.get(key)
        if seen and time.monotonic() - seen[0] < (60 if seen[1] else 600):
            return {"status": "skipped", "restored_slices": 0}
        with self._hydrate_lock:
            try:
                slices = sink.read_schedule_slices(missing[0], missing[-1])
            except Exception as exc:        # recorded; the live TVmaze backfill still runs
                self._hydrated[key] = (time.monotonic(), True)
                log(logger, logging.WARNING, "schedule_archive_read_failed", error=type(exc).__name__, detail=str(exc)[:200])
                return {"status": "failed", "error": type(exc).__name__, "restored_slices": 0}
            restored = 0
            for sl in slices:
                try:
                    payload = json.loads(sl["payload"] or "{}")
                    self.store.upsert_programmes(payload.get("programmes") or [])
                    self.store.upsert_episodes(payload.get("episodes") or [])
                    self.store.record_coverage(sl["kind"], sl["country"], sl["schedule_date"], "complete", items=int(sl["items"] or 0))
                    restored += 1
                except (ValueError, TypeError, KeyError):
                    log(logger, logging.WARNING, "schedule_archive_slice_invalid", date=sl.get("schedule_date"))
            self._hydrated[key] = (time.monotonic(), restored == 0)
        return {"status": "restored" if restored else "empty", "restored_slices": restored}

    def ensure_period(self, rng, prev=None, limit: int = 5) -> dict:
        """Backfill never-ingested schedule dates for a reporting period (and its comparison period), a few per request.

        Dates in the future beyond TVmaze's published horizon are not requested. Bounded so one page view cannot trigger
        an unbounded crawl; repeated views converge on full coverage.
        """
        from datetime import timedelta
        horizon = utcnow().date() + timedelta(days=30)
        results = []
        remaining = limit
        for r in (rng, prev):
            if r is None or remaining <= 0:
                continue
            end = min(r.end, horizon)
            if end < r.start:
                continue
            self.hydrate_range(r.start.isoformat(), end.isoformat())   # free and shared: before spending TVmaze requests
            res = self.syncer.ensure_range(r.start.isoformat(), end.isoformat(), remaining)
            remaining -= res["fetched_days"]
            results.append({"start": r.start.isoformat(), "end": end.isoformat(), "fetched_days": res["fetched_days"],
                            "missing_days": res["missing_days"] - res["fetched_days"], "status": res["status"]})
        return {"periods": results, "bounded_to_days": limit}

    def ensure_population(self) -> None:
        """Load ONS population in the background the first time it is needed (never blocks a read)."""
        s = self.settings
        if not s.ons_enabled or self.store.get_meta("population_loaded_at"):
            return
        if self._last_ons_attempt is not None and time.monotonic() - self._last_ons_attempt < 600:
            return
        self._last_ons_attempt = time.monotonic()

        def load() -> None:
            try:
                refresh_population(self)
            except Exception:  # noqa: S110 - already logged and recorded as the provider's connection_failed state
                pass

        threading.Thread(target=load, name="ons-load", daemon=True).start()

    def ensure_rankings(self) -> None:
        """Keep this instance's Netflix rankings in step with the shared BigQuery copy.

        Serverless instances start empty, so the warehouse is the single source of truth: an empty instance retries
        every minute, a populated one re-checks every 30 minutes (another instance may have loaded a newer week).
        """
        sink = self.pipeline.sink
        if not self.settings.netflix_enabled or sink is None or not hasattr(sink, "read_rankings"):
            return
        have = bool(self.ext.rankings(source=platform.RANKINGS_SOURCE, weeks=1))
        if self._rankings_lock.locked():
            # A sync is in flight. A request with nothing to show waits for it (a cold instance would otherwise answer
            # concurrent visitors with an empty panel); one that already has data just carries on.
            if not have and self._rankings_lock.acquire(timeout=20):
                self._rankings_lock.release()
            return
        wait = 1800 if have else 60
        if self._last_rankings_sync is not None and time.monotonic() - self._last_rankings_sync < wait:
            return
        if not self._rankings_lock.acquire(blocking=False):      # lost a race with another request that is now syncing
            if not have and self._rankings_lock.acquire(timeout=20):
                self._rankings_lock.release()
            return
        try:
            self._last_rankings_sync = time.monotonic()
            rows = sink.read_rankings(platform.RANKINGS_SOURCE, weeks=1)
            if rows:
                self.ext.replace_rankings(rows)
            self.rankings_error = None
        except Exception as exc:  # recorded as a provider state; the last good local copy keeps being served
            self.rankings_error = type(exc).__name__
            log(logger, logging.WARNING, "rankings_warehouse_read_failed", error=self.rankings_error)
        finally:
            self._rankings_lock.release()

    def store_rankings_in_warehouse(self, rows: list[dict]) -> dict:
        sink = self.pipeline.sink
        if sink is None or not hasattr(sink, "write_rankings"):
            return {"status": "disabled"}
        try:
            return {"status": "success", "rows": sink.write_rankings(rows)}
        except Exception as exc:
            log(logger, logging.WARNING, "rankings_warehouse_write_failed", error=type(exc).__name__)
            return {"status": "failed", "error": type(exc).__name__}

    def provider_status(self) -> dict:
        self.ensure_population()
        self.ensure_rankings()
        # Warm TVmaze and YouTube too (both are rate-limited read-through calls). Otherwise a cold serverless instance reports
        # "connecting" until some data endpoint happens to be served by that same instance.
        for warm in (self.ensure_fresh, self.youtube.ensure_polled):
            try:
                warm()
            except Exception as exc:  # status must always render; each adapter records its own failure state
                log(logger, logging.WARNING, "provider_warmup_failed", step=getattr(warm, "__name__", "?"), error=type(exc).__name__)
        providers = self.providers.build(self)
        return {"providers": providers, "overall": self.providers.overall(providers), "audience_reason": audience_reason(providers),
                "generated_at": iso(utcnow()),
                "note": "States describe each source's connection. YouTube livestream viewers are platform-reported and are never UK television audience."}

    def start_background(self) -> None:
        s = self.settings
        if s.youtube_enabled and s.youtube_api_key and s.youtube_poll_background and self.poller is None:
            self.poller = BackgroundPoller(self.youtube, s.youtube_poll_seconds)
            self.poller.start()

    def stop_background(self) -> None:
        if self.poller:
            self.poller.stop()
            self.poller = None

    # -- reads --------------------------------------------------------------------------
    def schedule(self, **kw) -> dict:
        self.ensure_fresh()
        rows, total = self.store.schedule(**kw)
        tz = self.settings.timezone
        return {"items": [episode_out(r, tz) for r in rows], "total": total,
                "limit": kw.get("limit"), "offset": kw.get("offset"), "timezone": tz,
                "source": ATTRIBUTION, "synced": self.sync_info()}

    def programmes(self, **kw) -> dict:
        self.ensure_fresh()
        rows, total = self.store.programmes(**kw)
        return {"items": [programme_out(r) for r in rows], "total": total, "limit": kw.get("limit"),
                "offset": kw.get("offset"), "source": ATTRIBUTION, "synced": self.sync_info()}

    def programme(self, programme_id: int) -> dict | None:
        self.ensure_fresh()
        local = self.store.programme(programme_id)
        key = f"detail:{programme_id}"
        live = self.cache.get(key)
        live_source = "cache"
        if live is None:
            try:
                live = self._live_detail(programme_id)
                self.cache.set(key, live)
                live_source = "live"
            except NotFound:
                if not local:
                    return None
                live, live_source = None, "unavailable"
            except (UpstreamError, ValidationError):
                live = self.cache.get_stale(key)
                live_source = "stale-cache" if live else "unavailable"
        if not local and not live:
            return None
        base = programme_out(local) if local else live["programme"]
        tz = self.settings.timezone
        return {**base, "scheduled_episodes": [episode_out({**e, "programme_name": base["programme_name"]}, tz)
                                               for e in (local or {}).get("scheduled_episodes", [])],
                "episodes": (live or {}).get("episodes", []), "cast": (live or {}).get("cast", []),
                "images": (live or {}).get("images", []), "detail_source": live_source,
                "source": ATTRIBUTION}

    def _live_detail(self, programme_id: int) -> dict:
        """One embedded request (episodes, cast, images) instead of four; the catalogue also persists what it returns."""
        res = self.catalogue.get("show", programme_id, embed=["episodes", "cast", "images"])
        data = res["data"]
        show = Show.model_validate(data)
        prog = programme_row(show, iso(utcnow()))
        prog.pop("_has_channel")
        emb = data.get("_embedded") or {}
        episodes, cast, images = emb.get("episodes"), emb.get("cast"), emb.get("images")
        return {"programme": programme_out({**prog, "genres": prog["genres"]}),
                "episodes": [{"episode_id": e.get("id"), "episode_title": e.get("name"), "season": e.get("season"),
                              "number": e.get("number"), "broadcast_utc": e.get("airstamp"), "runtime": e.get("runtime"),
                              "source_url": e.get("url")} for e in (episodes or [])[:500] if isinstance(e, dict)],
                "cast": [{"person": (c.get("person") or {}).get("name"), "character": (c.get("character") or {}).get("name"),
                          "image": ((c.get("person") or {}).get("image") or {}).get("medium")}
                         for c in (cast or [])[:50] if isinstance(c, dict)],
                "images": [{"type": i.get("type"), "main": i.get("main"),
                            "url": (i.get("resolutions") or {}).get("original", {}).get("url")}
                           for i in (images or [])[:30] if isinstance(i, dict)]}

    def search(self, q: str) -> dict:
        try:
            res = self.catalogue.get("search_shows", q=q)
            items = []
            for hit in res["data"] if isinstance(res["data"], list) else []:
                try:
                    show = Show.model_validate(hit.get("show"))
                except (ValidationError, AttributeError):
                    continue
                row = programme_row(show, iso(utcnow()))
                row.pop("_has_channel")
                items.append({**programme_out(row), "score": hit.get("score")})
            mode = {"live": "live", "cache": "cache", "stale": "stale-cache"}[res["meta"]["state"]]
            return {"items": items, "total": len(items), "source": ATTRIBUTION, "source_mode": mode}
        except (UpstreamError, ValidationError):
            rows, total = self.store.programmes(q=q, limit=25)
            return {"items": [programme_out(r) for r in rows], "total": total, "source": ATTRIBUTION,
                    "source_mode": "local-fallback"}

    def networks(self) -> dict:
        self.ensure_fresh()
        return {"items": self.store.networks(), "source": ATTRIBUTION}

    def streaming_platforms(self) -> list[dict]:
        return self.store.platforms()

    def genres(self) -> dict:
        self.ensure_fresh()
        return {"items": self.store.genre_counts(), "source": ATTRIBUTION}

    # -- monitoring ---------------------------------------------------------------------
    def sync_info(self) -> dict:
        last = self.store.last_success()
        age = None
        if last and last.get("finished_at"):
            age = int((utcnow() - datetime.fromisoformat(last["finished_at"].replace("Z", "+00:00"))
                       ).total_seconds())
        return {"last_successful_sync": last["finished_at"] if last else None, "age_seconds": age,
                "refresh_interval_seconds": self.settings.refresh_interval,
                "stale": age is None or age > 2 * self.settings.refresh_interval}

    def summary(self) -> dict:
        self.ensure_fresh()
        now = iso(utcnow())
        metrics = self.store.summary(now)
        req = self.store.request_stats()
        runs = self.store.run_stats()
        sync = self.sync_info()
        return {
            "generated_at": now, "timezone": self.settings.timezone,
            "metrics": {
                "total_programmes": metrics["programmes"], "scheduled_episodes": metrics["episodes"],
                "tv_episodes": metrics["tv_episodes"], "streaming_episodes": metrics["streaming_episodes"],
                "active_networks": metrics["networks"], "streaming_platforms": metrics["streaming_platforms"],
                "average_programme_rating": metrics["average_rating"],
                "rated_programmes": metrics["rated_programmes"],
                "upcoming_broadcasts": metrics["upcoming_broadcasts"],
                "api_availability_pct": req["availability"], "api_latency_avg_ms": req["avg_latency_ms"],
                "api_latency_p95_ms": req["p95_latency_ms"], "ingestion_success_rate_pct": runs["success_rate"],
                "data_freshness_seconds": sync["age_seconds"], "failed_api_requests": req["failed"],
                "api_requests": req["requests"],
            },
            "genre_distribution": self.store.genre_counts()[:15],
            "broadcasts_by_hour": self.store.by_hour(),
            "networks": self.store.networks()[:15],
            "platforms": self.store.platforms()[:15],
            "rating_notice": "Programme ratings are TVmaze community scores (0-10). They are not "
                             "audience viewing figures.",
            "audience_datasets": self.audience_datasets(),
            "sync": sync, "source": ATTRIBUTION,
        }

    def status(self) -> dict:
        s = self.settings
        req = self.store.request_stats()
        runs = self.store.runs(10)
        degraded = bool(runs and runs[0]["status"] in ("failed", "partial"))
        upstream = ("disabled" if not s.tvmaze_enabled else "unknown" if not req["requests"] else
                    "degraded" if req["requests"] and req["failed"] / req["requests"] > 0.2 else "connected")
        return {"service": "media-streaming-data-platform", "version": "0.3.0",
                "status": "degraded" if degraded else "ok", "upstream": {"provider": "TVmaze", "state": upstream,
                                                                         **req},
                "sync": self.sync_info(), "ingestion": self.store.run_stats(), "recent_runs": [
                    {k: r[k] for k in ("run_id", "started_at", "finished_at", "trigger", "mode", "status",
                                       "programmes", "episodes", "rejected", "duplicates", "served_from_cache")}
                    for r in runs],
                "recent_requests": self.store.recent_requests(15),
                "cache": {"hits": self.cache.hits, "misses": self.cache.misses, "ttl_seconds": s.cache_ttl},
                "config": {"country": s.country, "timezone": s.timezone, "tvmaze_enabled": s.tvmaze_enabled,
                           "refresh_interval_seconds": s.refresh_interval, "dashboard_public": s.dashboard_public,
                           "bigquery_enabled": self.pipeline.sink is not None,
                           "demo_mode_available": s.demo_mode_enabled, "news_enabled": s.news_enabled,
                           "brandfetch_enabled": bool(s.brandfetch_enabled and s.brandfetch_client_id)},
                "uptime_seconds": int((utcnow() - self.started_at).total_seconds())}

    def audience_datasets(self) -> list[dict]:
        datasets = audience.datasets(self.settings)
        have = {o["source"]: o for o in self.ext.observation_sources()}
        for d in datasets:
            d["rows_loaded"] = sum(v["rows"] for k, v in have.items() if k.lower().startswith(d["provider"].lower()))
        return datasets

    def readiness(self) -> dict:
        try:
            counts = self.store.counts()
            return {"ready": True, "database": "ok", "has_data": counts["tv_programmes"] > 0}
        except Exception:
            return {"ready": False, "database": "unavailable", "has_data": False}


_service: TVService | None = None


def get_service() -> TVService:
    global _service
    if _service is None:
        _service = TVService(Settings.from_env())
    return _service


def _ext_client(svc: TVService, key: str, base: str) -> "sources.TVmazeClient":
    if key not in svc.source_clients:
        svc.source_clients[key] = sources.other_client(svc.settings, base, sleep=time.sleep)
    return svc.source_clients[key]


def refresh_population(svc: TVService) -> dict:
    svc.providers.syncing("ons", True)
    try:
        rows = sources.fetch_population(_ext_client(svc, "ons", sources.ONS_API))
        svc.ext.replace_population(rows)
        svc.analytics.ext.store.set_meta("population_loaded_at", iso(utcnow()))
        year = rows[0]["year"] if rows else None
        svc.providers.report("ons", "connected", f"Mid-year population estimates for {year} loaded.", ok=True)
        return {"status": "success", "rows": len(rows), "year": year}
    except Exception as exc:
        log(logger, logging.WARNING, "ons_refresh_failed", error=type(exc).__name__)
        svc.providers.report("ons", "connection_failed", "The ONS API could not be reached or returned unexpected data. Retrying automatically.", ok=False)
        raise
    finally:
        svc.providers.syncing("ons", False)


def refresh_rankings(svc: TVService, open_lines=None) -> dict:
    rows = sources.fetch_netflix_uk(open_lines) if open_lines else sources.fetch_netflix_uk()
    svc.ext.replace_rankings(rows)
    return {"status": "success", "rows": len(rows), "warehouse": svc.store_rankings_in_warehouse(rows)}


def refresh_youtube(svc: TVService) -> dict:
    s = svc.settings
    if not (s.youtube_enabled and s.youtube_api_key and s.youtube_video_ids):
        return {"status": "disabled", "rows": 0}
    rows = sources.fetch_youtube(_ext_client(svc, "yt", sources.YOUTUBE_API), s.youtube_api_key, list(s.youtube_video_ids))
    return {"status": "success", "rows": svc.ext.upsert_observations(rows)}


def import_audience(svc: TVService, text: str, source: str, classification: str, measurement_type: str) -> dict:
    rows, rejected = sources.parse_audience_csv(text, source, classification, measurement_type)
    stored = svc.ext.upsert_observations(rows) if rows else 0
    return {"status": "success" if rows else "empty", "imported": stored, "rejected": rejected}
