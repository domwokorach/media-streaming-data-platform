"""Pipelines: processing status of the local worker, with cloud pipelines marked."""

import pandas as pd
import streamlit as st

from dashboard import context
from dashboard.adapters import local as local_adapter
from dashboard.adapters.gcp import NEEDS as GCP_NEEDS
from dashboard.adapters.gcp import CloudMonitoring
from dashboard.components.icons import icon
from dashboard.components.metric_cards import metric_row
from dashboard.components.monitoring_charts import time_series
from dashboard.components.states import empty_state, not_configured
from dashboard.components.status_indicators import health_badge
from dashboard.views._common import header


def render() -> None:
    header("pipelines", "Processing status for the event pipelines.")
    config = context.settings()
    data = local_adapter.load(config.events_db)
    events = local_adapter.event_measurements(data)
    monitoring = CloudMonitoring()

    st.subheader("Pipelines", anchor=False)
    rows = [
        {"pipeline": "Local worker (pipelines/local_worker.py)", "runs_on": "this machine",
         "status": ("Has processed events" if data["events"] else "No processed events")
         if data["ready"] else "No local store", "evidence": "local SQLite store"},
        {"pipeline": "Dataflow streaming (pipelines/streaming.py)", "runs_on": "Google Cloud",
         "status": "Unknown", "evidence": "needs Cloud Monitoring (Dataflow job metrics)"},
        {"pipeline": "dbt models (data-products/models)", "runs_on": "BigQuery",
         "status": "Unknown", "evidence": "dbt runs are not recorded by the platform"},
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    st.subheader("Local worker", anchor=False)
    if not data["ready"]:
        empty_state("No local event store",
                    "Run `make run`, `make generate` and `make process` to create one.")
        return
    healthy = data["pending"] == 0
    health_badge(healthy, "Inbox drained", "Events waiting")
    metric_row([events["received"], events["processed"], events["pending"], events["rejected"]],
               icons=[icon("cloud_download"), icon("done_all"), icon("pending"),
                      icon("report_problem")])
    timeline = pd.DataFrame(data["timeline"])
    if not timeline.empty:
        timeline["minute"] = pd.to_datetime(timeline["minute"], utc=True)
    left, right = st.columns(2)
    with left:
        time_series(timeline, x="minute", y="events", title="Throughput by event-time minute",
                    source="local store, last 60 populated minutes", kind="bar")
    with right:
        time_series(timeline, x="minute", y="errors", title="Playback error events per minute",
                    source="local store", kind="bar")
    st.caption("The local worker runs once per invocation (`make process`). It records no "
               "run history, so worker failures are not tracked; rejected events are.")

    st.subheader("Cloud pipelines", anchor=False)
    if monitoring.configured:
        metric_row([monitoring.backlog(), monitoring.oldest_unacked_age()],
                   icons=[icon("hub"), icon("schedule")])
    else:
        not_configured("Cloud Monitoring", GCP_NEEDS,
                       "Dataflow worker health, Pub/Sub backlog and oldest unacknowledged "
                       "message age come from Cloud Monitoring.")
