"""Infrastructure: GCP resources declared in Terraform, and each product's planned resources."""

import pandas as pd
import streamlit as st

from catalog.terraform import planned_resources
from dashboard import context
from dashboard.adapters import Measurement
from dashboard.adapters.repository import terraform_resources
from dashboard.components.data_tables import data_table
from dashboard.components.icons import icon
from dashboard.components.metric_cards import metric_row
from dashboard.views._common import header


def render() -> None:
    header("infrastructure", "Google Cloud resources declared in this repository's Terraform.")
    st.info("This inventory lists what Terraform *declares*, not what is deployed. The dashboard "
            "never reads Terraform state, because state can contain sensitive values.",
            icon=icon("info"))
    declared = pd.DataFrame(terraform_resources())
    platform = declared[~declared["file"].str.contains("modules/")]
    module = declared[declared["file"].str.contains("modules/")]
    metric_row([
        Measurement("Platform resources", len(platform), source="infrastructure/*.tf"),
        Measurement("Data product module resources", len(module),
                    source="infrastructure/modules/data-product"),
        Measurement("Deletion-protected", int(declared["deletion_protected"].sum()),
                    source="Terraform lifecycle settings"),
    ], icons=[icon("cloud"), icon("deployed_code"), icon("lock")])
    platform_tab, module_tab, products_tab = st.tabs(
        ["Platform resources", "Data product module", "Per-product plan preview"])
    with platform_tab:
        data_table(platform[["category", "type", "name", "file", "deletion_protected"]],
                   key="infra-platform", filter_columns=["category"], default_sort="category")
    with module_tab:
        data_table(module[["category", "type", "name", "deletion_protected"]], key="infra-module",
                   filter_columns=["category"])
    with products_tab:
        svc = context.service()
        rows = []
        for product in svc.catalogue:
            for resource in planned_resources(product, svc.policy):
                rows.append({"product": product.metadata.name,
                             "environment": product.spec.environment,
                             "project": svc.policy.project_for(product),
                             "resource": resource.address, "detail": resource.detail})
        data_table(pd.DataFrame(rows), key="infra-products",
                   filter_columns=["product", "environment"],
                   empty_message="No catalogue products.")
