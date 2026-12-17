"""Status labels that always pair an icon and text with colour (never colour alone)."""

from dataclasses import dataclass

import streamlit as st

from catalog.provisioning import Status
from dashboard.adapters import Measurement
from dashboard.components.icons import icon


@dataclass(frozen=True)
class StatusStyle:
    label: str
    icon: str
    colour: str  # Streamlit named colour
    description: str


STATUS = {
    Status.DRAFT: StatusStyle("Draft", "edit_document", "gray",
                              "Saved, but changes were requested or it is not yet validated."),
    Status.VALIDATED: StatusStyle("Validated", "fact_check", "blue",
                                  "Passes schema and policy checks. Nothing is deployed."),
    Status.PENDING_APPROVAL: StatusStyle("Pending approval", "pending", "orange",
                                         "Submitted and waiting for approvers."),
    Status.APPROVED: StatusStyle("Approved", "verified", "blue",
                                 "Approved. Not deployed until a workflow run is recorded."),
    Status.PROVISIONING: StatusStyle("Provisioning", "progress_activity", "violet",
                                     "A deployment workflow is running."),
    Status.ACTIVE: StatusStyle("Active", "check_circle", "green",
                               "Deployed, backed by a recorded workflow run."),
    Status.DEGRADED: StatusStyle("Degraded", "warning", "orange",
                                 "Deployed, but a platform admin reported a problem."),
    Status.FAILED: StatusStyle("Failed", "error", "red", "The last deployment failed."),
    Status.DECOMMISSIONING: StatusStyle("Decommissioning", "delete_sweep", "orange",
                                        "Decommissioning requested; waiting for approval."),
    Status.ARCHIVED: StatusStyle("Archived", "archive", "gray",
                                 "Withdrawn or decommissioned. Data is retained."),
    Status.UNKNOWN: StatusStyle("Unknown", "help", "gray", "No reliable status is available."),
}

KIND = {
    "measured": StatusStyle("Measured", "check_circle", "green", "Read from a live source now."),
    "target": StatusStyle("Proposed target", "rule", "blue", "A target, not a measurement."),
    "estimate": StatusStyle("Estimate", "schedule", "orange", "Calculated, not billed or measured."),
    "unavailable": StatusStyle("Not available", "cloud_off", "gray",
                               "Not measured: the integration is not configured or unreachable."),
}


def style_for(status: Status | str) -> StatusStyle:
    try:
        return STATUS[Status(status)]
    except ValueError:
        return STATUS[Status.UNKNOWN]


def status_text(status: Status | str) -> str:
    """Plain-text label for tables and exports."""
    return style_for(status).label


def status_badge(status: Status | str, *, suffix: str = "") -> None:
    style = style_for(status)
    st.badge(style.label + (f" · {suffix}" if suffix else ""), icon=icon(style.icon),
             color=style.colour, help=style.description)


def kind_badge(measurement: Measurement) -> None:
    style = KIND[measurement.kind]
    label = style.label + (" · synthetic data" if measurement.synthetic else "")
    st.badge(label, icon=icon(style.icon), color=style.colour, help=style.description)


def health_badge(ok: bool | None, ok_text: str = "Healthy", bad_text: str = "Unhealthy") -> None:
    if ok is None:
        st.badge("Unknown", icon=icon("help"), color="gray")
    elif ok:
        st.badge(ok_text, icon=icon("check_circle"), color="green")
    else:
        st.badge(bad_text, icon=icon("error"), color="red")
