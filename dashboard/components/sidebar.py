"""Sidebar: brand, platform context (environment, identity), notifications and page controls."""

from collections.abc import Sequence
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitAPIException

from dashboard.components.branding import (
    APP_NAME,
    COLLAPSED_LOGO_PX,
    LOGO_PATH,
    SIDEBAR_LOGO_PX,
    brand_mark,
)
from dashboard.components.icons import icon

LEVEL_ICONS = {"error": "error", "warning": "warning", "info": "info"}


def render_logo(path: Path = LOGO_PATH) -> None:
    """Place the brand mark in the top-left corner with Streamlit's native ``st.logo``.

    Streamlit shows ``image`` above the sidebar navigation when the sidebar is open,
    and ``icon_image`` in the app header when it is collapsed. No ``link`` is set:
    Streamlit then makes the logo navigate to the default (Overview) page.
    """
    mark = brand_mark(path)
    try:
        st.logo(mark, size=SIDEBAR_LOGO_PX, icon_image=mark, icon_size=COLLAPSED_LOGO_PX)
    except (TypeError, StreamlitAPIException):
        # Streamlit versions before pixel sizes were supported: use the largest preset.
        try:
            st.logo(mark, size="large", icon_image=mark)
        except TypeError:  # versions before the size parameter existed
            st.logo(mark, icon_image=mark)


def render_context(environments: Sequence[str], identities: Sequence[str] | None,
                   signed_in_as: str | None, roles: Sequence[str]) -> None:
    """Environment selector and identity. ``identities`` is the demo list, or None."""
    with st.sidebar:
        st.markdown(f"**{APP_NAME}**")
        st.selectbox("Environment", environments, key="environment",
                     help="Filters catalogue, requests and deployments.")
        if signed_in_as:
            st.caption(f"{icon('verified_user')} Signed in as **{signed_in_as}**")
        elif identities is not None:
            st.selectbox("Acting as (demo, unauthenticated)", identities, key="demo_identity",
                         help="Local demonstration only. Production mode requires sign-in.")
        else:
            st.caption(f"{icon('lock')} Read-only. Sign in to request changes.")
        st.caption(f"Roles: {', '.join(roles)}")


def render_notifications(notices: Sequence, page_for) -> None:
    """Notification centre in a popover; ``page_for(url_path)`` returns the page to open."""
    count = len(notices)
    label = f"Notifications ({count})" if count else "Notifications"
    with st.sidebar.popover(label, icon=icon("notifications_active" if count else "notifications"),
                            width="stretch"):
        if not notices:
            st.caption(f"{icon('notifications_off')} Nothing needs your attention.")
        for index, notice in enumerate(notices):
            st.markdown(f"{icon(LEVEL_ICONS.get(notice.level, 'info'))} "
                        f"**{notice.level.capitalize()}:** {notice.message}")
            st.page_link(page_for(notice.page), label="Open", icon=icon("arrow_forward"))
            if index < count - 1:
                st.divider()


def render_analytics_controls(db: str, api: str) -> bool:
    """Controls for the Analytics page. Returns whether auto-refresh is on."""
    with st.sidebar:
        st.subheader("Analytics controls", anchor=False)
        auto = st.checkbox("Auto-refresh every 5 seconds", value=False)
        st.button("Refresh now", icon=icon("refresh"), width="stretch")
        st.markdown("**Local data source**")
        st.code(db, language=None)
        st.markdown("**Ingestion API**")
        st.markdown(f"[Interactive API documentation]({api}/docs)")
        st.caption("Run make generate and make process (or make process-docker in Docker) "
                   "to add processed events.")
    return auto
