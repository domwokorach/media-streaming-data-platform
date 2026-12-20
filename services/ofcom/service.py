"""Read-through service: serve processed analytics from the cache and re-ingest only when the S3 object changed."""
import logging
import threading
import time
from datetime import UTC, datetime

from .cache import AnalyticsCache
from .config import OfcomSettings
from .datasets import BY_ID, DATASETS, DatasetSpec
from .pipeline import ingest
from .s3 import OfcomSourceError, S3Source

log = logging.getLogger("ofcom.service")


class OfcomUnavailable(Exception):
    """No processed data can be served. `code` is safe to return to clients."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _parse(ts: str | None) -> float | None:
    try:
        return datetime.fromisoformat(ts).timestamp() if ts else None
    except ValueError:
        return None


class OfcomService:
    def __init__(self, settings: OfcomSettings | None = None, source: S3Source | None = None, cache: AnalyticsCache | None = None,
                 clock=time.time):
        self.settings = settings or OfcomSettings.from_env()
        self.source = source or S3Source(self.settings)
        self.cache = cache or AnalyticsCache(self.settings.cache_dir, self.source, self.settings.processed_prefix)
        self.clock = clock
        self._locks = {d.id: threading.Lock() for d in DATASETS}
        self._errors: dict[str, str] = {}

    # -- reads -------------------------------------------------------------------------------
    def spec(self, dataset_id: str) -> DatasetSpec:
        spec = BY_ID.get(dataset_id)
        if spec is None:
            raise KeyError(dataset_id)
        return spec

    def _due(self, record: dict) -> bool:
        checked = _parse(record.get("checked_at"))
        return checked is None or self.clock() - checked >= self.settings.check_interval

    def record(self, dataset_id: str) -> dict:
        """The processed record for a dataset. At most one S3 HEAD per `check_interval`; the file is re-read only if it changed."""
        spec = self.spec(dataset_id)
        if not self.settings.enabled:
            raise OfcomUnavailable("disabled")
        rec = self.cache.get(dataset_id)
        if rec and (not self._due(rec) or not self.settings.lazy_refresh):
            return rec
        if rec is None and not self.settings.lazy_refresh:
            raise OfcomUnavailable("not_ingested")
        with self._locks[dataset_id]:                  # single flight: concurrent requests share one check / ingestion
            rec = self.cache.get(dataset_id)
            if rec and not self._due(rec):
                return rec
            try:
                return self._check_or_ingest(spec, rec)[0]
            except OfcomSourceError as exc:
                self._errors[dataset_id] = exc.code
                log.warning("ofcom_source_unavailable", extra={"dataset": dataset_id, "code": exc.code})
                if rec:
                    return rec                        # serve the last good data; freshness() reports it as stale
                raise OfcomUnavailable(exc.code) from None

    def _check_or_ingest(self, spec: DatasetSpec, rec: dict | None, force: bool = False) -> tuple[dict, bool]:
        """(record, ingested). One HEAD; the object is read only when its fingerprint differs from the cached record's."""
        info = self.source.stat(spec.key)
        if rec and not force and rec["source"].get("fingerprint") == info.fingerprint:
            rec = {**rec, "checked_at": datetime.fromtimestamp(self.clock(), UTC).isoformat(timespec="seconds")}
            self.cache.touch(spec.id, rec)
            self._errors.pop(spec.id, None)
            return rec, False
        new = ingest(spec, self.source, self.settings.max_workbook_bytes, self.clock, info)
        self.cache.put(new)
        self._errors.pop(spec.id, None)
        return new, True

    def refresh(self, dataset_id: str | None = None, force: bool = False) -> list[dict]:
        """Operator / CLI / cron entry point: verify each dataset against S3 and re-ingest the ones that changed (or all if `force`)."""
        out = []
        for spec in ([self.spec(dataset_id)] if dataset_id else DATASETS):
            with self._locks[spec.id]:
                try:
                    rec, ingested = self._check_or_ingest(spec, self.cache.get(spec.id), force)
                    out.append({"id": spec.id, "result": "ingested" if ingested else "unchanged", "status": rec["status"]})
                except OfcomSourceError as exc:
                    self._errors[spec.id] = exc.code
                    out.append({"id": spec.id, "result": "error", "error": exc.code})
        return out

    # -- presentation helpers --------------------------------------------------------------------
    def freshness(self, rec: dict | None, dataset_id: str | None = None) -> dict:
        now = self.clock()
        if rec is None:
            return {"state": "unavailable", "ingested_at": None, "checked_at": None, "age_seconds": None, "checked_age_seconds": None,
                    "source_last_modified": None, "latest_year": None, "error": self._errors.get((dataset_id or ""))}
        ingested, checked = _parse(rec.get("ingested_at")), _parse(rec.get("checked_at"))
        error = self._errors.get(rec["id"])
        checked_age = None if checked is None else max(0, int(now - checked))
        modified = rec["source"].get("last_modified")
        old_source = (_parse(modified) is not None and now - _parse(modified) > self.settings.stale_after_days * 86400)
        # current = verified against S3 recently; stale = could not verify (S3 error or overdue); source_old = verified but the
        # object itself has not been replaced for a long time (Ofcom publishes annually, so this is informational).
        state = "stale" if error or checked_age is None or checked_age > 2 * self.settings.check_interval else "current"
        return {"state": state, "ingested_at": rec.get("ingested_at"), "checked_at": rec.get("checked_at"),
                "age_seconds": None if ingested is None else max(0, int(now - ingested)), "checked_age_seconds": checked_age,
                "source_last_modified": modified, "source_old": old_source,
                "latest_year": (rec.get("reporting_period") or {}).get("last"), "error": error}

    def meta(self, rec: dict) -> dict:
        issues = rec["schema"]["issues"]
        return {"dataset_id": rec["id"], "title": rec["title"], "sector": rec["sector"], "status": rec["status"],
                "attribution": rec["attribution"], "reporting_period": rec["reporting_period"],
                "freshness": self.freshness(rec), "unit_note": rec.get("unit_note", ""), "notes": rec.get("notes", []),
                "issues": {"errors": sum(i["level"] == "error" for i in issues), "warnings": sum(i["level"] == "warning" for i in issues)}}

    def summary(self, spec: DatasetSpec) -> dict:
        """Dataset card for the catalogue. Never triggers an ingestion: it reports what is cached and what is known."""
        rec = self.cache.get(spec.id) if self.settings.enabled else None
        base = {"id": spec.id, "key": spec.key, "format": spec.format, "sector": spec.sector, "title": spec.title,
                "description": spec.description, "expected_columns": [c.name for c in spec.columns]}
        if rec is None:
            return base | {"status": "not_ingested", "reporting_period": None, "freshness": self.freshness(None, spec.id),
                           "rows": None, "size_bytes": None, "attribution": None}
        return base | {"status": rec["status"], "reporting_period": rec["reporting_period"], "freshness": self.freshness(rec),
                       "rows": rec["schema"]["rows"], "size_bytes": rec["source"]["size_bytes"], "attribution": rec["attribution"],
                       "issues": self.meta(rec)["issues"]}
