"""Incremental, resumable, bounded synchronisation with TVmaze.

* ``updates``  compares TVmaze's modification timestamps (/updates/shows|people) with what is stored and refreshes only
  entities that are held locally and have changed. Unknown ids are never downloaded here (detail is fetched on demand).
* ``index``    walks a paginated index (/shows, /people) a few pages per run, remembering its page cursor, so a large
  index is ingested gradually instead of in one burst.
* ``full_schedule`` ingests the UK-relevant part of /schedule/full (24 h upstream cache).
* ``ensure_range`` backfills schedule dates that have never been fetched, bounded per call.

Each run writes a ``tv_sync_log`` row and a checkpoint in ``tv_sync_state``; a rate-limited or failed run leaves its
unfinished work in the checkpoint for the next run.
"""
import logging
from datetime import date, timedelta

from pydantic import ValidationError

from . import validate as v
from .catalogue import RateLimited
from .client import NotFound, UpstreamError
from .logging_setup import log
from .timeutil import iso, utcnow

logger = logging.getLogger("tv.sync")
MAX_PENDING = 5000
MAX_ATTEMPTS = 5
MAX_LAZY_DATES = 7          # schedule dates fetched on demand per request
MAX_BACKFILL_DAYS = 31


class Syncer:
    def __init__(self, service):
        self.svc = service
        self.s = service.settings
        self.cat = service.catalogue
        self.db = self.cat.db
        self.store = service.store

    # -- /updates/* -------------------------------------------------------------------------------------
    def updates(self, resource: str = "shows", since: str | None = "day", max_refresh: int | None = None) -> dict:
        if resource not in ("shows", "people"):
            raise v.ParamError("resource must be shows or people")
        since = v.since(since)
        max_refresh = max(1, min(int(max_refresh or self.s.updates_max_refresh), 200))
        log_id = self.db.start_sync(resource, f"updates:{since or 'all'}")
        state = self.db.get_state(f"updates:{resource}")
        cursor = state["cursor"] or {"pending": [], "attempts": {}}
        pending: list[int] = list(cursor.get("pending", []))
        attempts: dict[str, int] = dict(cursor.get("attempts", {}))
        examined = unchanged = skipped = refreshed = errors = 0
        status = "success"
        try:
            feed = self.cat.fetch("updates_" + resource, since=since)[0]
        except UpstreamError as exc:
            self.db.finish_sync(log_id, "failed", errors=1, detail=str(exc)[:200])
            self.db.set_state(f"updates:{resource}", "", cursor, "failed", {"error": str(exc)[:200]})
            return {"resource": resource, "since": since, "status": "failed", "error": str(exc), "pending": len(pending)}
        if not isinstance(feed, dict):
            self.db.finish_sync(log_id, "failed", errors=1, detail="unexpected response shape")
            return {"resource": resource, "since": since, "status": "failed", "error": "unexpected response shape"}
        known = self.db.known_updated(resource)
        queued = set(pending)
        for raw_id, ts in feed.items():
            if not str(raw_id).isdigit() or not isinstance(ts, int):
                continue
            examined += 1
            sid = int(raw_id)
            if sid not in known:
                skipped += 1                     # not held locally: fetched on demand, never bulk-downloaded
            elif (known[sid] or 0) >= ts:
                unchanged += 1                   # stored modification time is current: no request needed
            elif sid not in queued and len(pending) < MAX_PENDING:
                pending.append(sid)
                queued.add(sid)
        done: list[int] = []
        for sid in pending[:max_refresh]:
            try:
                self.cat.fetch("show" if resource == "shows" else "person", sid)  # persists, upserts, logs the change
                refreshed += 1
                done.append(sid)
                attempts.pop(str(sid), None)
            except NotFound:
                self.db.log_change(resource[:-1], sid, "missing_upstream")
                done.append(sid)
            except RateLimited:
                status = "partial"
                errors += 1
                break                            # stop on the first 429: the rest stays queued for the next run
            except (UpstreamError, ValidationError) as exc:
                errors += 1
                n = attempts[str(sid)] = attempts.get(str(sid), 0) + 1
                if n >= MAX_ATTEMPTS:
                    self.db.log_change(resource[:-1], sid, "gave_up", detail=str(exc)[:120])
                    done.append(sid)
                status = "partial"
        pending = [p for p in pending if p not in set(done)]
        if pending:
            status = "partial" if status == "success" else status
        self.db.set_state(f"updates:{resource}", "", {"pending": pending, "attempts": attempts},
                          "idle" if not pending and status == "success" else status,
                          {"since": since, "last_feed_size": examined, "last_run": iso(utcnow())})
        self.db.finish_sync(log_id, status, examined=examined, refreshed=refreshed, skipped=skipped, unchanged=unchanged,
                            errors=errors, detail=f"pending={len(pending)}")
        log(logger, logging.INFO, "updates_sync", resource=resource, since=since, status=status, examined=examined,
            refreshed=refreshed, skipped_unknown=skipped, unchanged=unchanged, pending=len(pending), errors=errors)
        return {"resource": resource, "since": since, "status": status, "examined": examined, "refreshed": refreshed,
                "unchanged": unchanged, "skipped_unknown": skipped, "pending": len(pending), "errors": errors}

    # -- paginated indexes ------------------------------------------------------------------------------------
    def index(self, resource: str = "shows", max_pages: int | None = None) -> dict:
        if resource not in ("shows", "people"):
            raise v.ParamError("resource must be shows or people")
        max_pages = max(1, min(int(max_pages or self.s.index_pages_per_run), 10))
        name = "show_index" if resource == "shows" else "people_index"
        log_id = self.db.start_sync(resource, "index")
        state = self.db.get_state(f"index:{resource}")
        page = int((state["cursor"] or {}).get("page", 0))
        before = self._count(resource)
        fetched = errors = 0
        complete = False
        status = "success"
        for _ in range(max_pages):
            try:
                payload, _meta = self.cat.fetch(name, page=page)
            except NotFound:
                complete = True                  # TVmaze answers 404 past the last page
                break
            except UpstreamError as exc:
                errors += 1
                status = "partial" if fetched else "failed"
                log(logger, logging.WARNING, "index_page_failed", resource=resource, page=page, error=str(exc)[:120])
                break
            fetched += len(payload) if isinstance(payload, list) else 0
            page += 1
        after = self._count(resource)
        next_page = 0 if complete else page
        self.db.set_state(f"index:{resource}", "", {"page": next_page}, "complete" if complete else status,
                          {"completed_at": iso(utcnow()) if complete else (state["details"] or {}).get("completed_at"),
                           "last_run": iso(utcnow())})
        self.db.finish_sync(log_id, status, examined=fetched, refreshed=max(after - before, 0), skipped=0,
                            unchanged=max(fetched - max(after - before, 0), 0), errors=errors, detail=f"next_page={next_page}")
        return {"resource": resource, "status": status, "pages_fetched_to": page, "next_page": next_page, "complete": complete,
                "records_seen": fetched, "new_records": max(after - before, 0),
                "duplicates_prevented": max(fetched - max(after - before, 0), 0), "errors": errors}

    def _count(self, resource: str) -> int:
        c = self.db.counts()
        return c["tv_programmes"] if resource == "shows" else c["tv_people"]

    # -- /schedule/full --------------------------------------------------------------------------------------
    def full_schedule(self) -> dict:
        """Upcoming schedule (24 h upstream cache). Only entries whose channel is UK or global are stored."""
        from .pipeline import transform
        log_id = self.db.start_sync("schedule_full", "full")
        try:
            payload, meta = self.cat.fetch("schedule_full")
        except UpstreamError as exc:
            self.db.finish_sync(log_id, "failed", errors=1, detail=str(exc)[:200])
            return {"status": "failed", "error": str(exc)}
        today = utcnow().date().isoformat()
        items = [e for e in payload if isinstance(e, dict) and (e.get("airdate") or "") >= today] if isinstance(payload, list) else []
        uk, seen = {"tv": [], "streaming": []}, set()
        for e in items:
            show = (e.get("_embedded") or {}).get("show") or {}
            net, web = show.get("network") or {}, show.get("webChannel") or {}
            if net and (net.get("country") or {}).get("code") == "GB":
                uk["tv"].append(e)
            elif web and ((web.get("country") or {}).get("code") in ("GB", None)):
                uk["streaming"].append(e)
        now = iso(utcnow())
        stored = rejected = dups = 0
        for kind, rows in uk.items():
            part = transform(rows, kind, self.s.timezone, now, seen)
            self.store.upsert_programmes(list(part["programmes"].values()))
            stored += self.store.upsert_episodes(list(part["episodes"].values()))
            rejected += part["rejected"]
            dups += part["duplicates"]
        self.store.set_meta("full_schedule_loaded_at", now)
        self.db.finish_sync(log_id, "success", examined=len(items), refreshed=stored, skipped=len(items) - stored,
                            detail=f"rejected={rejected}")
        return {"status": "success", "upstream_entries": len(payload) if isinstance(payload, list) else 0,
                "future_entries": len(items), "stored_uk_or_global": stored, "duplicates": dups, "rejected": rejected,
                "cache": meta["state"], "note": "Only UK linear and UK/global streaming entries are stored."}

    # -- schedule coverage / backfill ----------------------------------------------------------------------------
    def ensure_range(self, start: str, end: str, limit: int = MAX_LAZY_DATES) -> dict:
        """Fetch schedule dates in [start, end] that have never been fetched (oldest first, bounded)."""
        s, e = date.fromisoformat(v.iso_date(start)), date.fromisoformat(v.iso_date(end, "end"))
        if e < s:
            raise v.ParamError("end must not be before start")
        cov = self.store.coverage(s.isoformat(), e.isoformat(), country=self.s.country)
        missing: list[str] = sorted({d for k in cov["kinds"].values() for d in k["missing"]})
        todo = missing[:limit]
        result = {"requested_days": cov["days"], "missing_days": len(missing), "fetched_days": 0, "status": "complete"}
        if todo and self.s.tvmaze_enabled:
            run = self.svc.refresh("range", "backfill", todo)
            result.update(fetched_days=len(todo) if run.get("status") in ("success", "partial") else 0,
                          run_status=run.get("status"))
        if len(missing) > len(todo):
            result["status"] = "partial"
        return {**result, "coverage": self.store.coverage(s.isoformat(), e.isoformat(), country=self.s.country)}

    def backfill(self, start: str, end: str) -> dict:
        s, e = date.fromisoformat(v.iso_date(start, "start_date")), date.fromisoformat(v.iso_date(end, "end_date"))
        if e < s or (e - s).days >= MAX_BACKFILL_DAYS:
            raise v.ParamError(f"range must be 1-{MAX_BACKFILL_DAYS} days (call repeatedly for longer history)")
        dates = [(s + timedelta(days=i)).isoformat() for i in range((e - s).days + 1)]
        return self.svc.refresh("api", "backfill", dates)

    def status(self) -> dict:
        return {"updates": {r: self.db.get_state(f"updates:{r}") for r in ("shows", "people")},
                "index": {r: self.db.get_state(f"index:{r}") for r in ("shows", "people")},
                "recent": self.db.sync_logs(15), "changes": self.db.changes(20),
                "coverage": self.store.coverage_bounds(), "counts": self.db.counts()}


    def monitoring(self) -> dict:
        """API monitoring: upstream connectivity is reported separately from whether data was actually ingested."""
        req = self.store.request_stats()
        breakdown = self.store.request_breakdown()
        runs = self.store.runs(1)
        last_ok = self.store.last_success()
        logs = self.db.sync_logs(50)
        cat_stats = {k: dict(val) for k, val in self.cat.stats.items()}
        hits = sum(x["hits"] for x in cat_stats.values())
        misses = sum(x["misses"] for x in cat_stats.values())
        totals = self.store.ingestion_totals()
        index_dups = sum(row["unchanged"] or 0 for row in logs if row["mode"] == "index")
        return {
            "upstream": {"state": ("disabled" if not self.s.tvmaze_enabled else "unknown" if not req["requests"] else
                                   "degraded" if req["failed"] / req["requests"] > 0.2 else "connected"),
                         "availability_pct": req["availability"], "avg_latency_ms": req["avg_latency_ms"],
                         "p95_latency_ms": req["p95_latency_ms"], "requests": req["requests"], "failed": req["failed"],
                         "rate_limited": breakdown["rate_limited"], "last_request_at": req["last_request_at"],
                         "budget_per_10s": self.s.upstream_requests_per_10s},
            "ingestion": {"last_run_status": runs[0]["status"] if runs else None,
                          "last_successful_sync": last_ok["finished_at"] if last_ok else None,
                          "records_ingested": {"programmes": totals["programmes"], "episodes": totals["episodes"]},
                          "duplicates_prevented": totals["duplicates"] + index_dups, "rejected": totals["rejected"],
                          "runs": totals["runs"]},
            "cache": {"hits": hits, "misses": misses, "hit_rate_pct": round(100 * hits / (hits + misses), 1) if hits + misses else None,
                      "stale_served": sum(x["stale"] for x in cat_stats.values()), "ttl_seconds": self.s.cache_ttl,
                      "by_endpoint": cat_stats},
            "endpoints": breakdown["endpoints"], "status_codes": breakdown["status_codes"],
            "coverage": self.store.coverage_bounds(), "sync": self.status(),
            "note": "Upstream connectivity (can TVmaze be reached?) is separate from ingestion (was data stored?). "
                    "Request and cache counters are per server instance.",
        }
