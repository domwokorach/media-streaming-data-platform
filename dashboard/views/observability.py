"""Observability: SLIs, proposed SLO targets, data quality and alerting."""

import pandas as pd
import streamlit as st

from dashboard import context
from dashboard.adapters import Measurement, unavailable
from dashboard.adapters import local as local_adapter
from dashboard.adapters.gcp import NEEDS as GCP_NEEDS
from dashboard.adapters.gcp import CloudMonitoring
from dashboard.components.icons import icon
from dashboard.components.metric_cards import metric_row
from dashboard.components.states import empty_state, not_configured
from dashboard.components.status_indicators import KIND
from dashboard.views._common import header


def render() -> None:
    header("observability", "Service level indicators, proposed objectives and data quality.")
    config = context.settings()
    data = local_adapter.load(config.events_db)
    probe = context.api_probe(config.api_url)
    api = local_adapter.api_measurements(probe)
    monitoring = CloudMonitoring()

    with st.expander("How to read these numbers", icon=icon("help")):
        for style in KIND.values():
            st.markdown(f"{icon(style.icon)} **{style.label}:** {style.description}")

    st.subheader("API", anchor=False)
    api_unmeasured = "Request counts, error rates and p50/p95/p99 latency come from Cloud Run " \
                     "request metrics in Cloud Monitoring."
    metric_row([api["liveness"], api["latency"],
                unavailable("API requests", api_unmeasured, "Cloud Monitoring"),
                unavailable("API error rate", api_unmeasured, "Cloud Monitoring"),
                unavailable("API p95 latency", api_unmeasured, "Cloud Monitoring")],
               icons=[icon("speed"), icon("timer"), icon("query_stats"), icon("error"),
                      icon("timer")])

    st.subheader("Pipeline and freshness", anchor=False)
    events = local_adapter.event_measurements(data)
    metric_row([local_adapter.freshness(data), events["pending"], events["rejected"],
                monitoring.backlog(), monitoring.oldest_unacked_age()],
               icons=[icon("schedule"), icon("pending"), icon("report_problem"), icon("hub"),
                      icon("schedule")])

    st.subheader("Service level objectives", anchor=False)
    svc = context.service()
    rows = []
    for product in svc.catalogue:
        rows.append({"product": product.metadata.name, "environment": product.spec.environment,
                     "SLI": "Data freshness", "target": f"≤ {product.spec.monitoring.freshness_target_minutes} min",
                     "target_type": "Proposed", "compliance": "Not measured"})
        rows.append({"product": product.metadata.name, "environment": product.spec.environment,
                     "SLI": "Availability", "target": f"{product.spec.monitoring.availability_target}%",
                     "target_type": "Proposed", "compliance": "Not measured"})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Targets come from product manifests. Compliance needs a measured SLI over the "
               "SLO window, which requires Cloud Monitoring history; it is not computed from "
               "point-in-time probes.")
    metric_row([Measurement("Synthetic heartbeat", None, "unavailable",
                            note="No scheduled synthetic check is configured. An uptime check "
                                 "in Cloud Monitoring would provide one."),
                unavailable("Alert history", "Alert history comes from Cloud Monitoring "
                            "incidents.", "Cloud Monitoring"),
                unavailable("Open incidents", "No incident source is configured.",
                            "Cloud Monitoring")],
               icons=[icon("monitoring"), icon("history"), icon("warning")])

    st.subheader("Data quality (local event store)", anchor=False)
    checks = local_adapter.quality(config.events_db)
    if not checks:
        empty_state("No local event store", "Generate and process events to run the checks.")
    else:
        frame = pd.DataFrame(checks)
        frame["result"] = frame["passed"].map({True: "Passed", False: "Failed"})
        st.dataframe(frame[["check", "rule", "result", "failing_rows", "rows_checked"]],
                     hide_index=True, width="stretch")
        st.caption("Measured now on processed synthetic events. The 1% rejected-share threshold "
                   "is a proposed target.")

    if not monitoring.configured:
        not_configured("Cloud Monitoring", GCP_NEEDS,
                       "Backlog, unacknowledged message age, Dataflow health, alerts and "
                       "incidents come from Cloud Monitoring.")
