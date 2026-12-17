"""Reusable dashboard components, design tokens and the provisioning form."""

import tomllib
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
import yaml

from catalog.manifest import DataProduct
from catalog.policy import default_policy
from catalog.provisioning import Status
from catalog.validation import validate_document
from dashboard.adapters import Measurement, unavailable
from dashboard.adapters.local import Probe, api_measurements, event_measurements, freshness
from dashboard.components.data_tables import filter_frame, paginate, sort_frame
from dashboard.components.provisioning_form import FormValues, build_document
from dashboard.components.status_indicators import KIND, STATUS, status_text, style_for
from dashboard.components.validation_messages import issues_markdown
from dashboard.theme import tokens

ROOT = Path(__file__).resolve().parents[1]
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


# Design tokens and theme -------------------------------------------------------------------

def test_theme_config_matches_tokens():
    config = tomllib.loads((ROOT / ".streamlit/config.toml").read_text())
    light, dark = config["theme"]["light"], config["theme"]["dark"]
    assert light["primaryColor"] == dark["primaryColor"] == tokens.PRIMARY
    assert (light["backgroundColor"], light["secondaryBackgroundColor"], light["textColor"],
            light["borderColor"]) == (tokens.LIGHT.background, tokens.LIGHT.surface,
                                      tokens.LIGHT.text, tokens.LIGHT.border)
    assert (dark["backgroundColor"], dark["secondaryBackgroundColor"], dark["textColor"],
            dark["borderColor"]) == (tokens.DARK.background, tokens.DARK.surface,
                                     tokens.DARK.text, tokens.DARK.border)
    assert light["chartCategoricalColors"] == list(tokens.CHART_COLOURS_LIGHT)
    assert dark["chartCategoricalColors"] == list(tokens.CHART_COLOURS_DARK)
    for colour in ("green", "orange", "red", "blue", "gray"):
        assert light[f"{colour}TextColor"] == tokens.TEXT_ON_LIGHT[colour]
        assert dark[f"{colour}TextColor"] == tokens.TEXT_ON_DARK[colour]
    assert config["theme"]["baseRadius"] == f"{tokens.RADIUS_PX}px"


@pytest.mark.parametrize("palette,text", [(tokens.LIGHT, tokens.TEXT_ON_LIGHT),
                                          (tokens.DARK, tokens.TEXT_ON_DARK)])
def test_text_colours_meet_wcag_aa(palette, text):
    assert tokens.contrast_ratio(palette.text, palette.background) >= 4.5
    assert tokens.contrast_ratio(palette.text, palette.surface) >= 4.5
    for name, colour in text.items():
        for background in (palette.background, palette.surface):
            assert tokens.contrast_ratio(colour, background) >= 4.5, (name, colour, background)


@pytest.mark.parametrize("palette,colours", [(tokens.LIGHT, tokens.CHART_COLOURS_LIGHT),
                                             (tokens.DARK, tokens.CHART_COLOURS_DARK)])
def test_chart_colours_meet_non_text_contrast(palette, colours):
    for colour in colours:
        assert tokens.contrast_ratio(colour, palette.surface) >= 3
        assert tokens.contrast_ratio(colour, palette.background) >= 3


def test_white_on_primary_button_meets_aa():
    assert tokens.contrast_ratio("#FFFFFF", tokens.PRIMARY) >= 4.5
    assert tokens.contrast_ratio("#FFFFFF", tokens.PRIMARY_HOVER) >= 4.5


# Status, measurements and adapters -----------------------------------------------------------

def test_every_status_has_text_icon_and_description():
    assert set(STATUS) == set(Status)
    for style in [*STATUS.values(), *KIND.values()]:
        assert style.label and style.icon and style.description
    assert status_text("pending_approval") == "Pending approval"
    assert style_for("not-a-status").label == "Unknown"


def test_measurement_display():
    assert Measurement("x", 1234).display() == "1,234"
    assert Measurement("x", 12.5, unit="ms").display() == "12.5 ms"
    assert Measurement("x", 99.9, "target", unit="%").display() == "99.9%"
    assert Measurement("x", 3.0, unit="min").display() == "3 min"
    missing = unavailable("x", "not configured")
    assert not missing.available and missing.display() == "—" and missing.note


def test_local_measurements_never_invent_values():
    empty = {"ready": False, "events": 0, "pending": 0, "rejected": 0, "latest_event": None}
    assert all(not m.available for m in event_measurements(empty).values())
    assert not freshness(empty).available
    data = {"ready": True, "events": 10, "pending": 2, "rejected": 1,
            "latest_event": "2026-01-01T12:00:00+00:00"}
    measured = event_measurements(data)
    assert measured["received"].value == 13 and measured["received"].synthetic
    age = freshness(data, now=datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc))
    assert age.value == 30.0 and age.unit == "min"
    down = api_measurements(Probe(False, None, datetime.now(timezone.utc)))
    assert down["liveness"].value == "Unreachable" and not down["latency"].available
    up = api_measurements(Probe(True, 4.2, datetime.now(timezone.utc)))
    assert up["latency"].display() == "4.2 ms" and "not a measured availability" in up["latency"].note


