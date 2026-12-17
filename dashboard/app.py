"""Run with: python -m streamlit run dashboard/app.py --server.address 127.0.0.1."""
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from dashboard import style
from dashboard.queries import api_healthy, api_json, filters, snapshot, tv_schedule

ROOT = Path(__file__).resolve().parents[1]
DB = os.getenv("SQLITE_PATH", str(ROOT / "var" / "events.db"))
API = os.getenv("DASHBOARD_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="Media Streaming | Audience Analytics", page_icon=":material/monitoring:", layout="wide")
style.apply()
COLOR = style.accent()
st.title("Media Streaming Data Platform")
st.caption("Audience analytics & platform operations · synthetic data · local SQLite environment")
with st.sidebar:
    style.brand()
    st.header("Dashboard controls")
    auto = st.checkbox("Auto-refresh every 5 seconds", value=False)
    st.button("Refresh now", use_container_width=True)
    st.markdown("**Local data source**")
    st.code(DB, language=None)
    st.markdown("**Ingestion API**")
    st.markdown(f"[Interactive API documentation]({API}/docs)")
    st.caption("Run make generate and make process-docker to add new processed events.")


@st.fragment(run_every=5 if auto else None)
def render_dashboard():
    try:
        options = filters(DB)
        left, right = st.columns(2)
        region = left.selectbox("Region", [None, *options["regions"]], format_func=lambda v: v or "All regions")
        device = right.selectbox("Device", [None, *options["devices"]], format_func=lambda v: v or "All devices")
        data = snapshot(DB, region, device)
    except sqlite3.Error as exc:
        st.error(f"Unable to read the local database: {exc}")
        return

    st.subheader(":material/monitoring: Audience overview")
    style.source("Local SQLite", "Synthetic demonstration data")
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
        st.subheader(":material/bar_chart: Audience activity")
        left, right = st.columns(2)
        with left:
            st.markdown("**Programme popularity — unique viewers**")
            programmes = pd.DataFrame(data["programmes"])
            st.bar_chart(programmes, x="programme", y="viewers", color=COLOR)
        with right:
            st.markdown("**Events by device**")
            st.bar_chart(pd.DataFrame(data["devices"]), x="category", y="events", color=COLOR)
        left, right = st.columns(2)
        with left:
            st.markdown("**Events by region**")
            st.bar_chart(pd.DataFrame(data["regions"]), x="category", y="events", color=COLOR)
        with right:
            st.markdown("**Event activity by UTC minute**")
            timeline = pd.DataFrame(data["timeline"])
            timeline["minute"] = pd.to_datetime(timeline["minute"], utc=True)
            st.bar_chart(timeline, x="minute", y="events", color=COLOR)
            st.caption("Last 60 populated minute buckets; empty minutes are omitted.")
        st.subheader(":material/table_chart: Programme analytics")
        table = programmes.assign(watch_hours=(programmes["watch_seconds"] / 3600).round(2))
        st.dataframe(table[["programme", "viewers", "events", "watch_hours"]], hide_index=True, use_container_width=True)
        st.download_button("Download programme analytics (CSV)", table.to_csv(index=False), "programme-analytics.csv", "text/csv")
        with st.expander("Recent processed events (up to 25)"):
            st.dataframe(pd.DataFrame(data["recent"]), hide_index=True, use_container_width=True)

    st.divider()
    st.subheader(":material/live_tv: UK TV schedule (TVmaze)")
    style.source("TVmaze", "Live API metadata")
    tv = tv_schedule(DB)
    if not tv["ready"] or not tv["rows"]:
        st.info("No UK schedule loaded yet. Run `make tvmaze` to fetch today's schedule from TVmaze.")
    else:
        a, b, c = st.columns(3)
        a.metric("Scheduled broadcasts", f"{len(tv['rows']):,}")
        b.metric("Channels", f"{len(tv['channels']):,}")
        c.metric("Last fetched (UTC)", tv["fetched_at"] or "—")
        left, right = st.columns(2)
        with left:
            st.markdown("**Broadcasts by channel**")
            st.bar_chart(pd.DataFrame(tv["channels"]), x="channel", y="broadcasts", color=COLOR)
        with right:
            st.markdown("**Broadcasts by genre**")
            if tv["genres"]:
                st.bar_chart(pd.DataFrame(tv["genres"]), x="genre", y="broadcasts", color=COLOR)
            else:
                st.caption("No genre data in this schedule.")
        st.dataframe(pd.DataFrame(tv["rows"]), hide_index=True, use_container_width=True)
        st.caption("TVmaze supplies schedules and metadata only. Ratings are not audience viewing figures.")

    st.divider()
    st.subheader(":material/hub: Data providers")
    status = api_json(API, "/api/v1/providers")
    if status is None:
        st.info(f"Provider status is unavailable because the platform API at {API} could not be reached. Start it with `make run`.")
    else:
        rows = [{"Provider": p["name"], "State": p["state_label"], "Message": p["message"], "Last success (London)": p["last_success_local"] or "never",
                 "Refresh": p["refresh_frequency"]} for p in status["providers"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        st.caption(status["note"])

    st.subheader(":material/smart_display: YouTube livestreams (UK news channels)")
    style.source("YouTube Data API v3", "Platform-reported livestream viewers")
    yt = api_json(API, "/api/v1/analytics/youtube/live")
    if yt is None:
        st.info("YouTube livestream data is unavailable because the platform API could not be reached.")
    else:
        cols = st.columns(len(yt["channels"]))
        for col, ch in zip(cols, yt["channels"]):
            col.metric(ch["name"], f"{ch['total_viewers']:,}" if ch["total_viewers"] is not None else "N/A", help=ch["message"])
            col.caption(ch["message"])
        st.caption(yt["not_audience_note"] + f" Quota: {yt['quota']['used']:,} of {yt['quota']['limit']:,} units used today.")

    st.divider()
    st.subheader(":material/health_and_safety: Platform operations")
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


render_dashboard()
