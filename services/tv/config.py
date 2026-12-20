"""Runtime configuration read from environment variables (never from files in the repo)."""
import logging
import os
from dataclasses import dataclass, field

log = logging.getLogger("tv.config")
_PLACEHOLDERS = {"[sensitive]", "<sensitive>", "[redacted]"}   # written by `vercel env pull` for values it will not export
_warned: set[str] = set()


def _env(name: str, default: str | None = None) -> str | None:
    """os.getenv that treats a Vercel placeholder as unset, so a masked value never becomes a real setting or secret."""
    value = os.getenv(name)
    if value is not None and value.strip().lower() in _PLACEHOLDERS:
        if name not in _warned:
            _warned.add(name)
            log.warning("env_placeholder_ignored", extra={"variable": name, "hint": "value is a Vercel placeholder; unset it in this shell or set a real value"})
        return default
    return default if value is None else value


def _bool(name: str, default: bool) -> bool:
    value = _env(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(_env(name, default)))
    except ValueError:
        return default


def _default_db() -> str:
    explicit = os.getenv("SQLITE_PATH")
    serverless = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
    if explicit and not (serverless and explicit != ":memory:" and not explicit.startswith("/tmp/")):  # nosec B108
        return explicit
    if explicit:
        # Serverless filesystems are read-only except /tmp; a path copied from a local .env would 500 every request.
        log.warning("sqlite_path_ignored", extra={"hint": "SQLITE_PATH is outside /tmp on a serverless host; using /tmp/events.db"})
    # Vercel's filesystem is read-only except /tmp (ephemeral, per instance).
    return "/tmp/events.db" if serverless else "var/events.db"  # nosec B108 - serverless scratch space


def _production() -> bool:
    """True on the deployed hosts. Local development never writes to shared production storage unless asked to."""
    return bool(os.getenv("VERCEL_ENV") == "production" or os.getenv("AWS_LAMBDA_FUNCTION_NAME") or os.getenv("K_SERVICE"))


def _serverless() -> bool:
    return bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME") or os.getenv("K_SERVICE") and os.getenv("YOUTUBE_SERVERLESS"))


