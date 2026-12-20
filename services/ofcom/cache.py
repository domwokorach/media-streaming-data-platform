"""Processed-analytics cache: memory -> local disk -> (optional) the bucket's processed prefix.

Large source files are never downloaded to answer a request. A cached record is valid while the source object's fingerprint
(ETag + size) is unchanged; the fingerprint is checked with one S3 HEAD at most every `check_interval` seconds.
"""
import json
import logging
import os
import tempfile
import threading
from pathlib import Path

from .datasets import BY_ID
from .s3 import OfcomSourceError, S3Source

log = logging.getLogger("ofcom.cache")
SCHEMA_VERSION = 1


class AnalyticsCache:
    def __init__(self, directory: str, s3: S3Source | None = None, prefix: str = ""):
        self.dir = Path(directory)
        self.s3 = s3
        self.prefix = prefix
        self._mem: dict[str, dict] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _name(dataset_id: str) -> str:
        """The cache file / object name for a dataset. It is the registry's own constant, looked up by id: a caller-supplied string is never
        used to build a path or key, so an unknown id (including '../x') cannot reach the filesystem or S3."""
        spec = BY_ID.get(dataset_id)
        if spec is None:
            raise ValueError("unknown dataset id")
        return f"{spec.id}.json"

    def _path(self, dataset_id: str) -> Path:
        return self.dir / self._name(dataset_id)

    def get(self, dataset_id: str) -> dict | None:
        if dataset_id not in BY_ID:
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
                self.s3.put_json_bytes(f"{self.prefix}{self._name(dataset_id)}", payload)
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
            raw = self.s3.get_json_bytes(f"{self.prefix}{self._name(dataset_id)}")
            record = json.loads(raw) if raw else None
        except (OfcomSourceError, ValueError):
            return None
        return record if self._valid(record) else None
