"""CI/CD: workflows declared in the repository and, if configured, recent runs."""

import pandas as pd
import streamlit as st

from dashboard.adapters.github import NEEDS as GITHUB_NEEDS
from dashboard.adapters.github import GitHubActions, GitHubError
from dashboard.adapters.repository import workflows
from dashboard.components.icons import icon
from dashboard.components.states import error_state, not_configured
from dashboard.views._common import header


@st.cache_data(ttl=60, show_spinner="Loading workflow runs…")
def _runs(repository: str) -> list[dict]:
    return [run.__dict__ for run in GitHubActions(repository).runs(limit=30)]


def render() -> None:
    header("ci-cd", "Build, test and release workflows.")
    st.subheader("Workflows in this repository", anchor=False)
    st.dataframe(pd.DataFrame(workflows()), hide_index=True, width="stretch")
    st.caption("Read from .github/workflows. Every workflow declares minimal top-level "
               "permissions; deployment jobs use protected GitHub Environments.")
    st.subheader("Recent runs", anchor=False)
    github = GitHubActions()
    if not github.configured:
        not_configured("GitHub Actions", GITHUB_NEEDS,
                       "Without it, run results are not shown here; see the Actions tab on "
                       "GitHub.")
        return
    try:
        runs = _runs(github.repository)
    except GitHubError as exc:
        error_state("Workflow runs unavailable", str(exc),
                    "Check PLATFORM_GITHUB_REPOSITORY and network access, then refresh.")
        return
    frame = pd.DataFrame(runs)
    if frame.empty:
        st.caption(f"{icon('info')} No workflow runs found.")
        return
    frame["result"] = frame["conclusion"].fillna(frame["status"])
    left, right = st.columns([2, 1])
    left.dataframe(frame[["workflow", "result", "branch", "event", "commit_sha", "created_at",
                          "url"]], hide_index=True, width="stretch",
                   column_config={"url": st.column_config.LinkColumn("run", display_text="Open")})
    summary = frame.groupby(["workflow", "result"]).size().reset_index(name="runs")
    with right:
        st.markdown("**Outcomes (last 30 runs)**")
        st.bar_chart(summary, x="workflow", y="runs", color="result", height=260)
