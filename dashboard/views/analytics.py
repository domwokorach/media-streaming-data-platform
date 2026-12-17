"""Analytics: the original audience analytics dashboard, unchanged in behaviour."""
import sqlite3
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from dashboard import context
from dashboard.components.icons import icon
from dashboard.components.sidebar import render_analytics_controls
from dashboard.queries import api_healthy, filters, snapshot
from dashboard.views._common import header


def render() -> None:
    config = context.settings()
    header("analytics", "Audience analytics over processed synthetic events in the local store.")
    auto = render_analytics_controls(config.events_db, config.api_url)
    st.fragment(_analytics, run_every=5 if auto else None)(config.events_db, config.api_url)


def _analytics(DB: str, API: str) -> None:
    try:
        options = filters(DB)
        left, right = st.columns(2)
        region = left.selectbox("Region", [None, *options["regions"]], format_func=lambda v: v or "All regions")
        device = right.selectbox("Device", [None, *options["devices"]], format_func=lambda v: v or "All devices")
        data = snapshot(DB, region, device)
    except sqlite3.Error as exc:
        st.error(f"Unable to read the local database: {exc}")
        return

    st.subheader("Audience overview")
    a, b, c, d, e = st.columns(5)
    a.metric("Processed events", f"{data['events']:,}")
    b.metric("Unique viewers", f"{data['viewers']:,}", help="Distinct viewer IDs with playback_started events in the selected data.")
    c.metric("Watch hours", f"{data['watch_seconds'] / 3600:,.2f}")
    d.metric("Playback errors", f"{data['errors']:,}")
    e.metric("Ad impressions", f"{data['ads']:,}")
    st.caption("Audience metrics reflect selected filters and all stored history, not concurrent viewers or real customer data.")

    if not data["ready"]:
        st.info("No local database yet. Start the API and run `make generate` followed by `make process` (or `make process-docker` when running in Docker) in another terminal. `make demo` uses a temporary database and deletes it.")
    elif not data["events"]:
        st.info("No processed events match these filters. Generate and process events, or select all regions and devices.")
    else:
        st.subheader("Audience activity")
        left, right = st.columns(2)
        with left:
            st.markdown("**Programme popularity — unique viewers**")
            programmes = pd.DataFrame(data["programmes"])
            st.bar_chart(programmes, x="programme", y="viewers")
        with right:
            st.markdown("**Events by device**")
            st.bar_chart(pd.DataFrame(data["devices"]), x="category", y="events")
        left, right = st.columns(2)
        with left:
            st.markdown("**Events by region**")
            st.bar_chart(pd.DataFrame(data["regions"]), x="category", y="events")
        with right:
            st.markdown("**Event activity by UTC minute**")
            timeline = pd.DataFrame(data["timeline"])
            timeline["minute"] = pd.to_datetime(timeline["minute"], utc=True)
            st.bar_chart(timeline, x="minute", y="events")
            st.caption("Last 60 populated minute buckets; empty minutes are omitted.")
        st.subheader("Programme analytics")
        table = programmes.assign(watch_hours=(programmes["watch_seconds"] / 3600).round(2))
        st.dataframe(table[["programme", "viewers", "events", "watch_hours"]], hide_index=True, width="stretch")
        st.download_button("Download programme analytics (CSV)", table.to_csv(index=False), "programme-analytics.csv", "text/csv", icon=icon("download"))
        with st.expander("Recent processed events (up to 25)"):
            st.dataframe(pd.DataFrame(data["recent"]), hide_index=True, width="stretch")

    st.divider()
    st.subheader("Platform operations")
    a, b, c, d = st.columns(4)
    a.metric("API liveness", "Reachable" if api_healthy(API) else "Unavailable")
    b.metric("Pending events", f"{data['pending']:,}" if data["ready"] else "—")
    c.metric("Rejected events", f"{data['rejected']:,}" if data["ready"] else "—")
    share = 100 * data["errors"] / data["events"] if data["events"] else None
    d.metric("Error event share", f"{share:.1f}%" if share is not None else "—")
    if data["pending"]:
        st.warning("Events are waiting in the inbox. Run `make process` (or `make process-docker` when running in Docker) to drain the local queue.")
    st.caption("Queue and rejection counts are platform-wide. Error event share is not a playback failure rate. API liveness does not establish availability or pipeline health.")
    st.caption(f"Latest selected event (UTC): {data['latest_event'] or 'No events'} · Refreshed: {datetime.now(timezone.utc):%H:%M:%S} UTC")
