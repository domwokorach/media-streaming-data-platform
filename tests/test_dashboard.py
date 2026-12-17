from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dashboard.queries import api_healthy, filters, snapshot
from pipelines.local_worker import drain
from services.ingestion.main import create_app
from services.ingestion.store import SQLitePublisher, connect

ROOT = Path(__file__).resolve().parents[1]


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / "missing.db"
    assert snapshot(str(path))["ready"] is False
    assert filters(str(path)) == {"regions": [], "devices": []}
    assert not path.exists()


def test_dashboard_aggregates_processed_events_and_filters(tmp_path):
    path = str(tmp_path / "events.db")
    base = {"viewer_id": "synthetic-1", "programme_id": "show-1", "device_type": "web",
            "region": "London", "timestamp": "2026-01-01T12:00:00Z"}
    with TestClient(create_app(SQLitePublisher(path))) as client:
        for changes in [
            {"event_type": "playback_started"}, {"event_type": "playback_started"},
            {"event_type": "playback_ended", "watch_seconds": 3600},
            {"event_type": "playback_error", "region": "Cardiff", "device_type": "mobile"},
            {"event_type": "ad_impression"},
        ]:
            event = base | changes | {"event_id": str(uuid4())}
            assert client.post("/v1/events", json=event).status_code == 202
        assert snapshot(path)["pending"] == 5
        assert snapshot(path)["events"] == 0
        assert drain(path) == (5, 0)
        pending = base | {"event_id": str(uuid4()), "event_type": "playback_started"}
        assert client.post("/v1/events", json=pending).status_code == 202
    db = connect(path)
    try:
        with db:
            db.execute("INSERT INTO rejected_events VALUES (?, ?)", ("bad", "invalid event contract"))
    finally:
        db.close()
    all_data = snapshot(path)
    assert (all_data["events"], all_data["viewers"], all_data["watch_seconds"], all_data["errors"], all_data["ads"]) == (5, 1, 3600, 1, 1)
    assert all_data["pending"] == all_data["rejected"] == 1
    assert all_data["programmes"][0]["viewers"] == 1
    assert all_data["timeline"][0]["events"] == 5
    assert len(all_data["recent"]) == 5
    assert filters(path) == {"regions": ["Cardiff", "London"], "devices": ["mobile", "web"]}
    filtered = snapshot(path, "Cardiff", "mobile")
    assert (filtered["events"], filtered["viewers"], filtered["errors"], filtered["pending"]) == (1, 0, 1, 1)
    assert snapshot(path, "' OR 1=1 --")["events"] == 0


def test_api_liveness_unavailable(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("connection refused")
    monkeypatch.setattr("dashboard.queries.urlopen", unavailable)
    assert api_healthy("http://127.0.0.1:8000") is False


def test_streamlit_theme_matches_web_design_tokens():
    import re
    import tomllib

    root = Path(__file__).resolve().parents[1]
    theme = tomllib.loads((root / ".streamlit" / "config.toml").read_text())["theme"]
    css = (root / "dashboard" / "web" / "tokens.css").read_text()
    light, dark = css.split("[data-theme=dark]")[0], css.split("[data-theme=dark]")[1]
    for mode, tokens in (("light", light), ("dark", dark)):
        for key, token in (("backgroundColor", "background"), ("secondaryBackgroundColor", "surface"), ("primaryColor", "primary"),
                           ("textColor", "text"), ("borderColor", "border")):
            assert re.search(rf"--{token}:{theme[mode][key]};", tokens, re.I), (mode, key)
    assert "COPY .streamlit" in (root / "Dockerfile.dashboard").read_text()      # the theme must ship in the image


def test_streamlit_style_source_keeps_icon_font_and_is_static_css():
    """Runs everywhere: reads the module text, so it does not need streamlit installed."""
    text = (ROOT / "dashboard" / "style.py").read_text()
    assert "stIconMaterial" in text and "Material Symbols" in text and "Inter" in text and "Roboto Mono" in text
    assert "<script" not in text.lower()


def test_streamlit_style_keeps_icon_font_and_is_static_css():
    pytest.importorskip("streamlit")       # dashboard extra; the source-level test above always runs
    from dashboard import style

    assert "stIconMaterial" in style.CSS and "Material Symbols" in style.CSS      # otherwise icons render as ligature words
    assert "Inter" in style.CSS and "Roboto Mono" in style.CSS
    assert "{" not in style.source.__doc__ and "<script" not in style.CSS.lower()
