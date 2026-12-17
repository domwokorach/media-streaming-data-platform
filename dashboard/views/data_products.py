"""Data Products: the searchable catalogue of reviewed manifests."""

import pandas as pd
import streamlit as st

from catalog.provisioning import Status
from catalog.registry import search
from dashboard import context
from dashboard.components.data_tables import paginate
from dashboard.components.icons import icon
from dashboard.components.product_cards import product_card, product_detail
from dashboard.components.states import empty_state
from dashboard.components.status_indicators import status_text
from dashboard.navigation import page
from dashboard.views._common import header

PAGE_SIZE = 9


def render() -> None:
    header("data-products", "Discover data products registered in catalogue/products.")
    svc = context.service()
    entries = context.catalogue()
    products = [e.product for e in entries if e.product]

    controls = st.columns([3, 2, 2, 2, 2])
    query = controls[0].text_input("Search", placeholder="Search name, description, owner…",
                                   icon=icon("search"), label_visibility="collapsed")
    owners = sorted({p.metadata.owner for p in products})
    domains = sorted({p.metadata.domain for p in products if p.metadata.domain})
    owner = controls[1].selectbox("Owner", [None, *owners], format_func=lambda v: v or "All owners",
                                  label_visibility="collapsed")
    domain = controls[2].selectbox("Domain", [None, *domains],
                                   format_func=lambda v: v or "All domains",
                                   label_visibility="collapsed")
    environment = controls[3].selectbox("Environment", [None, "dev", "staging", "prod"],
                                        format_func=lambda v: v or "All environments",
                                        label_visibility="collapsed")
    classification = controls[4].selectbox(
        "Classification", [None, "public", "internal", "confidential", "restricted"],
        format_func=lambda v: v or "All classifications", label_visibility="collapsed")
    found = search(entries, query, owner=owner, domain=domain, environment=environment,
                   classification=classification)

    statuses = {}
    for entry in found:
        if entry.product:
            statuses[entry.path] = svc.product_status(entry.product.metadata.name,
                                                      entry.product.spec.environment)
        else:
            statuses[entry.path] = (Status.UNKNOWN, None)

    cards, table = st.tabs(["Cards", "Table"])
    if not found:
        with cards:
            empty_state("No data products match",
                        "Clear the search and filters, or create a new data product.",
                        symbol="search")
            st.page_link(page("self-service"), label="Create a data product",
                         icon=icon("add_circle"))
        return
    with cards:
        page_number = st.session_state.get("catalogue-page", 1)
        visible, pages = paginate(pd.DataFrame({"i": range(len(found))}), page_number, PAGE_SIZE)
        columns = st.columns(3)
        for slot, index in enumerate(visible["i"]):
            entry = found[index]
            status, request = statuses[entry.path]
            with columns[slot % 3]:
                if product_card(entry, status, request, key=f"card-{entry.path.name}"):
                    st.session_state["selected-product"] = str(entry.path)
        if pages > 1:
            st.number_input("Page", 1, pages, key="catalogue-page")
    with table:
        rows = [{
            "name": e.name,
            "owner": e.product.metadata.owner if e.product else "—",
            "domain": (e.product.metadata.domain or "—") if e.product else "—",
            "environment": e.product.spec.environment if e.product else "—",
            "status": status_text(statuses[e.path][0]),
            "classification": e.product.spec.governance.classification if e.product else "—",
            "capabilities": ", ".join(e.product.capabilities()) if e.product else "—",
            "last_updated": e.modified.strftime("%Y-%m-%d %H:%M UTC"),
        } for e in found]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Status is Validated until a provisioning request records deployment "
                   "evidence. Nothing is shown as Active without a recorded workflow run.")

    selected = next((e for e in found if str(e.path) == st.session_state.get("selected-product")),
                    None)
    if selected:
        st.divider()
        status, request = statuses[selected.path]
        product_detail(selected, status, request, svc.policy)
