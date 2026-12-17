"""Data product platform dashboard.

Run with: python -m streamlit run dashboard/app.py --server.address 127.0.0.1
"""

import streamlit as st

from dashboard import context, navigation
from dashboard.components.branding import APP_NAME, brand_mark
from dashboard.components.sidebar import (
    render_context,
    render_logo,
    render_notifications,
)

st.set_page_config(
    page_title=APP_NAME,
    page_icon=brand_mark(),  # logo file, or a Material Symbol if it is missing
    layout="wide",
    initial_sidebar_state="expanded",
)

config = context.settings()
render_logo()
current = st.navigation(navigation.build(config.dev_tools), position="sidebar", expanded=True)

svc = context.service()
signed_in = context._signed_in_user()
render_context(
    context.ENVIRONMENTS,
    context.demo_identities(svc.policy) if config.demo and signed_in is None else None,
    signed_in.name if signed_in else None,
    context.roles(context.identity()),
)
probe = context.api_probe(config.api_url)
render_notifications(
    context.notifications(svc, context.identity(), context.events_snapshot(config.events_db),
                          context.catalogue(), probe.reachable),
    navigation.page,
)
current.run()
