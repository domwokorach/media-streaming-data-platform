"""Central Google Material Symbols registry.

Use ``icon("database")`` wherever Streamlit accepts an icon (``icon=`` arguments,
``st.Page``, ``st.badge``) or in Markdown text. Names outside the registry raise
``KeyError``, so every icon in the app is reviewed, consistent and checked by tests
against the list bundled with the installed Streamlit version.

Streamlit renders ``:material/<name>:`` with its bundled Material Symbols **Rounded**
font (unfilled, weight 400). No icon files or CDN requests are needed for that.

``icon_html`` produces markup for custom HTML components that need the Outlined or
Sharp style, a filled state, or a different size, weight or colour. Those styles need
the matching Google Fonts stylesheet, which the app loads only when
``PLATFORM_ICON_FONTS=google`` is set (see docs/material-symbols.md).
"""

import html
from typing import Literal

Variant = Literal["rounded", "outlined", "sharp"]

REGISTRY: dict[str, tuple[str, ...]] = {
    "Navigation": ("dashboard", "home", "menu", "menu_open", "apps"),
    "Data products": ("database", "dataset", "table_chart", "schema"),
    "Infrastructure": ("cloud", "dns", "storage", "developer_board"),
    "Self-service": ("add_circle", "construction", "build", "auto_awesome"),
    "Pipelines": ("account_tree", "conversion_path", "sync", "hub"),
    "Monitoring": ("monitoring", "analytics", "query_stats", "speed"),
    "Security": ("security", "shield", "lock", "verified_user"),
    "Governance": ("policy", "admin_panel_settings", "assignment"),
    "CI/CD": ("integration_instructions", "terminal", "deployed_code"),
    "Deployment": ("rocket_launch", "cloud_upload", "cloud_download"),
    "Teams": ("groups", "person", "group_add", "manage_accounts"),
    "Documentation": ("description", "menu_book", "article", "help"),
    "Success": ("check_circle", "verified", "done_all"),
    "Warning": ("warning", "error", "report_problem"),
    "Failure": ("cancel", "dangerous", "error"),
    "Status": ("pending", "schedule", "progress_activity"),
    "Actions": ("add", "edit", "delete", "refresh", "search", "filter_list"),
    "Navigation controls": ("arrow_back", "arrow_forward", "chevron_right", "expand_more"),
    "File management": ("folder", "upload_file", "download", "content_copy"),
    "Appearance": ("light_mode", "dark_mode", "contrast", "palette"),
    "Notifications": ("notifications", "notifications_active", "notifications_off"),
    "Settings": ("settings", "tune", "display_settings"),
    "Media": ("play_circle", "movie", "videocam", "live_tv"),
    "Cost management": ("payments", "savings", "account_balance_wallet"),
    # Lifecycle and supporting icons used by the status model and pages.
    "Lifecycle": ("edit_document", "fact_check", "delete_sweep", "archive", "unpublished",
                  "science", "visibility", "link", "cloud_off", "info", "history",
                  "data_check", "timer", "commit", "rule"),
}

NAMES: frozenset[str] = frozenset(name for names in REGISTRY.values() for name in names)
SIZES_PX = (16, 20, 24, 32)
WEIGHTS = (100, 200, 300, 400, 500, 600, 700)
FONT_FAMILIES: dict[str, str] = {
    "rounded": "Material Symbols Rounded",
    "outlined": "Material Symbols Outlined",
    "sharp": "Material Symbols Sharp",
}


def icon(name: str) -> str:
    """Streamlit shortcode for a registered icon, e.g. ``:material/database:``."""
    if name not in NAMES:
        raise KeyError(f"{name!r} is not in the icon registry (dashboard/components/icons.py)")
    return f":material/{name}:"


def category_of(name: str) -> str:
    return next(category for category, names in REGISTRY.items() if name in names)


def icon_html(name: str, *, label: str | None = None, variant: Variant = "rounded",
              size: int = 20, weight: int = 400, fill: bool = False,
              colour: str | None = None) -> str:
    """Markup for a Material Symbol in custom HTML.

    With ``label``, the icon is exposed to assistive technology with that name and a
    tooltip; without it the icon is decorative and hidden from screen readers.
    """
    icon(name)  # validate
    if variant not in FONT_FAMILIES:
        raise ValueError(f"variant must be one of {sorted(FONT_FAMILIES)}")
    if size not in SIZES_PX:
        raise ValueError(f"size must be one of {SIZES_PX}")
    if weight not in WEIGHTS:
        raise ValueError(f"weight must be one of {WEIGHTS}")
    style = [
        f"font-family:'{FONT_FAMILIES[variant]}'",
        f"font-size:{size}px",
        "line-height:1",
        "vertical-align:middle",
        f"font-variation-settings:'FILL' {int(fill)},'wght' {weight},'GRAD' 0,'opsz' {size}",
    ]
    if colour:
        if not (colour.startswith("#") and len(colour) in (4, 7)
                and all(c in "0123456789abcdefABCDEF" for c in colour[1:])):
            raise ValueError("colour must be a hex colour such as #2563EB")
        style.append(f"color:{colour}")
    accessibility = (
        f'role="img" aria-label="{html.escape(label)}" title="{html.escape(label)}"'
        if label else 'aria-hidden="true"'
    )
    return (f'<span class="material-symbols-{variant}" style="{";".join(style)}" '
            f"{accessibility}>{name}</span>")


def google_fonts_stylesheet(variants: tuple[Variant, ...] = ("outlined", "sharp")) -> str:
    """A <link> for the Google Fonts variable icon fonts (only when explicitly enabled)."""
    families = "&".join(
        f"family={FONT_FAMILIES[v].replace(' ', '+')}:opsz,wght,FILL,GRAD@20..48,100..700,0..1,0"
        for v in variants
    )
    return f'<link rel="stylesheet" href="https://fonts.googleapis.com/css2?{families}">'
