"""Cost Management: shows real billing data only; nothing is estimated without a source."""

import streamlit as st

from dashboard.adapters import unavailable
from dashboard.components.icons import icon
from dashboard.components.metric_cards import metric_row
from dashboard.components.states import not_configured
from dashboard.views._common import header


def render() -> None:
    header("cost-management", "Cloud costs and budgets for the platform and data products.")
    reason = "No Cloud Billing export to BigQuery is configured."
    metric_row([unavailable("Month-to-date cost (actual)", reason, "Cloud Billing export"),
                unavailable("Forecast (estimate)", reason, "Cloud Billing export"),
                unavailable("Budget", "No budget is defined.", "Cloud Billing budgets")],
               icons=[icon("payments"), icon("savings"), icon("account_balance_wallet")])
    not_configured("Cloud Billing export", ("GCP_BILLING_EXPORT_TABLE",),
                   "The platform does not estimate costs from resource counts, because that "
                   "would not reflect usage-based pricing.")
    st.markdown("**What would appear here when configured**")
    st.markdown("- Actual cost by data product, using the `data-product` and `environment` "
                "labels the module applies to every resource.\n"
                "- Forecasts and budgets, clearly labelled as estimates.\n"
                "- Cost per environment and owner.")
    st.caption("The project currently has billing disabled (see docs/verification.md), so no "
               "cost data exists.")
