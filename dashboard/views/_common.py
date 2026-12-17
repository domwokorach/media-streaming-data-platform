"""Helpers shared by page modules."""

from dashboard.components.header import page_header


def header(key: str, description: str) -> None:
    from dashboard.navigation import DATA_LABELS, SPECS

    spec = SPECS[key]
    page_header(spec.title, spec.icon, spec.section, description, DATA_LABELS[spec.data])
