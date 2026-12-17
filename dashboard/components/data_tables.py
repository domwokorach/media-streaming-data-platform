"""Searchable, sortable and paginated tables for inventories and catalogues."""

import math
from collections.abc import Mapping, Sequence

import pandas as pd
import streamlit as st

from dashboard.components.icons import icon

PAGE_SIZES = (10, 25, 50)


def filter_frame(frame: pd.DataFrame, query: str = "",
                 filters: Mapping[str, Sequence[str]] | None = None) -> pd.DataFrame:
    """Case-insensitive substring search across all columns, plus exact multi-value filters."""
    result = frame
    for column, allowed in (filters or {}).items():
        if allowed:
            result = result[result[column].isin(allowed)]
    needle = query.strip().lower()
    if needle and not result.empty:
        text = result.astype(str).apply(lambda col: col.str.lower())
        result = result[text.apply(lambda row: row.str.contains(needle, regex=False).any(), axis=1)]
    return result


def sort_frame(frame: pd.DataFrame, column: str | None, descending: bool = False) -> pd.DataFrame:
    if not column or column not in frame.columns:
        return frame
    return frame.sort_values(column, ascending=not descending, kind="stable",
                             key=lambda s: s.astype(str).str.lower() if s.dtype == object else s)


def paginate(frame: pd.DataFrame, page: int, size: int) -> tuple[pd.DataFrame, int]:
    """Return one page (1-based, clamped) and the total page count."""
    pages = max(1, math.ceil(len(frame) / size))
    page = min(max(1, page), pages)
    return frame.iloc[(page - 1) * size: page * size], pages


def data_table(frame: pd.DataFrame, *, key: str, filter_columns: Sequence[str] = (),
               column_config: Mapping | None = None, empty_message: str = "No rows to show.",
               default_sort: str | None = None) -> pd.DataFrame:
    """Render search, filters, sort and pagination controls above a dataframe.

    Returns the filtered, sorted frame (all pages), for downloads or details.
    """
    controls = st.columns([3, *([2] * len(filter_columns)), 2, 1])
    query = controls[0].text_input("Search", key=f"{key}-search", placeholder="Search…",
                                   icon=icon("search"), label_visibility="collapsed")
    selected = {}
    for index, column in enumerate(filter_columns, start=1):
        options = sorted(frame[column].dropna().astype(str).unique()) if column in frame else []
        selected[column] = controls[index].multiselect(
            column.replace("_", " ").capitalize(), options, key=f"{key}-filter-{column}",
            placeholder=f"All {column.replace('_', ' ')}s", label_visibility="collapsed")
    sortable = list(frame.columns)
    sort_column = controls[-2].selectbox(
        "Sort by", sortable, key=f"{key}-sort", label_visibility="collapsed",
        index=sortable.index(default_sort) if default_sort in sortable else 0,
        format_func=lambda c: f"Sort: {c.replace('_', ' ')}") if sortable else None
    descending = controls[-1].toggle("Desc", key=f"{key}-desc", help="Sort descending")

    result = sort_frame(filter_frame(frame, query, selected), sort_column, descending)
    if result.empty:
        st.info(empty_message, icon=icon("info"))
        return result
    size = st.session_state.get(f"{key}-size", PAGE_SIZES[0])
    page = st.session_state.get(f"{key}-page", 1)
    visible, pages = paginate(result, page, size)
    st.dataframe(visible, hide_index=True, width="stretch", column_config=column_config)
    footer = st.columns([4, 2, 2])
    footer[0].caption(f"{len(result)} of {len(frame)} rows · page {min(page, pages)} of {pages}")
    footer[1].number_input("Page", min_value=1, max_value=pages, key=f"{key}-page",
                           label_visibility="collapsed", step=1)
    footer[2].selectbox("Rows per page", PAGE_SIZES, key=f"{key}-size",
                        label_visibility="collapsed", format_func=lambda n: f"{n} per page")
    return result