@dataclass(frozen=True)
class Settings:
    tvmaze_url: str = "https://api.tvmaze.com"
    country: str = "GB"
    tvmaze_enabled: bool = True
    refresh_interval: int = 3600
    request_timeout: int = 30
    max_retries: int = 3
    max_backoff_seconds: int = 30               # ceiling for one retry wait, including a server-sent Retry-After
    max_wait_seconds: int = 45                  # total time one upstream call may spend sleeping between retries
    schedule_archive_bucket: str = ""           # S3 bucket holding per-day schedule slices; empty disables the shared archive
    schedule_archive_url: str = ""              # origin of the backend that owns the S3 archive (Vercel reaches S3 through it)
    schedule_archive_prefix: str = "tv/schedule/"
    schedule_archive_region: str = "eu-west-2"
    archive_writes: bool = False                # write slices to the warehouse; on by default only on deployed hosts
    cache_ttl: int = 3600
    timezone: str = "Europe/London"
    dashboard_public: bool = True
    admin_auth_required: bool = True
    barb_enabled: bool = False
    youtube_enabled: bool = False
    netflix_enabled: bool = False
    db_path: str = "var/events.db"
    rate_limit_per_minute: int = 120
    upstream_requests_per_10s: int = 15
    cors_origins: tuple[str, ...] = ()
    bigquery_dataset: str = ""
    lazy_refresh: bool = True
    demo_mode_enabled: bool = False
    youtube_video_ids: tuple[str, ...] = ()
    ons_enabled: bool = True
    youtube_poll_seconds: int = 60              # livestream concurrent-viewer polling (floor 30 s)
    youtube_daily_quota: int = 10_000           # Google's default Data API quota; polling pauses at 90 %
    youtube_discovery_seconds: int = 300        # cheap discovery via each channel's uploads playlist (1 unit)
    youtube_search_seconds: int = 10_800        # costly search.list discovery (100 units) for long-running streams
    youtube_search_enabled: bool = True         # search.list costs 100 units; off by default on serverless (state is per-instance)
    youtube_poll_background: bool = False       # background thread (local / Cloud Run); serverless polls on read instead
    history_retention_days: int = 35            # raw livestream samples; daily roll-ups are kept indefinitely
    # Secrets come from the environment / a secrets manager only.
    admin_api_key: str = field(default="", repr=False)
    operator_api_key: str = field(default="", repr=False)
    cron_secret: str = field(default="", repr=False)
    schedule_archive_key: str = field(default="", repr=False)   # opens only the archive routes; shared by the hosts that use the archive
    youtube_api_key: str = field(default="", repr=False)
    bigquery_credentials_json: str = field(default="", repr=False)   # service-account key JSON; only for hosts without ADC (e.g. Vercel)
    updates_max_refresh: int = 25               # entities re-fetched per /updates sync run (the rest stay queued)
    index_pages_per_run: int = 2                # /shows and /people index pages ingested per run (resumable)
    brandfetch_enabled: bool = False
    news_enabled: bool = True
    brandfetch_client_id: str = ""  # public by design (it appears in image URLs); not a secret
    brandfetch_api_url: str = "https://cdn.brandfetch.io"

    @classmethod
    def from_env(cls) -> "Settings":
        origins = tuple(o.strip() for o in _env("CORS_ORIGINS", "").split(",") if o.strip())
        return cls(
            tvmaze_url=_env("TVMAZE_API_URL", cls.tvmaze_url).rstrip("/"),
            country=_env("TVMAZE_COUNTRY", cls.country).upper(),
            tvmaze_enabled=_bool("TVMAZE_ENABLED", True),
            refresh_interval=_int("TVMAZE_REFRESH_INTERVAL", 3600, 60),
            request_timeout=_int("API_REQUEST_TIMEOUT", 30, 1),
            max_retries=_int("API_MAX_RETRIES", 3),
            max_backoff_seconds=_int("API_MAX_BACKOFF", 30, 1),
            max_wait_seconds=_int("API_MAX_WAIT", 45, 1),
            schedule_archive_bucket=_env("SCHEDULE_ARCHIVE_S3_BUCKET", "").strip(),
            schedule_archive_url=_env("SCHEDULE_ARCHIVE_URL", "").strip().rstrip("/"),
            schedule_archive_prefix=_env("SCHEDULE_ARCHIVE_PREFIX", "tv/schedule/").strip().lstrip("/"),
            schedule_archive_region=_env("SCHEDULE_ARCHIVE_REGION", "eu-west-2"),
            archive_writes=_bool("SCHEDULE_ARCHIVE_WRITES", _production()),
            cache_ttl=_int("API_CACHE_TTL", 3600),
            timezone=_env("APP_TIMEZONE", cls.timezone),
            dashboard_public=_bool("DASHBOARD_PUBLIC", True),
            admin_auth_required=_bool("ADMIN_AUTH_REQUIRED", True),
            barb_enabled=_bool("BARB_ENABLED", False),
            youtube_enabled=_bool("YOUTUBE_ENABLED", False),
            netflix_enabled=_bool("NETFLIX_ENABLED", False),
            db_path=_default_db(),
            rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 120, 1),
            upstream_requests_per_10s=_int("TVMAZE_RATE_LIMIT_PER_10S", 15, 1),
            cors_origins=origins,
            bigquery_dataset=_env("BIGQUERY_TV_DATASET", ""),
            lazy_refresh=_bool("TV_LAZY_REFRESH", True),
            demo_mode_enabled=_bool("DEMO_MODE_ENABLED", False),
            youtube_video_ids=tuple(v.strip() for v in _env("YOUTUBE_VIDEO_IDS", "").split(",") if v.strip()),
            youtube_api_key=_env("YOUTUBE_API_KEY", "").strip(),
            bigquery_credentials_json=_env("BIGQUERY_CREDENTIALS_JSON", "").strip(),
            ons_enabled=_bool("ONS_ENABLED", True),
            youtube_poll_seconds=_int("YOUTUBE_REFRESH_INTERVAL", 60, 30),
            youtube_daily_quota=_int("YOUTUBE_DAILY_QUOTA", 10_000, 100),
            youtube_discovery_seconds=_int("YOUTUBE_DISCOVERY_INTERVAL", 300, 60),
            youtube_search_seconds=_int("YOUTUBE_SEARCH_INTERVAL", 10_800, 600),
            youtube_poll_background=_bool("YOUTUBE_POLL_BACKGROUND", not _serverless()),
            youtube_search_enabled=_bool("YOUTUBE_SEARCH_DISCOVERY", not _serverless()),
            history_retention_days=_int("HISTORY_RETENTION_DAYS", 35, 7),
            updates_max_refresh=_int("TVMAZE_UPDATES_MAX_REFRESH", 25, 1),
            index_pages_per_run=_int("TVMAZE_INDEX_PAGES_PER_RUN", 2, 1),
            brandfetch_enabled=_bool("BRANDFETCH_ENABLED", False),
            news_enabled=_bool("NEWS_ENABLED", True),
            brandfetch_client_id=_env("BRANDFETCH_CLIENT_ID", "").strip(),
            brandfetch_api_url=_env("BRANDFETCH_API_URL", "https://cdn.brandfetch.io").rstrip("/"),
            admin_api_key=_env("ADMIN_API_KEY", ""),
            operator_api_key=_env("OPERATOR_API_KEY", ""),
            cron_secret=_env("CRON_SECRET", ""),
            schedule_archive_key=_env("SCHEDULE_ARCHIVE_KEY", "").strip(),
        )
