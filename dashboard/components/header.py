"""Page headers: the branded Overview header and the standard page header."""

from pathlib import Path

import streamlit as st

from dashboard.components.branding import (
    APP_NAME,
    APP_TAGLINE,
    FALLBACK_ICON,
    HEADER_LOGO_PX,
    LOGO_PATH,
    resolve_logo,
)
from dashboard.components.icons import icon


def render_header(path: Path = LOGO_PATH) -> None:
    """Render the logo beside the page title, or a Material Symbol if the logo is missing."""
    logo = resolve_logo(path)
    if logo:
        try:
            # A horizontal container keeps a fixed gap between logo and title at any width.
            row = st.container(horizontal=True, vertical_alignment="center", gap="small")
            mark = title = row
        except TypeError:  # Streamlit versions without horizontal containers
            mark, title = st.columns([1, 14], vertical_alignment="center", gap="small")
        # A fixed width keeps the square logo at HEADER_LOGO_PX; height follows the aspect ratio.
        mark.image(str(logo), width=HEADER_LOGO_PX)
        title.title(APP_NAME, anchor=False)
    else:
        st.title(f"{FALLBACK_ICON} {APP_NAME}", anchor=False)
    st.caption(f"{APP_TAGLINE} · synthetic data · local SQLite environment")


def breadcrumb(*parts: str) -> str:
    """Section and page, e.g. "Operations › Pipelines"."""
    return f" {icon('chevron_right')} ".join(parts)


def page_header(title: str, symbol: str, section: str, description: str,
                data_label: tuple[str, str, str, str] | None = None) -> None:
    """Breadcrumb, title with icon, a one-line purpose and the page's data-source label."""
    st.caption(breadcrumb(section, title))
    st.header(title, anchor=False, icon=icon(symbol), divider="gray")
    row = st.container(horizontal=True, vertical_alignment="center", gap="small")
    if data_label:
        label, label_icon, colour, help_text = data_label
        row.badge(label, icon=icon(label_icon), color=colour, help=help_text)
    row.caption(description)
