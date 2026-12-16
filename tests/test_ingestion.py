from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from pipelines.local_worker import drain
from services.ingestion.main import create_app
from services.ingestion.store import SQLitePublisher, connect


@pytest.fixture
def event():
    return {"event_id": str(uuid4()), "event_type": "playback_ended", "viewer_id": "synthetic-1",
            "programme_id": "show-1", "device_type": "web", "region": "London",
            "timestamp": "2026-01-01T12:00:00Z", "watch_seconds": 60}


@pytest.fixture
def local(tmp_path):
    path = str(tmp_path / "events.db")
    with TestClient(create_app(SQLitePublisher(path))) as client:
        yield client, path


def test_end_to_end(local, event):
    client, path = local
    assert client.get("/healthz").status_code == 200
    assert client.post("/v1/events", json=event).status_code == 202
    assert drain(path) == (1, 0)
    with connect(path) as db:
        assert db.execute("SELECT watch_seconds FROM viewing_events").fetchone() == (60,)
        assert db.execute("SELECT count(*) FROM inbox").fetchone() == (0,)


def test_replay_is_idempotent(local, event):
    client, path = local
    for _ in range(2):
        assert client.post("/v1/events", json=event).status_code == 202
        drain(path)
    with connect(path) as db:
        assert db.execute("SELECT count(*) FROM viewing_events").fetchone() == (1,)


@pytest.mark.parametrize("change", [{"watch_seconds": -1}, {"timestamp": "2026-01-01T00:00:00"},
    {"event_type": "unknown"}, {"schema_version": 2}, {"email": "unexpected@example.com"}])
def test_invalid_event(local, event, change):
    client, path = local
    assert client.post("/v1/events", json=event | change).status_code == 422
    assert drain(path) == (0, 0)


def test_publisher_failure(event):
    class Broken:
        def publish(self, event):
            raise RuntimeError("internal details")
    with TestClient(create_app(Broken())) as client:
        response = client.post("/v1/events", json=event)
        assert response.status_code == 503
        assert "internal details" not in response.text


def test_corrupt_inbox(local):
    _, path = local
    with connect(path) as db:
        db.execute("INSERT INTO inbox VALUES (?, ?)", ("broken", "not json"))
    assert drain(path) == (0, 1)
    with connect(path) as db:
        assert db.execute("SELECT reason FROM rejected_events").fetchone() == ("invalid event contract",)
