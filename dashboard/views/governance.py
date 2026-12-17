"""Governance: ownership, classification, retention and access across products."""

import pandas as pd
import streamlit as st

from dashboard import context
from dashboard.components.data_tables import data_table
from dashboard.components.icons import icon
from dashboard.views._common import header


def render() -> None:
    header("governance", "Ownership, classification, retention and access for every product.")
    svc = context.service()
    rows = [{
        "product": p.metadata.name, "environment": p.spec.environment,
        "owner": p.metadata.owner, "domain": p.metadata.domain or "—",
        "classification": p.spec.governance.classification,
        "personal_data": "Yes" if p.spec.governance.contains_personal_data else "No",
        "retention_days": (p.spec.infrastructure.bigquery.retention_days
                           if p.spec.infrastructure.bigquery else None),
        "readers": ", ".join(p.spec.access.readers) or "—",
        "writers": ", ".join(p.spec.access.writers) or "—",
    } for p in svc.catalogue]
    data_table(pd.DataFrame(rows), key="governance",
               filter_columns=["owner", "classification", "environment"],
               empty_message="No catalogue products.")

    st.subheader("Policy", anchor=False)
    policy = svc.policy
    left, right = st.columns(2)
    with left:
        st.markdown(f"**{icon('lock')} Retention by classification**")
        st.dataframe(pd.DataFrame([{"classification": k, "min_days": v.min_days,
                                    "max_days": v.max_days} for k, v in policy.retention.items()]),
                     hide_index=True, width="stretch")
        st.markdown(f"**{icon('dns')} Environments**")
        st.dataframe(pd.DataFrame([{"environment": k, "approved_projects": ", ".join(v.projects),
                                    "approvals_required": v.approvals_required}
                                   for k, v in policy.environments.items()]),
                     hide_index=True, width="stretch")
    with right:
        st.markdown(f"**{icon('groups')} Teams**")
        st.dataframe(pd.DataFrame([{"team": k, "members": ", ".join(v)}
                                   for k, v in policy.teams.items()]),
                     hide_index=True, width="stretch")
        st.markdown(f"**{icon('verified_user')} Approved principals**")
        st.dataframe(pd.DataFrame([{"principal": k, "iam_member": v}
                                   for k, v in policy.principals.items()]),
                     hide_index=True, width="stretch")
        st.markdown(f"**{icon('cloud')} Approved regions:** {', '.join(policy.regions)}")
    st.caption("Rules: personal data must be confidential or restricted; production products "
               "need a description and a domain and cannot be public; monitoring and IAM cannot "
               "be disabled. Source: catalog/manifest.py, catalog/validation.py and "
               "catalogue/policy.yaml.")
