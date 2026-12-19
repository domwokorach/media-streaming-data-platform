"""New TVmaze settings and the .env.example contract."""
import re
from pathlib import Path

from services.tv.config import Settings

ROOT = Path(__file__).resolve().parents[1]


def test_bounded_ingestion_settings_default_and_clamp(monkeypatch):
    s = Settings.from_env()
    assert (s.updates_max_refresh, s.index_pages_per_run) == (25, 2)
    monkeypatch.setenv("TVMAZE_UPDATES_MAX_REFRESH", "7")
    monkeypatch.setenv("TVMAZE_INDEX_PAGES_PER_RUN", "0")
    s = Settings.from_env()
    assert (s.updates_max_refresh, s.index_pages_per_run) == (7, 1)          # floor of 1
    monkeypatch.setenv("TVMAZE_UPDATES_MAX_REFRESH", "nope")
    assert Settings.from_env().updates_max_refresh == 25


def test_every_documented_tvmaze_variable_is_read_by_the_application():
    documented = set(re.findall(r"^#?\s*((?:TVMAZE|API|TV|APP|DEMO)_[A-Z0-9_]+)=", (ROOT / ".env.example").read_text(), re.M))
    source = (ROOT / "services" / "tv" / "config.py").read_text()
    assert documented >= {"TVMAZE_ENABLED", "TVMAZE_API_URL", "TVMAZE_COUNTRY", "TVMAZE_REFRESH_INTERVAL", "TVMAZE_RATE_LIMIT_PER_10S",
                          "TV_LAZY_REFRESH", "API_REQUEST_TIMEOUT", "API_MAX_RETRIES", "API_CACHE_TTL", "APP_TIMEZONE", "DEMO_MODE_ENABLED"}
    for name in documented:
        assert f'"{name}"' in source, name


def test_existing_integration_variables_are_preserved():
    text = (ROOT / ".env.example").read_text()
    for name in ("YOUTUBE_API_KEY", "BIGQUERY_TV_DATASET", "NETFLIX_ENABLED", "BRANDFETCH_CLIENT_ID", "ADMIN_API_KEY", "OPERATOR_API_KEY", "CRON_SECRET"):
        assert name in text


def test_coverage_report_is_in_sync_with_the_code():
    import importlib.util
    spec = importlib.util.spec_from_file_location("rep", ROOT / "scripts" / "tvmaze_coverage_report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (ROOT / "docs" / "TVMAZE_COVERAGE.md").read_text() == mod.render()
