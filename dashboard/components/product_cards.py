"""Data product cards and detail panels for the catalogue."""

from pathlib import Path

import pandas as pd
import streamlit as st

from catalog.manifest import to_yaml
from catalog.policy import Policy
from catalog.provisioning import Request, Status
from catalog.registry import Entry
from catalog.terraform import planned_resources
from dashboard.components.config_preview import yaml_preview
from dashboard.components.icons import icon
from dashboard.components.status_indicators import status_badge
from dashboard.components.validation_messages import render_issues

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_URL = "https://github.com/domwokorach/media-streaming-data-platform/blob/master"


def documentation_link(name: str) -> str:
    product_doc = ROOT / "docs" / "products" / f"{name}.md"
    if product_doc.is_file():
        return f"{REPOSITORY_URL}/docs/products/{name}.md"
    return f"{REPOSITORY_URL}/catalogue/products/{name}.yaml"


def product_card(entry: Entry, status: Status, request: Request | None, *, key: str) -> bool:
    """Compact card. Returns True when the user asks for details."""
    with st.container(border=True):
        if entry.product is None:
            st.markdown(f"#### {icon('error')} {entry.name}")
            st.badge("Invalid manifest", icon=icon("error"), color="red")
            st.caption(f"{entry.path.name} does not pass validation.")
            return st.button("Show problems", key=key, icon=icon("chevron_right"))
        product = entry.product
        meta, spec = product.metadata, product.spec
        st.markdown(f"#### {icon('dataset')} {meta.name}")
        badges = st.container(horizontal=True, gap="small")
        with badges:
            status_badge(status, suffix="change pending" if request and request.kind == "change"
                         and request.status != status else "")
            st.badge(spec.environment, icon=icon("dns"), color="gray")
            st.badge(spec.governance.classification, icon=icon("lock"), color="gray")
        st.caption(meta.description or "No description.")
        st.markdown(f"{icon('groups')} {meta.owner} · {icon('schema')} {meta.domain or 'no domain'}")
        st.caption(" · ".join(product.capabilities()))
        return st.button("Details", key=key, icon=icon("chevron_right"))


def product_detail(entry: Entry, status: Status, request: Request | None, policy: Policy,
                   events_freshness=None) -> None:
    """Resource detail panel: metadata, operations, configuration and resource inventory."""
    if entry.product is None:
        st.subheader(entry.name, anchor=False)
        render_issues(entry.result.issues)
        return
    product = entry.product
    meta, spec = product.metadata, product.spec
    st.subheader(f"{meta.name}", anchor=False)
    status_badge(status)
    overview, operations, configuration, resources = st.tabs(
        ["Overview", "Operations", "Configuration", "Resources"])
    with overview:
        st.dataframe(pd.DataFrame([
            ("Description", meta.description or "—"),
            ("Owning team", meta.owner),
            ("Business domain", meta.domain or "—"),
            ("Environment", spec.environment),
            ("GCP project", policy.project_for(product)),
            ("Region", spec.region),
            ("Classification", spec.governance.classification),
            ("Contains personal data", "Yes" if spec.governance.contains_personal_data else "No"),
            ("Readers", ", ".join(spec.access.readers) or "—"),
            ("Writers", ", ".join(spec.access.writers) or "—"),
            ("Last updated", f"{entry.modified:%Y-%m-%d %H:%M} UTC (file modified)"),
        ], columns=["Field", "Value"]), hide_index=True, width="stretch")
        st.link_button("Documentation", documentation_link(meta.name), icon=icon("menu_book"))
    with operations:
        evidence = ("Recorded workflow run" if status in (Status.ACTIVE, Status.DEGRADED,
                                                          Status.FAILED)
                    else "No deployment evidence recorded")
        st.markdown(f"**Deployment status:** {status.value.replace('_', ' ')} ({evidence}).")
        if request:
            st.caption(f"Latest request {request.id} by {request.requested_by}, "
                       f"updated {request.updated_at}.")
        st.markdown(f"**Monitoring:** enabled in the manifest (always on). Freshness target "
                    f"{spec.monitoring.freshness_target_minutes} min and availability target "
                    f"{spec.monitoring.availability_target}% are *proposed targets*.")
        st.markdown("**Data freshness:** not measured for this product. It needs the "
                    "product's BigQuery tables, which the dashboard does not query.")
        st.markdown("**Data quality:** not measured per product. Local event-store checks "
                    "are on the Observability page.")
    with configuration:
        st.caption(f"Source: `{entry.path.relative_to(ROOT) if entry.path.is_relative_to(ROOT) else entry.path}`")
        yaml_preview(to_yaml(product), file_name=f"{meta.name}.yaml",
                     key=f"download-{meta.name}-{spec.environment}")
        if entry.result.issues:
            render_issues(entry.result.issues)
    with resources:
        planned = planned_resources(product, policy)
        st.caption("Resources the Terraform module declares for this manifest. This is a "
                   "preview, not live state.")
        st.dataframe(pd.DataFrame([{"address": r.address, "detail": r.detail} for r in planned]),
                     hide_index=True, width="stretch")
