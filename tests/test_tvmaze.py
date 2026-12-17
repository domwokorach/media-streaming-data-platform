from dashboard.queries import tv_schedule
from pipelines import tvmaze

ITEM = {"id": 1, "name": "Ep 1", "season": 1, "number": 2, "airdate": "2026-12-17",
        "airtime": "20:00", "airstamp": "2026-12-17T20:00:00+00:00", "runtime": 30,
        "show": {"id": 9, "name": "Show", "genres": ["Drama", "Comedy"],
                 "network": {"name": "BBC One"}, "rating": {"average": 7.5}}}


def test_normalise_prefers_network_then_web_channel():
    row = tvmaze.normalise(ITEM, "GB", "t")
    assert row["channel"] == "BBC One" and row["genres"] == "Drama,Comedy"
    web = {**ITEM, "show": {"id": 2, "name": "S", "webChannel": {"name": "iPlayer"}}}
    assert tvmaze.normalise(web, "GB", "t")["channel"] == "iPlayer"
    assert tvmaze.normalise({"id": None, "show": {}}, "GB", "t") is None


def test_ingest_is_idempotent_and_readable(tmp_path, monkeypatch):
    db = str(tmp_path / "e.db")
    monkeypatch.setattr(tvmaze, "fetch_schedule", lambda *a, **k: [ITEM])
    assert tvmaze.ingest(db) == 1 and tvmaze.ingest(db) == 1
    data = tv_schedule(db)
    assert len(data["rows"]) == 1
    assert data["channels"] == [{"channel": "BBC One", "broadcasts": 1}]
    assert {g["genre"] for g in data["genres"]} == {"Drama", "Comedy"}


def test_disabled_skips_fetch(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMAZE_ENABLED", "false")
    monkeypatch.setattr(tvmaze, "fetch_schedule", lambda *a, **k: 1 / 0)
    assert tvmaze.ingest(str(tmp_path / "e.db")) == 0


def test_tv_schedule_absent_table(tmp_path):
    from services.ingestion.store import connect
    path = str(tmp_path / "e.db")
    connect(path).close()
    assert tv_schedule(path)["ready"] is False
