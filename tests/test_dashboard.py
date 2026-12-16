from uuid import uuid4

from fastapi.testclient import TestClient

from dashboard.queries import api_healthy, filters, snapshot
from pipelines.local_worker import drain
from services.ingestion.main import create_app
from services.ingestion.store import SQLitePublisher, connect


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
