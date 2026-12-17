"""Confirmation dialogs for consequential actions.

The dialog shows the environment, the affected resources, the impact and the required
authorisation. It only collects intent: the service layer re-checks identity, state and
(for destructive actions) the typed confirmation before anything changes.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import streamlit as st

from catalog.provisioning import ProvisioningError
from dashboard.components.icons import icon


@dataclass(frozen=True)
class Confirmation:
    title: str
    action_label: str
    environment: str
    resources: Sequence[str]
    impact: str
    authorisation: str
    destructive: bool = False
    confirm_text: str | None = None  # text the user must type, for destructive actions
    needs_reason: bool = False
    symbol: str = "warning"
    extra: dict = field(default_factory=dict)


def confirmation_summary(c: Confirmation) -> str:
    resources = "\n".join(f"- `{r}`" for r in c.resources) or "- (none)"
    return (f"**Environment:** `{c.environment}`\n\n**Affected resources:**\n{resources}\n\n"
            f"**Impact:** {c.impact}\n\n**Required authorisation:** {c.authorisation}")


def open_confirmation(c: Confirmation, on_confirm: Callable[[str, str], object],
                      on_done: Callable[[object], None] | None = None) -> None:
    """Open a modal dialog.

    ``on_confirm(reason, typed_confirmation)`` calls the service, which checks the typed
    text itself; service errors are shown inside the dialog.
    """

    @st.dialog(c.title, icon=icon(c.symbol), width="medium")
    def dialog() -> None:
        st.markdown(confirmation_summary(c))
        if c.destructive:
            st.warning("This action cannot be undone from the dashboard.", icon=icon("dangerous"))
        reason = st.text_area("Reason", max_chars=500) if c.needs_reason else ""
        typed = ""
        if c.confirm_text:
            typed = st.text_input(f"Type `{c.confirm_text}` to confirm")
        disabled = bool(c.confirm_text) and typed != c.confirm_text
        left, right = st.columns(2)
        if left.button("Cancel", icon=icon("cancel"), width="stretch"):
            st.rerun()
        if right.button(c.action_label, type="primary", disabled=disabled, width="stretch",
                        icon=icon("dangerous" if c.destructive else "check_circle")):
            try:
                result = on_confirm(reason or "", typed)
            except ProvisioningError as exc:  # includes NotAuthorised
                st.error(str(exc), icon=icon("error"))
                return
            if on_done:
                on_done(result)
            st.rerun()

    dialog()
