"""Page registry: one place that defines every page, its icon, section and data mode."""

from dataclasses import dataclass
from importlib import import_module

import streamlit as st

from dashboard.components.icons import icon


@dataclass(frozen=True)
class PageSpec:
    key: str
    title: str
    icon: str
    section: str
    module: str  # module in dashboard.views that exposes render()
    data: str  # what the page reads: "local", "repository", "integration" or "mixed"
    dev_only: bool = False

    def render(self) -> None:
        import_module(f"dashboard.views.{self.module}").render()


PAGES = (
    PageSpec("overview", "Overview", "dashboard", "Platform", "overview", "mixed"),
    PageSpec("data-products", "Data Products", "database", "Platform", "data_products",
             "repository"),
    PageSpec("self-service", "Self-Service", "construction", "Platform", "self_service",
             "local"),
    PageSpec("infrastructure", "Infrastructure", "cloud", "Operations", "infrastructure",
             "repository"),
    PageSpec("pipelines", "Pipelines", "account_tree", "Operations", "pipelines", "mixed"),
    PageSpec("analytics", "Analytics", "analytics", "Operations", "analytics", "local"),
    PageSpec("observability", "Observability", "monitoring", "Operations",
             "observability", "mixed"),
    PageSpec("deployments", "Deployments", "rocket_launch", "Operations", "deployments",
             "mixed"),
    PageSpec("ci-cd", "CI/CD", "integration_instructions", "Operations", "cicd", "mixed"),
    PageSpec("security", "Security", "shield", "Governance", "security", "repository"),
    PageSpec("governance", "Governance", "policy", "Governance", "governance", "repository"),
    PageSpec("cost-management", "Cost Management", "payments", "Governance",
             "cost_management", "integration"),
    PageSpec("documentation", "Documentation", "menu_book", "Help", "documentation",
             "repository"),
    PageSpec("settings", "Settings", "settings", "Help", "settings", "local"),
    PageSpec("component-gallery", "Component Gallery", "palette", "Help",
             "component_gallery", "local", dev_only=True),
)
SPECS = {spec.key: spec for spec in PAGES}

DATA_LABELS = {
    "local": ("Local data", "science", "gray",
              "Reads the local SQLite stores on this machine (synthetic data)."),
    "repository": ("From repository", "folder", "gray",
                   "Reads files in this Git repository: declared, not necessarily deployed."),
    "integration": ("Needs integration", "cloud_off", "orange",
                    "Shows data only when an external integration is configured."),
    "mixed": ("Local + integrations", "hub", "gray",
              "Local data, plus GCP or GitHub data when those integrations are configured."),
}


def build(dev_tools: bool) -> dict[str, list]:
    sections: dict[str, list] = {}
    for spec in PAGES:
        if spec.dev_only and not dev_tools:
            continue
        page = st.Page(spec.render, title=spec.title, icon=icon(spec.icon), url_path=spec.key,
                       default=spec.key == "overview")
        sections.setdefault(spec.section, []).append(page)
    return sections


def page(key: str) -> st.Page:
    """A page object for st.page_link and st.switch_page."""
    spec = SPECS[key]
    return st.Page(spec.render, title=spec.title, icon=icon(spec.icon), url_path=spec.key,
                   default=key == "overview")
