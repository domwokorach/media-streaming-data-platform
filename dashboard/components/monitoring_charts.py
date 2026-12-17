"""Time-series and breakdown charts with a stated data source."""

import pandas as pd
import streamlit as st

from dashboard.components.icons import icon


def time_series(frame: pd.DataFrame, *, x: str, y: str | list[str], title: str, source: str,
                kind: str = "line", y_label: str | None = None) -> None:
    st.markdown(f"**{title}**")
    if frame.empty:
        st.caption(f"{icon('info')} No data yet. Source: {source}.")
        return
    chart = {"line": st.line_chart, "area": st.area_chart, "bar": st.bar_chart}[kind]
    chart(frame, x=x, y=y, y_label=y_label, height=240)
    st.caption(f"Source: {source}.")


def breakdown(frame: pd.DataFrame, *, x: str, y: str, title: str, source: str) -> None:
    time_series(frame, x=x, y=y, title=title, source=source, kind="bar")
