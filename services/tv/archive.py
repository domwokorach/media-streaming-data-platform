"""Shared archive of fetched schedule days, so a cold serverless instance can rebuild its SQLite store without re-asking TVmaze.

One S3 object per (kind, country, date): ``<prefix><kind>/<country>/<YYYY-MM-DD>.json``. Writing the same day again replaces it,
so the newest fetch wins and concurrent instances cannot corrupt each other. Credentials are never handled here: boto3 resolves
the Lambda execution role in production or a named profile locally.
"""
import json
import logging
import re

log = logging.getLogger("tv.archive")
_PART = re.compile(r"^[A-Za-z0-9_-]{1,16}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class S3ScheduleArchive:
    def __init__(self, bucket: str, prefix: str = "tv/schedule/", region: str = "eu-west-2", client=None):
        self.bucket, self.prefix = bucket, prefix if prefix.endswith("/") else prefix + "/"
        if client is None:
            import boto3
            from botocore.config import Config
            client = boto3.Session(region_name=region).client(
                "s3", config=Config(retries={"max_attempts": 3, "mode": "standard"}, connect_timeout=5, read_timeout=20))
        self.client = client

    def _key(self, kind: str, country: str, day: str) -> str:
        if not (_PART.match(kind) and _PART.match(country) and _DATE.match(day)):
            raise ValueError("invalid archive key part")
        return f"{self.prefix}{kind}/{country}/{day}.json"

    def write_schedule_slices(self, slices: list[dict]) -> int:
        for sl in slices:
            body = json.dumps({k: sl[k] for k in ("kind", "country", "schedule_date", "items", "fetched_at", "payload")}).encode()
            self.client.put_object(Bucket=self.bucket, Key=self._key(sl["kind"], sl["country"], sl["schedule_date"]),
                                   Body=body, ContentType="application/json")
        return len(slices)

    def read_schedule_slices(self, date_from: str, date_to: str, kinds=(("tv", "GB"), ("streaming", "GB"), ("streaming", "GLOBAL"))) -> list[dict]:
        out = []
        for kind, country in kinds:
            paginator = self.client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket, Prefix=f"{self.prefix}{kind}/{country}/"):
                for obj in page.get("Contents", []):
                    day = obj["Key"].rsplit("/", 1)[-1][:-len(".json")]
                    if not (_DATE.match(day) and date_from <= day <= date_to):
                        continue
                    out.append(json.loads(self.client.get_object(Bucket=self.bucket, Key=obj["Key"])["Body"].read()))
        return out


class ArchiveError(Exception):
    pass


class HttpScheduleArchive:
    """Archive reached through the backend that holds the S3 role (the Lambda Function URL), authenticated with a dedicated archive key.

    Vercel has no AWS credentials by design; this keeps it that way. Reads and writes are chunked to stay inside the 4.5 MB
    request/response limit of serverless functions.
    """
    READ_DAYS = 7
    WRITE_SLICES = 12

    def __init__(self, origin: str, api_key: str, opener=None, timeout: float = 25):
        if not origin.startswith("https://") or not api_key:
            raise ValueError("SCHEDULE_ARCHIVE_URL must be https and a key must be set")
        self.origin, self.api_key, self.timeout = origin.rstrip("/"), api_key, timeout
        self._open = opener or self._urlopen

    @staticmethod
    def _urlopen(req, timeout):
        from urllib.error import HTTPError
        from urllib.request import urlopen
        try:
            with urlopen(req, timeout=timeout) as r:     # noqa: S310  # nosec B310 - https enforced in __init__
                return json.loads(r.read())
        except HTTPError as exc:       # the status and a short body say why (401 key, 413 size, 422 shape); never the request or its key
            raise ArchiveError(f"archive {req.get_method()} -> HTTP {exc.code}: {(exc.read() or b'')[:160].decode('utf-8', 'replace')}") from None

    def _call(self, path: str, body: dict | None = None) -> dict:
        from urllib.request import Request
        req = Request(f"{self.origin}/api/v1/ingestion/s3/schedule{path}", method="POST" if body is not None else "GET",
                      data=json.dumps(body).encode() if body is not None else None,
                      headers={"X-API-Key": self.api_key, "Content-Type": "application/json", "Accept": "application/json"})
        return self._open(req, self.timeout)

    def write_schedule_slices(self, slices: list[dict]) -> int:
        for i in range(0, len(slices), self.WRITE_SLICES):
            self._call("", {"slices": slices[i:i + self.WRITE_SLICES]})
        return len(slices)

    def read_schedule_slices(self, date_from: str, date_to: str) -> list[dict]:
        from datetime import date, timedelta
        start, end, out = date.fromisoformat(date_from), date.fromisoformat(date_to), []
        while start <= end:
            stop = min(start + timedelta(days=self.READ_DAYS - 1), end)
            out += self._call(f"?date_from={start.isoformat()}&date_to={stop.isoformat()}")["slices"]
            start = stop + timedelta(days=1)
        return out


def build_archive(settings):
    try:
        if settings.schedule_archive_url:
            return HttpScheduleArchive(settings.schedule_archive_url, settings.schedule_archive_key)
    except Exception as exc:
        log.warning("schedule_archive_unavailable", extra={"error": type(exc).__name__})
        return None
    if not settings.schedule_archive_bucket:
        return None
    try:
        return S3ScheduleArchive(settings.schedule_archive_bucket, settings.schedule_archive_prefix, settings.schedule_archive_region)
    except Exception as exc:     # boto3 missing or misconfigured: run without the shared archive
        log.warning("schedule_archive_unavailable", extra={"error": type(exc).__name__})
        return None
