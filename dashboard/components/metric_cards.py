"""Metric cards that always say whether a value is measured, a target, an estimate or missing."""

from collections.abc import Sequence

import streamlit as st

from dashboard.adapters import Measurement
from dashboard.components.status_indicators import kind_badge


def metric_card(measurement: Measurement, *, icon: str | None = None, delta: str | None = None,
                chart: Sequence[float] | None = None) -> None:
    help_text = " ".join(p for p in (measurement.note,
                                     f"Source: {measurement.source}." if measurement.source else "")
                         if p) or None
    with st.container(border=True):
        st.metric(measurement.label, measurement.display(), delta=delta, help=help_text,
                  icon=icon, chart_data=list(chart) if chart else None, chart_type="area")
        kind_badge(measurement)


MAX_PER_ROW = 4


def metric_row(measurements: Sequence[Measurement], icons: Sequence[str | None] = ()) -> None:
    """Rows of up to four cards; Streamlit stacks columns on narrow screens."""
    icons = list(icons) + [None] * (len(measurements) - len(icons))
    for start in range(0, len(measurements), MAX_PER_ROW):
        chunk = list(zip(measurements, icons))[start:start + MAX_PER_ROW]
        for column, (measurement, symbol) in zip(st.columns(MAX_PER_ROW), chunk):
            with column:
                metric_card(measurement, icon=symbol)
