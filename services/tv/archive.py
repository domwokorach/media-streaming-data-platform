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


def build_archive(settings):
    if not settings.schedule_archive_bucket:
        return None
    try:
        return S3ScheduleArchive(settings.schedule_archive_bucket, settings.schedule_archive_prefix, settings.schedule_archive_region)
    except Exception as exc:     # boto3 missing or misconfigured: run without the shared archive
        log.warning("schedule_archive_unavailable", extra={"error": type(exc).__name__})
        return None
