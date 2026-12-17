"""Security: IAM declared in Terraform, platform controls and workflow permissions."""

import pandas as pd
import streamlit as st

from dashboard import context
from dashboard.adapters.repository import terraform_resources, workflows
from dashboard.components.data_tables import data_table
from dashboard.components.icons import icon
from dashboard.views._common import header

CONTROLS = [
    ("Schema and policy validation", "Every manifest, in the UI, CLI and CI",
     "catalog/validation.py"),
    ("Public principals blocked", "allUsers / allAuthenticatedUsers rejected by schema and module",
     "catalog/manifest.py, modules/data-product/variables.tf"),
    ("Approved principals only", "Readers and writers must be listed in policy",
     "catalogue/policy.yaml"),
    ("Separation of duties", "Requesters cannot approve their own requests",
     "catalog/provisioning.py"),
    ("Production approvals", "Production needs two distinct approvers", "catalogue/policy.yaml"),
    ("No browser-side execution", "The dashboard never runs Terraform or shell commands",
     "catalog/provisioning.py"),
    ("Deployment evidence", "Only platform admins record workflow runs; only then Active",
     "catalog/provisioning.py"),
    ("Conflict prevention", "One open request per product and environment; serialised writes",
     "catalog/provisioning.py"),
    ("Append-only audit", "Database triggers reject audit updates and deletes",
     "catalog/provisioning.py"),
    ("Log sanitisation", "Tokens, keys and secret assignments redacted before storage",
     "catalog/sanitise.py"),
    ("Deletion protection", "Datasets use prevent_destroy; data is kept on decommission",
     "infrastructure/modules/data-product/main.tf"),
    ("Per-product state", "Separate Terraform state prefix per product and environment",
     "catalog/terraform.py"),
]


def render() -> None:
    header("security", "Security controls and IAM declared in the repository.")
    config = context.settings()
    actor = context.identity()
    if config.demo:
        st.warning("Demonstration mode: identities are chosen in the sidebar and are not "
                   "authenticated. Set PLATFORM_MODE=production and configure Streamlit "
                   "authentication (OIDC) before sharing the dashboard.", icon=icon("warning"))
    st.markdown(f"{icon('person')} Current identity: **{actor.name if actor else 'none'}** "
                f"({actor.source if actor else 'read-only'}). Roles: "
                f"{', '.join(context.roles(actor))}.")
    st.subheader("Platform controls", anchor=False)
    st.dataframe(pd.DataFrame(CONTROLS, columns=["control", "behaviour", "where"]),
                 hide_index=True, width="stretch")
    st.caption("Controls implemented in code and covered by tests/test_security.py and "
               "tests/test_provisioning.py. No external security assessment has been done.")
    st.subheader("IAM bindings declared in Terraform", anchor=False)
    iam = pd.DataFrame([r for r in terraform_resources() if r["category"] == "IAM"])
    data_table(iam[["type", "name", "role", "member", "file"]], key="iam",
               filter_columns=["type"], default_sort="type")
    st.subheader("Workflow permissions", anchor=False)
    st.dataframe(pd.DataFrame(workflows())[["file", "permissions", "protected_environments"]],
                 hide_index=True, width="stretch")
    st.subheader("Approvers and administrators", anchor=False)
    policy = context.service().policy
    st.markdown(f"**Approvers:** {', '.join(policy.approvers)}  \n"
                f"**Platform admins:** {', '.join(policy.platform_admins)}")
    st.caption("Source: catalogue/policy.yaml. Changes to it should need platform team review.")
