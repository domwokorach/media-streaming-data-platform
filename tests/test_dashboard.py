from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dashboard.navigation import PAGES
from dashboard.queries import api_healthy, filters, quality_checks, snapshot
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


def test_streamlit_theme_ships_in_the_dashboard_image():
    # Colours are checked against dashboard/theme/tokens.py in tests/test_components.py.
    assert "COPY .streamlit" in (ROOT / "Dockerfile.dashboard").read_text()      # the theme must ship in the image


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
# Multipage dashboard (Streamlit AppTest) ---------------------------------------------------



PAGE_KEYS = [spec.key for spec in PAGES]


def _populate(path: str, count: int = 6) -> None:
    base = {"viewer_id": "synthetic-1", "programme_id": "show-1", "device_type": "web",
            "region": "London", "timestamp": "2026-01-01T12:00:00Z"}
    with TestClient(create_app(SQLitePublisher(path))) as client:
        for index in range(count):
            kind = ["playback_started", "playback_ended", "playback_error"][index % 3]
            event = base | {"event_id": str(uuid4()), "event_type": kind,
                            "watch_seconds": 60 if kind == "playback_ended" else 0}
            assert client.post("/v1/events", json=event).status_code == 202
    drain(path)


def _app(tmp_path, monkeypatch, events_db: str | None = None):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SQLITE_PATH", events_db or str(tmp_path / "missing.db"))
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "platform.db"))
    monkeypatch.setenv("DASHBOARD_API_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("PLATFORM_MODE", raising=False)
    return AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=60)


def _open(at, key: str):
    from streamlit.util import calc_hash

    at.run()
    at._page_hash = calc_hash(key)  # st.Page hashes its url_path
    return at.run()


@pytest.mark.parametrize("key", PAGE_KEYS)
def test_every_page_renders_without_data(key, tmp_path, monkeypatch):
    at = _open(_app(tmp_path, monkeypatch), key)
    assert not at.exception, [e.value for e in at.exception]
    assert not (tmp_path / "missing.db").exists()  # pages never create the event store


@pytest.mark.parametrize("key", ["overview", "pipelines", "analytics", "observability"])
def test_data_pages_render_with_events(key, tmp_path, monkeypatch):
    db = str(tmp_path / "events.db")
    _populate(db)
    at = _open(_app(tmp_path, monkeypatch, db), key)
    assert not at.exception, [e.value for e in at.exception]


def test_navigation_has_every_page_with_registered_icons():
    from dashboard.components.icons import NAMES

    titles = [spec.title for spec in PAGES]
    assert titles == ["Overview", "Data Products", "Self-Service", "Infrastructure", "Pipelines",
                      "Analytics", "Observability", "Deployments", "CI/CD", "Security",
                      "Governance", "Cost Management", "Documentation", "Settings",
                      "Component Gallery"]
    assert all(spec.icon in NAMES for spec in PAGES)
    assert [s.key for s in PAGES if s.dev_only] == ["component-gallery"]


def test_component_gallery_is_hidden_in_production(tmp_path, monkeypatch):
    at = _app(tmp_path, monkeypatch)
    monkeypatch.setenv("PLATFORM_MODE", "production")
    at.run()
    assert not at.exception
    assert "Acting as (demo, unauthenticated)" not in [s.label for s in at.sidebar.selectbox]
    from dashboard.context import settings

    assert settings().dev_tools is False


def test_overview_shows_measured_counts_and_unavailable_integrations(tmp_path, monkeypatch):
    db = str(tmp_path / "events.db")
    _populate(db)
    at = _open(_app(tmp_path, monkeypatch, db), "overview")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Events processed"] == "6"
    assert metrics["Registered data products"] == "1"
    assert metrics["API liveness"] == "Unreachable"
    assert metrics["Pub/Sub backlog"] == "—" and metrics["Active incidents"] == "—"


def test_self_service_is_read_only_until_an_identity_is_chosen(tmp_path, monkeypatch):
    at = _open(_app(tmp_path, monkeypatch), "self-service")
    at.text_input(key="form-name").set_value("playback-quality").run()
    at.selectbox(key="form-owner").set_value("data-engineering").run()
    submit = next(b for b in at.button if b.label == "Submit provisioning request")
    assert submit.disabled  # viewer
    at.sidebar.selectbox(key="demo_identity").set_value("riley.scientist").run()
    submit = next(b for b in at.button if b.label == "Submit provisioning request")
    assert submit.disabled  # not a member of data-engineering
    at.sidebar.selectbox(key="demo_identity").set_value("alex.engineer").run()
    submit = next(b for b in at.button if b.label == "Submit provisioning request")
    assert not submit.disabled
    assert any(c.language == "yaml" and "playback_quality" in c.value for c in at.code)


