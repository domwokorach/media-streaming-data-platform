"""Deployment history and sanitised logs."""

from collections.abc import Sequence

import pandas as pd
import streamlit as st

from catalog.provisioning import Deployment
from catalog.sanitise import sanitise
from dashboard.components.icons import icon

MODE_LABELS = {"dry_run": "Dry run (no changes)", "terraform": "Terraform apply (recorded)"}


def deployments_frame(deployments: Sequence[Deployment]) -> pd.DataFrame:
    rows = [{
        "deployment": d.id,
        "product": d.product,
        "environment": d.environment,
        "mode": MODE_LABELS.get(d.mode, d.mode),
        "status": d.status.replace("_", " "),
        "commit": (d.commit_sha or "")[:12] or "—",
        "workflow": d.workflow or "—",
        "started": d.started_at,
        "finished": d.finished_at or "—",
        "duration_s": d.duration_seconds,
        "plan": d.plan_ref or "—",
        "run": d.run_url,
    } for d in deployments]
    return pd.DataFrame(rows, columns=["deployment", "product", "environment", "mode", "status",
                                       "commit", "workflow", "started", "finished", "duration_s",
                                       "plan", "run"])


def log_viewer(text: str, *, title: str = "Log") -> None:
    """Logs are sanitised when stored; sanitising again on display is defence in depth."""
    st.markdown(f"**{icon('terminal')} {title}**")
    st.code(sanitise(text) or "(empty)", language="text", wrap_lines=True)
    st.caption("Credentials and tokens are redacted before logs are stored and shown.")