# Tables ------------------------------------------------------------------------------------

FRAME = pd.DataFrame({"name": ["Beta", "alpha", "gamma", "delta"],
                      "owner": ["a", "b", "a", "c"], "size": [3, 1, 2, 4]})


def test_filter_sort_and_paginate():
    assert list(filter_frame(FRAME, "ALP")["name"]) == ["alpha"]
    assert list(filter_frame(FRAME, "", {"owner": ["a"]})["name"]) == ["Beta", "gamma"]
    assert list(filter_frame(FRAME, "zzz")["name"]) == []
    assert list(sort_frame(FRAME, "name")["name"]) == ["alpha", "Beta", "delta", "gamma"]
    assert list(sort_frame(FRAME, "size", descending=True)["size"]) == [4, 3, 2, 1]
    assert sort_frame(FRAME, "missing").equals(FRAME)
    page, pages = paginate(FRAME, 2, 3)
    assert pages == 2 and list(page["name"]) == ["delta"]
    assert paginate(FRAME, 99, 3)[0].equals(page)  # clamped to the last page
    assert paginate(FRAME.iloc[0:0], 1, 10)[1] == 1


# Provisioning form ---------------------------------------------------------------------------

def test_form_builds_a_valid_manifest_with_derived_names():
    values = FormValues(name="playback-quality", owner="data-engineering",
                        description="QoE", domain="media", readers=["data-analysts"])
    document = build_document(values)
    result = validate_document(document, default_policy())
    assert result.ok, result.issues
    infra = result.product.spec.infrastructure
    assert infra.bigquery.dataset == "playback_quality"
    assert infra.pubsub.topic == "playback-quality-events"
    assert infra.monitoring and infra.iam  # always on
    assert "storage" not in document["spec"]["infrastructure"]


def test_form_round_trips_an_existing_product():
    product = DataProduct.model_validate(
        yaml.safe_load((ROOT / "catalogue/products/audience-analytics.yaml").read_text()))
    rebuilt = DataProduct.model_validate(build_document(FormValues.from_product(product)))
    assert rebuilt == product


def test_form_errors_are_reported_by_the_backend():
    values = FormValues(name="Bad Name", owner="data-engineering", bigquery=False, pubsub=False)
    result = validate_document(build_document(values), default_policy())
    assert {"metadata.name", "spec.infrastructure"} <= {i.location for i in result.errors}
    assert "Fix:" in issues_markdown(result.errors)


# Rendering with AppTest ----------------------------------------------------------------------

def test_components_render():
    def app():
        from catalog.provisioning import Status
        from catalog.validation import Issue
        from dashboard.adapters import Measurement, unavailable
        from dashboard.components.config_preview import yaml_preview
        from dashboard.components.deployment_logs import log_viewer
        from dashboard.components.metric_cards import metric_row
        from dashboard.components.states import empty_state, error_state, not_configured
        from dashboard.components.status_indicators import status_badge
        from dashboard.components.validation_messages import render_issues

        metric_row([Measurement("Processed", 5, synthetic=True), unavailable("Backlog", "n/a"),
                    Measurement("Target", 99.9, "target", unit="%"),
                    Measurement("Cost", 1, "estimate"), Measurement("Fifth", 1)])
        status_badge(Status.ACTIVE)
        render_issues([Issue("metadata.name", "bad", "fix it"),
                       Issue("metadata.domain", "missing", "add it", "warning")])
        empty_state("Nothing here", "Do something.")
        error_state("Failed", "Detail.", "Retry.")
        not_configured("GitHub Actions", ("PLATFORM_GITHUB_REPOSITORY",))
        yaml_preview("a: 1\n", file_name="a.yaml", key="k")
        log_viewer("password=hunter2 ok")

    at = AppTest.from_function(app).run()
    assert not at.exception
    assert [m.label for m in at.metric] == ["Processed", "Backlog", "Target", "Cost", "Fifth"]
    assert at.metric[1].value == "—"
    assert "1 problem(s) to fix" in at.error[0].value and "fix it" in at.error[0].value
    assert "1 recommendation(s)" in at.warning[0].value
    assert "GitHub Actions is not configured" in at.info[0].value
    assert any("hunter2" not in c.value and "[REDACTED]" in c.value for c in at.code)
    assert at.code[0].language == "yaml"