def test_self_service_shows_inline_validation(tmp_path, monkeypatch):
    at = _open(_app(tmp_path, monkeypatch), "self-service")
    at.text_input(key="form-name").set_value("Bad Name").run()
    assert any("metadata.name" in e.value and "Fix:" in e.value for e in at.error)
    at.text_input(key="form-name").set_value("audience-analytics").run()
    assert any("already exists" in e.value for e in at.error)


def test_quality_checks(tmp_path):
    db = str(tmp_path / "events.db")
    assert quality_checks(db) == []
    _populate(db)
    checks = {c["check"]: c for c in quality_checks(db)}
    assert all(c["passed"] for c in checks.values())
    assert checks["Required fields present"]["rows_checked"] == 6


def _seed_requests(platform_db):
    from catalog.manifest import compact_document, compact_yaml
    from catalog.policy import default_policy
    from catalog.provisioning import Identity, ProvisioningService
    from catalog.registry import load_catalogue, products

    svc = ProvisioningService(default_policy(), platform_db, products(load_catalogue()))
    engineer, approver = Identity("alex.engineer"), Identity("casey.platform")
    pending = svc.submit(svc.create(compact_yaml(compact_document("pending-one")), engineer).id,
                         engineer)
    approved = svc.create(compact_yaml(compact_document("approved-one")), engineer)
    svc.submit(approved.id, engineer)
    svc.approve(approved.id, approver)
    svc.dry_run(approved.id, engineer)
    return pending, approved


def test_requests_tab_offers_actions_by_role(tmp_path, monkeypatch):
    pending, _ = _seed_requests(tmp_path / "platform.db")
    at = _open(_app(tmp_path, monkeypatch), "self-service")
    labels = {b.label for b in at.button}
    assert "Approve" not in labels  # viewers see no actions
    at.sidebar.selectbox(key="demo_identity").set_value("casey.platform").run()
    next(s for s in at.selectbox if s.label == "Review request").set_value(pending.id).run()
    labels = {b.label for b in at.button}
    assert {"Approve", "Request changes"} <= labels and "Withdraw" not in labels
    at.sidebar.selectbox(key="demo_identity").set_value("alex.engineer").run()
    labels = {b.label for b in at.button}
    assert "Approve" not in labels and "Withdraw" in labels


def test_approver_sees_notifications_and_deployments_page(tmp_path, monkeypatch):
    _seed_requests(tmp_path / "platform.db")
    at = _open(_app(tmp_path, monkeypatch), "deployments")
    assert not at.exception
    assert any("Dry run" in str(df.value.get("mode", "")) for df in at.dataframe)
    assert any("No infrastructure was changed" in c.value for c in at.code)
    at.sidebar.selectbox(key="demo_identity").set_value("casey.platform").run()
    assert any("waiting for your approval" in m.value for m in at.sidebar.markdown)


def test_catalogue_detail_panel(tmp_path, monkeypatch):
    at = _open(_app(tmp_path, monkeypatch), "data-products")
    next(b for b in at.button if b.label == "Details").click().run()
    assert not at.exception
    assert any(s.value == "audience-analytics" for s in at.subheader)
    assert any(c.language == "yaml" and "dataset: audience_analytics" in c.value for c in at.code)
    text = " ".join(m.value for m in at.markdown)
    assert "No deployment evidence recorded" in text and "proposed targets" in text


def test_confirmation_dialogs_drive_the_backend(tmp_path, monkeypatch):
    from catalog.policy import default_policy
    from catalog.provisioning import ProvisioningService

    _, approved = _seed_requests(tmp_path / "platform.db")
    at = _open(_app(tmp_path, monkeypatch), "self-service")
    at.sidebar.selectbox(key="demo_identity").set_value("alex.engineer").run()
    next(s for s in at.selectbox if s.label == "Review request").set_value(approved.id).run()
    next(b for b in at.button if b.label == "Decommission").click().run()
    # The dialog states environment, resources, impact and authorisation.
    text = " ".join(m.value for m in at.markdown)
    assert "**Environment:** `dev`" in text and "Required authorisation" in text
    confirm = next(b for b in at.button if b.label == "Request decommissioning")
    assert confirm.disabled  # until the product name is typed
    next(t for t in at.text_input if t.label.startswith("Type")).set_value("approved-one")
    next(t for t in at.text_area if t.label == "Reason").set_value("replaced").run()
    next(b for b in at.button if b.label == "Request decommissioning").click().run()
    assert not at.exception
    svc = ProvisioningService(default_policy(), tmp_path / "platform.db")
    assert svc.get(approved.id).status == "decommissioning"
