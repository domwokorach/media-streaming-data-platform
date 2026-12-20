"""Processed-analytics cache: memory -> local disk -> (optional) the bucket's processed prefix.

Large source files are never downloaded to answer a request. A cached record is valid while the source object's fingerprint
(ETag + size) is unchanged; the fingerprint is checked with one S3 HEAD at most every `check_interval` seconds.
"""
import json
import logging
import os
import re
import tempfile
import threading
from pathlib import Path

from .s3 import OfcomSourceError, S3Source

log = logging.getLogger("ofcom.cache")
SCHEMA_VERSION = 1
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")      # registry ids only: never a path fragment


class AnalyticsCache:
    def __init__(self, directory: str, s3: S3Source | None = None, prefix: str = ""):
        self.dir = Path(directory)
        self.s3 = s3
        self.prefix = prefix
        self._mem: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _path(self, dataset_id: str) -> Path:
        """Cache file for a dataset id. The id is validated here as well as at the API, so no caller can reach outside the cache directory."""
        if not _ID.fullmatch(dataset_id):
            raise ValueError("invalid dataset id")
        base = self.dir.resolve()
        path = (base / f"{dataset_id}.json").resolve()
        if path.parent != base:
            raise ValueError("invalid dataset id")
        return path

    def get(self, dataset_id: str) -> dict | None:
        if not _ID.fullmatch(dataset_id):
            return None
        with self._lock:
            hit = self._mem.get(dataset_id)
        if hit:
            return hit
        record = self._read_disk(dataset_id) or self._read_remote(dataset_id)
        if record:
            with self._lock:
                self._mem[dataset_id] = record
        return record

    def put(self, record: dict) -> None:
        dataset_id = record["id"]
        with self._lock:
            self._mem[dataset_id] = record
        payload = json.dumps(record, separators=(",", ":"), ensure_ascii=False).encode()
        self._write_disk(dataset_id, payload)
        if self.s3 and self.prefix:
            try:
                self.s3.put_json_bytes(f"{self.prefix}{dataset_id}.json", payload)
            except OfcomSourceError as exc:        # the shared tier is an optimisation: never fail an ingestion because of it
                log.warning("processed_cache_write_failed", extra={"dataset": dataset_id, "code": exc.code})

    def touch(self, dataset_id: str, record: dict) -> None:
        """Persist an updated `checked_at` (source verified unchanged) on disk only: no S3 write for a timestamp."""
        with self._lock:
            self._mem[dataset_id] = record
        self._write_disk(dataset_id, json.dumps(record, separators=(",", ":"), ensure_ascii=False).encode())

    def forget(self) -> None:
        with self._lock:
            self._mem.clear()

    def _valid(self, record) -> bool:
        return isinstance(record, dict) and record.get("schema_version") == SCHEMA_VERSION and "id" in record

    def _read_disk(self, dataset_id: str) -> dict | None:
        try:
            record = json.loads(self._path(dataset_id).read_bytes())
        except (OSError, ValueError):
            return None
        return record if self._valid(record) else None

    def _write_disk(self, dataset_id: str, payload: bytes) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.dir, suffix=".tmp")
            with os.fdopen(fd, "wb") as f:
                f.write(payload)
            os.replace(tmp, self._path(dataset_id))          # atomic: readers never see a half-written file
        except OSError as exc:
            log.warning("cache_write_failed", extra={"dataset": dataset_id, "error": type(exc).__name__})

    def _read_remote(self, dataset_id: str) -> dict | None:
        if not (self.s3 and self.prefix):
            return None
        try:
            raw = self.s3.get_json_bytes(f"{self.prefix}{dataset_id}.json")
            record = json.loads(raw) if raw else None
        except (OfcomSourceError, ValueError):
            return None
        return record if self._valid(record) else None
