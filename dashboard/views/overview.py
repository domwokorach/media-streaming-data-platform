"""Overview: platform health from real local data, with integrations marked when absent."""

import pandas as pd
import streamlit as st

from catalog.provisioning import Status
from catalog.registry import products
from dashboard import context
from dashboard.adapters import Measurement, unavailable
from dashboard.adapters import local as local_adapter
from dashboard.adapters.gcp import CloudMonitoring
from dashboard.adapters.repository import terraform_resources
from dashboard.components.deployment_logs import deployments_frame
from dashboard.components.header import breadcrumb, render_header
from dashboard.components.icons import icon
from dashboard.components.metric_cards import metric_row
from dashboard.components.monitoring_charts import time_series
from dashboard.components.states import empty_state, mode_banner
from dashboard.navigation import DATA_LABELS, page


def platform_measurements(svc, entries, env: str) -> list[Measurement]:
    requests = svc.requests(env)
    deployments = [d for d in svc.deployments(env) if d.mode == "terraform"]
    catalogue_products = [p for p in products(entries) if p.spec.environment == env]
    source = "provisioning service (local)"
    return [
        Measurement("Registered data products", len(catalogue_products),
                    source="catalogue/products in Git", note=f"Environment: {env}."),
        Measurement("Pending requests",
                    sum(r.status == Status.PENDING_APPROVAL for r in requests), source=source),
        Measurement("Successful deployments", sum(d.status == "succeeded" for d in deployments),
                    source=source, note="Recorded workflow runs only; dry runs are not counted."),
        Measurement("Failed deployments", sum(d.status == "failed" for d in deployments),
                    source=source, note="Recorded workflow runs only."),
    ]


def render() -> None:
    config = context.settings()
    env = context.environment()
    svc = context.service()
    entries = context.catalogue()
    st.caption(breadcrumb("Platform", "Overview"))
    render_header()
    label = DATA_LABELS["mixed"]
    row = st.container(horizontal=True, gap="small")
    row.badge(label[0], icon=icon(label[1]), color=label[2], help=label[3])
    row.badge(f"Environment: {env}", icon=icon("dns"), color="blue")
    mode_banner(config.demo)

    st.subheader("Data products and delivery", anchor=False)
    metric_row(platform_measurements(svc, entries, env),
               icons=[icon("database"), icon("pending"), icon("check_circle"), icon("cancel")])

    data = local_adapter.load(config.events_db)
    probe = context.api_probe(config.api_url)
    events = local_adapter.event_measurements(data)
    api = local_adapter.api_measurements(probe)
    monitoring = CloudMonitoring()

    st.subheader("Event pipeline", anchor=False)
    metric_row([events["received"], events["processed"], events["rejected"],
                local_adapter.freshness(data)],
               icons=[icon("cloud_download"), icon("done_all"), icon("report_problem"),
                      icon("schedule")])

    st.subheader("Service health", anchor=False)
    incidents = unavailable("Active incidents", "No incident source is configured "
                            "(Cloud Monitoring alerting).", "Cloud Monitoring")
    pipelines_active = Measurement(
        "Active pipelines", 1 if data["ready"] else 0, source="local worker",
        note="The local worker is the only pipeline that can run without GCP. Dataflow status "
             "needs Cloud Monitoring.") if data["ready"] else unavailable(
        "Active pipelines", "No local event store yet.", "local worker")
    metric_row([api["liveness"], api["latency"], monitoring.backlog(), incidents,
                pipelines_active],
               icons=[icon("speed"), icon("timer"), icon("hub"), icon("warning"),
                      icon("account_tree")])
    st.caption("API availability over time is not measured locally: a single probe shows "
               "liveness only. Pub/Sub backlog and incidents need Cloud Monitoring.")

    st.subheader("Activity", anchor=False)
    left, right = st.columns(2)
    timeline = pd.DataFrame(data["timeline"])
    if not timeline.empty:
        timeline["minute"] = pd.to_datetime(timeline["minute"], utc=True)
        timeline["error_share_pct"] = (100 * timeline["errors"] / timeline["events"]).round(1)
    with left:
        time_series(timeline, x="minute", y="events", title="Event ingestion and throughput",
                    source="processed events per event-time minute, local store", kind="area")
    with right:
        time_series(timeline, x="minute", y="error_share_pct",
                    title="Playback error event share (%)",
                    source="playback_error events / all events per minute, local store")
    if not data["ready"]:
        empty_state("No local events yet",
                    "Start the API with `make run`, then run `make generate` and "
                    "`make process` to populate the local store.", symbol="info")

    left, right = st.columns(2)
    with left:
        st.markdown("**Deployment outcomes**")
        frame = deployments_frame(svc.deployments(env))
        if frame.empty:
            st.caption(f"{icon('info')} No deployments recorded in {env}.")
        else:
            counts = frame.groupby(["mode", "status"]).size().reset_index(name="deployments")
            st.bar_chart(counts, x="status", y="deployments", color="mode", height=220)
        st.markdown("**Data quality**")
        checks = local_adapter.quality(config.events_db)
        if checks:
            passed = sum(c["passed"] for c in checks)
            st.markdown(f"{icon('data_check')} {passed} of {len(checks)} checks passed on the "
                        "local store.")
            st.page_link(page("observability"), label="View data quality results",
                         icon=icon("arrow_forward"))
        else:
            st.caption("No local event store yet.")
        declared = terraform_resources()
        st.markdown("**Infrastructure**")
        st.markdown(f"{icon('cloud')} {len(declared)} resources declared in Terraform. "
                    "Live state is not read by the dashboard.")
        st.markdown("**Cloud cost**")
        st.caption(f"{icon('cloud_off')} Not available: no billing export is configured. "
                   "No estimate is shown.")
    with right:
        st.markdown("**Recent platform activity**")
        audit = svc.audit_log(limit=8)
        if audit:
            st.dataframe(pd.DataFrame(audit)[["at", "actor", "action", "detail"]],
                         hide_index=True, width="stretch")
        else:
            st.caption(f"{icon('history')} No provisioning activity yet.")
        st.markdown("**Quick actions**")
        actions = st.container(horizontal=True, gap="small")
        actions.page_link(page("self-service"), label="Create data product",
                          icon=icon("add_circle"))
        actions.page_link(page("data-products"), label="Browse catalogue", icon=icon("search"))
        actions.page_link(page("deployments"), label="Deployment history",
                          icon=icon("rocket_launch"))
