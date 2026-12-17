"""Inline validation results with a fix for every problem."""

from collections.abc import Sequence

import streamlit as st

from catalog.validation import Issue
from dashboard.components.icons import icon


def issues_markdown(issues: Sequence[Issue]) -> str:
    lines = []
    for issue in issues:
        line = f"- `{issue.location}`: {issue.message}"
        if issue.remediation:
            line += f"  \n  *Fix:* {issue.remediation}"
        lines.append(line)
    return "\n".join(lines)


def render_issues(issues: Sequence[Issue], *, success: str = "Configuration is valid.") -> bool:
    """Show errors, then warnings. Returns True when there are no errors."""
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity != "error"]
    if errors:
        st.error(f"**{len(errors)} problem(s) to fix**\n\n" + issues_markdown(errors),
                 icon=icon("error"))
    if warnings:
        st.warning(f"**{len(warnings)} recommendation(s)**\n\n" + issues_markdown(warnings),
                   icon=icon("warning"))
    if not errors:
        st.success(success, icon=icon("check_circle"))
    return not errors
