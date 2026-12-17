"""Deployments: recorded deployment history, dry runs and workflow runs."""

import streamlit as st

from dashboard import context
from dashboard.adapters.github import NEEDS as GITHUB_NEEDS
from dashboard.adapters.github import GitHubActions, GitHubError
from dashboard.components.data_tables import data_table
from dashboard.components.deployment_logs import deployments_frame, log_viewer
from dashboard.components.icons import icon
from dashboard.components.states import empty_state, error_state, not_configured
from dashboard.views._common import header


@st.cache_data(ttl=60, show_spinner="Loading workflow runs…")
def _runs(repository: str) -> list[dict]:
    return [run.__dict__ for run in GitHubActions(repository).runs(
        limit=20, workflow_file="provision-data-product.yml")]


def render() -> None:
    header("deployments", "Deployment history with sanitised logs.")
    svc = context.service()
    env = context.environment()
    deployments = svc.deployments(env)
    st.caption("Dry runs record a plan preview and change nothing. Terraform deployments are "
               "recorded from provision-data-product workflow runs by a platform admin.")
    if not deployments:
        empty_state("No deployments recorded", f"Nothing has been deployed or dry-run in {env}.",
                    symbol="rocket_launch")
    else:
        frame = deployments_frame(deployments)
        data_table(frame, key="deployments", filter_columns=["mode", "status", "product"],
                   column_config={"run": st.column_config.LinkColumn("run", display_text="Open")},
                   default_sort="started")
        chosen = st.selectbox("Show log for", [d.id for d in deployments],
                              format_func=lambda i: next(f"{d.product} · {d.id} · {d.started_at}"
                                                         for d in deployments if d.id == i))
        log_viewer(next(d for d in deployments if d.id == chosen).log)

    st.subheader("GitHub Actions: provision-data-product", anchor=False)
    github = GitHubActions()
    if not github.configured:
        not_configured("GitHub Actions", GITHUB_NEEDS)
        return
    try:
        runs = _runs(github.repository)
    except GitHubError as exc:
        error_state("Workflow runs unavailable", str(exc),
                    "Check PLATFORM_GITHUB_REPOSITORY and network access, then refresh.")
        return
    if not runs:
        st.caption(f"{icon('info')} No runs of provision-data-product.yml yet.")
        return
    import pandas as pd

    frame = pd.DataFrame(runs)[["workflow", "status", "conclusion", "branch", "commit_sha",
                                "created_at", "url"]]
    st.dataframe(frame, hide_index=True, width="stretch",
                 column_config={"url": st.column_config.LinkColumn("run", display_text="Open")})
    st.caption("Workflow logs stay in GitHub, where repository permissions apply.")
