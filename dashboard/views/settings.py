"""Settings: preferences, identity and integration configuration (never secret values)."""

import os

import pandas as pd
import streamlit as st

from dashboard import context
from dashboard.components.icons import icon
from dashboard.views._common import header

INTEGRATIONS = [
    ("PLATFORM_MODE", "demo or production", False),
    ("SQLITE_PATH", "local event store", False),
    ("DASHBOARD_API_URL", "ingestion API", False),
    ("PLATFORM_DB", "provisioning store", False),
    ("PLATFORM_POLICY", "policy file", False),
    ("GCP_PROJECT_ID", "Cloud Monitoring", False),
    ("PUBSUB_SUBSCRIPTION_ID", "Cloud Monitoring", False),
    ("PLATFORM_GITHUB_REPOSITORY", "GitHub Actions", False),
    ("GITHUB_TOKEN", "GitHub Actions", True),
    ("PLATFORM_ICON_FONTS", "Outlined and Sharp icon styles", False),
]


def render() -> None:
    header("settings", "Preferences, identity and integration status.")
    config = context.settings()
    st.subheader("Appearance", anchor=False)
    st.markdown(f"{icon('contrast')} Light and dark themes are built from the platform design "
                "tokens. Choose **Light**, **Dark** or **Use system setting** (the default) "
                "from the app menu (⋮) → **Settings**. Streamlit remembers the choice in this "
                "browser.")
    st.subheader("Session", anchor=False)
    st.markdown(f"{icon('dns')} Environment: **{context.environment()}**. Change it with the "
                "selector in the sidebar; it applies to every page in this session.")
    st.subheader("Identity", anchor=False)
    actor = context.identity()
    st.markdown(f"**Mode:** {config.mode}  \n**Identity:** {actor.name if actor else 'none'} "
                f"({actor.source if actor else 'read-only'})  \n"
                f"**Roles:** {', '.join(context.roles(actor))}")
    if not config.demo:
        try:
            if st.user.is_logged_in:
                st.button("Sign out", on_click=st.logout, icon=icon("arrow_back"))
            else:
                st.button("Sign in", on_click=st.login, icon=icon("person"))
        except Exception:  # authentication not configured
            st.caption("Authentication is not configured: add an [auth] section to "
                       ".streamlit/secrets.toml (see docs/self-service.md).")
    st.subheader("Integrations", anchor=False)
    rows = []
    for name, purpose, secret in INTEGRATIONS:
        value = os.getenv(name)
        shown = ("set (hidden)" if value else "not set") if secret else (value or "not set")
        rows.append({"variable": name, "used_for": purpose, "value": shown})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Secret values are never displayed.")
