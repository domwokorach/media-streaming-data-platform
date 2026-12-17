"""Component Gallery (development only): UI components and the Material Symbols registry."""

import os

import pandas as pd
import streamlit as st

from catalog.provisioning import Status
from catalog.validation import Issue
from dashboard.adapters import Measurement, unavailable
from dashboard.components.config_preview import yaml_preview
from dashboard.components.deployment_logs import log_viewer
from dashboard.components.icons import (
    FONT_FAMILIES,
    REGISTRY,
    SIZES_PX,
    google_fonts_stylesheet,
    icon,
    icon_html,
)
from dashboard.components.metric_cards import metric_row
from dashboard.components.states import empty_state, error_state, not_configured
from dashboard.components.status_indicators import STATUS, status_badge
from dashboard.components.validation_messages import render_issues
from dashboard.theme import tokens
from dashboard.views._common import header


def _icons() -> None:
    query = st.text_input("Search icons", placeholder="e.g. cloud", icon=icon("search"))
    category = st.selectbox("Category", ["All", *REGISTRY])
    rows = [(cat, name) for cat, names in REGISTRY.items() for name in names
            if (category in ("All", cat)) and query.lower() in name]
    if not rows:
        st.info("No registered icon matches.", icon=icon("info"))
        return
    st.caption(f"{len(rows)} icon(s). Copy the shortcode with the copy button on each block.")
    columns = st.columns(4)
    for index, (cat, name) in enumerate(rows):
        with columns[index % 4].container(border=True):
            st.markdown(f"### {icon(name)}")
            st.caption(f"{name} · {cat}")
            st.code(f'icon("{name}")', language="python")


def _variants() -> None:
    enabled = os.getenv("PLATFORM_ICON_FONTS") == "google"
    st.markdown("Native Streamlit icons always use **Material Symbols Rounded**. Custom HTML can "
                "use `icon_html()` for Outlined or Sharp styles, filled state, size, weight and "
                "colour.")
    if not enabled:
        st.info("Outlined and Sharp previews need the Google Fonts stylesheet. Set "
                "`PLATFORM_ICON_FONTS=google` to load it (the browser then contacts "
                "fonts.googleapis.com). Rounded previews below use the bundled font.",
                icon=icon("info"))
    a, b, c, d = st.columns(4)
    variant = a.selectbox("Style", list(FONT_FAMILIES), disabled=not enabled)
    size = b.selectbox("Size (px)", SIZES_PX, index=2)
    weight = c.select_slider("Weight", [100, 200, 300, 400, 500, 600, 700], value=400)
    fill = d.toggle("Filled")
    markup = " ".join(icon_html(n, label=n, variant=variant if enabled else "rounded", size=size,
                                weight=weight, fill=fill, colour=tokens.PRIMARY)
                      for n in ("database", "cloud", "rocket_launch", "verified", "warning"))
    head = google_fonts_stylesheet() if enabled else ""
    st.html(f"{head}<div style='display:flex;gap:16px;align-items:center'>{markup}</div>")
    st.code(icon_html("database", label="Database", size=size, weight=weight, fill=fill),
            language="html")


def _components() -> None:
    st.markdown("#### Status indicators")
    row = st.container(horizontal=True, gap="small")
    with row:
        for status in STATUS:
            status_badge(status)
    st.markdown("#### Metric cards")
    metric_row([Measurement("Measured", 1234, source="example", synthetic=True),
                Measurement("Proposed target", 99.9, "target", unit="%"),
                Measurement("Estimate", 42, "estimate", unit="GBP"),
                unavailable("Not available", "Integration not configured.")],
               icons=[icon("check_circle"), icon("rule"), icon("savings"), icon("cloud_off")])
    st.markdown("#### Validation messages")
    render_issues([Issue("metadata.name", "string does not match the naming convention",
                         "Use lowercase letters, digits and hyphens."),
                   Issue("metadata.description", "no description", "Describe the product.",
                         "warning")])
    st.markdown("#### States")
    left, right = st.columns(2)
    with left:
        empty_state("Empty state", "Explains why there is nothing and what to do next.")
    with right:
        error_state("Error state", "Something failed.", "Tell the user how to recover.")
    not_configured("Example integration", ("EXAMPLE_SETTING",))
    if st.button("Show loading indicator", icon=icon("progress_activity")):
        with st.spinner("Loading…"):
            import time

            time.sleep(1)
    st.markdown("#### YAML preview, copy and download")
    yaml_preview("apiVersion: platform/v1\nkind: DataProduct\n", file_name="example.yaml",
                 key="gallery-yaml")
    st.markdown("#### Deployment log")
    log_viewer("terraform apply\naccess_token=ya29.secret\nApply complete!", title="Example log")
    st.markdown("#### Data table")
    st.dataframe(pd.DataFrame({"status": [s.value for s in Status]}), hide_index=True)


def _tokens() -> None:
    rows = [("Primary", tokens.PRIMARY), ("Primary hover", tokens.PRIMARY_HOVER),
            ("Secondary", tokens.SECONDARY), ("Success", tokens.SUCCESS),
            ("Warning", tokens.WARNING), ("Error", tokens.ERROR), ("Information", tokens.INFO),
            ("Light background", tokens.LIGHT.background), ("Light surface", tokens.LIGHT.surface),
            ("Dark background", tokens.DARK.background), ("Dark surface", tokens.DARK.surface),
            ("Light text", tokens.LIGHT.text), ("Dark text", tokens.DARK.text),
            ("Light border", tokens.LIGHT.border), ("Dark border", tokens.DARK.border)]
    swatches = "".join(
        f"<div style='display:flex;align-items:center;gap:8px;margin:4px 0'>"
        f"<span style='width:24px;height:24px;border-radius:8px;background:{hex_};"
        f"border:1px solid #94A3B8' aria-hidden='true'></span><code>{hex_}</code> {name}</div>"
        for name, hex_ in rows)
    st.html(swatches)
    st.markdown(f"Spacing: {', '.join(map(str, tokens.SPACING_PX))} px · radius "
                f"{tokens.RADIUS_PX} px · icon sizes {', '.join(map(str, tokens.ICON_SIZES_PX))} px")


def render() -> None:
    header("component-gallery", "Reusable components, design tokens and the icon registry.")
    icons_tab, variants_tab, components_tab, tokens_tab = st.tabs(
        ["Icons", "Icon styles", "Components", "Design tokens"])
    with icons_tab:
        _icons()
    with variants_tab:
        _variants()
    with components_tab:
        _components()
    with tokens_tab:
        _tokens()
