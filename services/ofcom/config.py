"""Ofcom pipeline settings. Read from the environment only; no credential is ever a setting."""
import os
from dataclasses import dataclass

from services.tv.config import _bool, _env, _int


def on_lambda() -> bool:
    return bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def _default_cache_dir() -> str:
    # Lambda and Vercel have a read-only filesystem except /tmp (ephemeral, per instance).
    return "/tmp/ofcom-cache" if os.getenv("VERCEL") or on_lambda() else "var/ofcom"  # nosec B108 - serverless scratch space


def _prefix(name: str) -> str:
    value = _env(name, "").strip().lstrip("/")
    return value if not value or value.endswith("/") else value + "/"


@dataclass(frozen=True)
class OfcomSettings:
    enabled: bool = True
    bucket: str = "media-streaming-ofcom-data"
    region: str = "eu-west-2"
    # Local development only (an `aws login` / SSO profile). Ignored on Lambda, where the execution role supplies credentials.
    profile: str = ""
    cache_dir: str = "var/ofcom"
    # Optional shared cache of processed analytics in the same bucket (e.g. "processed/"). Empty = disk cache only.
    processed_prefix: str = ""
    # Barb weekly viewing summary: the raw CSV and (optionally) durable processed copies of every imported period.
    barb_object: str = "barb/raw/Weekly-Viewing-Summary-Report.csv"
    barb_prefix: str = ""
    check_interval: int = 3600       # seconds between S3 HEAD change checks; the 73 MB file is only re-read when its ETag changes
    lazy_refresh: bool = True        # check/refresh on read (serverless friendly); false = only the CLI / refresh endpoint ingest
    max_workbook_bytes: int = 25 * 1024 * 1024   # Excel workbooks are loaded into memory: refuse anything larger
    stale_after_days: int = 400      # Ofcom publishes annually; a source object untouched this long is flagged

    @classmethod
    def from_env(cls) -> "OfcomSettings":
        return cls(
            enabled=_bool("OFCOM_ENABLED", True),
            bucket=_env("OFCOM_S3_BUCKET", cls.bucket).strip(),
            region=_env("OFCOM_AWS_REGION", _env("AWS_REGION", _env("AWS_DEFAULT_REGION", cls.region))).strip(),
            profile="" if on_lambda() else _env("OFCOM_AWS_PROFILE", "").strip(),
            cache_dir=_env("OFCOM_CACHE_DIR", _default_cache_dir()),
            processed_prefix=_prefix("OFCOM_PROCESSED_PREFIX"),
            barb_object=_env("OFCOM_BARB_KEY", cls.barb_object).strip().lstrip("/"),
            barb_prefix=_prefix("OFCOM_BARB_PREFIX"),
            check_interval=_int("OFCOM_CHECK_INTERVAL", 3600, 60),
            lazy_refresh=_bool("OFCOM_LAZY_REFRESH", True),
            stale_after_days=_int("OFCOM_STALE_AFTER_DAYS", 400, 1),
        )
