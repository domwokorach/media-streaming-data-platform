import logging

from services.tv import config
from services.tv.config import Settings


def test_vercel_placeholder_is_treated_as_unset(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PUBLIC", "[SENSITIVE]")
    monkeypatch.setenv("ADMIN_AUTH_REQUIRED", "[SENSITIVE]")
    s = Settings.from_env()
    assert s.dashboard_public is True and s.admin_auth_required is True   # code defaults, not "not-true"


def test_placeholder_never_becomes_a_secret(monkeypatch):
    for name in ("ADMIN_API_KEY", "OPERATOR_API_KEY", "CRON_SECRET", "YOUTUBE_API_KEY", "BIGQUERY_CREDENTIALS_JSON"):
        monkeypatch.setenv(name, "[SENSITIVE]")
    s = Settings.from_env()
    assert not (s.admin_api_key or s.operator_api_key or s.cron_secret or s.youtube_api_key or s.bigquery_credentials_json)


def test_placeholder_warns_once(monkeypatch, caplog):
    monkeypatch.setattr(config, "_warned", set())
    monkeypatch.setenv("DASHBOARD_PUBLIC", "[SENSITIVE]")
    with caplog.at_level(logging.WARNING, logger="tv.config"):
        Settings.from_env()
        Settings.from_env()
    assert [r.message for r in caplog.records].count("env_placeholder_ignored") == 1


def test_real_values_are_unchanged(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PUBLIC", "false")
    monkeypatch.setenv("OPERATOR_API_KEY", "real-key")
    s = Settings.from_env()
    assert s.dashboard_public is False and s.operator_api_key == "real-key"


def test_serverless_ignores_a_read_only_sqlite_path(monkeypatch):
    from services.tv.config import Settings
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("SQLITE_PATH", "var/events.db")
    assert Settings.from_env().db_path == "/tmp/events.db"
    monkeypatch.setenv("SQLITE_PATH", "/tmp/custom.db")
    assert Settings.from_env().db_path == "/tmp/custom.db"
    monkeypatch.delenv("VERCEL")
    monkeypatch.setenv("SQLITE_PATH", "var/local.db")
    assert Settings.from_env().db_path == "var/local.db"
