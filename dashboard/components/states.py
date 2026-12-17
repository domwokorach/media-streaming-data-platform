"""Consistent empty, loading, error and not-configured states."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import streamlit as st

from dashboard.components.icons import icon


def empty_state(title: str, message: str, *, symbol: str = "info",
                actions: Sequence[tuple[str, str, str]] = ()) -> None:
    """``actions`` are (label, page path, icon name) links to a next step."""
    with st.container(border=True):
        st.markdown(f"#### {icon(symbol)} {title}")
        st.markdown(message)
        for label, page, symbol_name in actions:
            st.page_link(page, label=label, icon=icon(symbol_name))


def error_state(title: str, detail: str, remediation: str) -> None:
    st.error(f"**{title}**\n\n{detail}\n\n**What to do:** {remediation}", icon=icon("error"))


def not_configured(integration: str, needs: Sequence[str], explanation: str = "") -> None:
    """Explain an optional integration that is switched off. Never show secret values."""
    settings = ", ".join(f"`{n}`" for n in needs)
    st.info(f"**{integration} is not configured.** {explanation} "
            f"To enable it, set {settings} on the dashboard server. "
            "See docs/self-service.md.", icon=icon("cloud_off"))


@contextmanager
def loading(message: str = "Loading…") -> Iterator[None]:
    with st.spinner(message, show_time=False):
        yield


def mode_banner(demo: bool) -> None:
    if demo:
        st.caption(f"{icon('science')} Local demonstration mode: identities are not "
                   "authenticated and provisioning stops at a dry run.")
