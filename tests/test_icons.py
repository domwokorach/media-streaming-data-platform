"""The Material Symbols registry is complete, valid and used consistently."""

import re
from pathlib import Path

import pytest

from dashboard.components.icons import (
    NAMES,
    REGISTRY,
    category_of,
    google_fonts_stylesheet,
    icon,
    icon_html,
)

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "Navigation": "dashboard home menu menu_open apps",
    "Data products": "database dataset table_chart schema",
    "Infrastructure": "cloud dns storage developer_board",
    "Self-service": "add_circle construction build auto_awesome",
    "Pipelines": "account_tree conversion_path sync hub",
    "Monitoring": "monitoring analytics query_stats speed",
    "Security": "security shield lock verified_user",
    "Governance": "policy admin_panel_settings assignment",
    "CI/CD": "integration_instructions terminal deployed_code",
    "Deployment": "rocket_launch cloud_upload cloud_download",
    "Teams": "groups person group_add manage_accounts",
    "Documentation": "description menu_book article help",
    "Success": "check_circle verified done_all",
    "Warning": "warning error report_problem",
    "Failure": "cancel dangerous error",
    "Status": "pending schedule progress_activity",
    "Actions": "add edit delete refresh search filter_list",
    "Navigation controls": "arrow_back arrow_forward chevron_right expand_more",
    "File management": "folder upload_file download content_copy",
    "Appearance": "light_mode dark_mode contrast palette",
    "Notifications": "notifications notifications_active notifications_off",
    "Settings": "settings tune display_settings",
    "Media": "play_circle movie videocam live_tv",
    "Cost management": "payments savings account_balance_wallet",
}
STATUS_ICONS = {"edit_document", "fact_check", "pending", "verified", "progress_activity",
                "check_circle", "warning", "error", "delete_sweep", "archive", "help"}


@pytest.mark.parametrize("category,names", REQUIRED.items())
def test_required_icons_are_registered(category, names):
    assert set(names.split()) <= set(REGISTRY[category])


def test_every_registered_icon_exists_in_installed_streamlit():
    material = pytest.importorskip("streamlit.material_icon_names")
    from streamlit.string_util import validate_material_icon

    missing = sorted(NAMES - set(material.ALL_MATERIAL_ICONS))
    assert not missing, f"not in Streamlit's Material Symbols list: {missing}"
    for name in NAMES:
        validate_material_icon(icon(name))  # raises if Streamlit would reject it


def test_status_model_icons_are_registered():
    assert STATUS_ICONS <= NAMES


def test_unregistered_icons_are_refused():
    assert icon("database") == ":material/database:"
    with pytest.raises(KeyError, match="not in the icon registry"):
        icon("rocket")
    assert category_of("error") == "Warning"


def test_icon_html_accessibility_and_options():
    decorative = icon_html("cloud")
    assert 'aria-hidden="true"' in decorative and "Material Symbols Rounded" in decorative
    labelled = icon_html("cloud", label='Cloud <"status">', variant="sharp", size=32, weight=600,
                         fill=True, colour="#2563EB")
    assert 'role="img"' in labelled and 'aria-label="Cloud &lt;&quot;status&quot;&gt;"' in labelled
    assert "title=" in labelled and "Material Symbols Sharp" in labelled
    assert "'FILL' 1,'wght' 600" in labelled and "color:#2563EB" in labelled
    for kwargs in ({"variant": "two-tone"}, {"size": 18}, {"weight": 450},
                   {"colour": "red;background:url(x)"}):
        with pytest.raises(ValueError):
            icon_html("cloud", **kwargs)


def test_google_fonts_stylesheet_is_explicit():
    link = google_fonts_stylesheet(("outlined",))
    assert link.startswith('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?')
    assert "Material+Symbols+Outlined" in link and "Rounded" not in link


def test_dashboard_uses_the_registry_not_literal_shortcodes_or_emoji():
    emoji = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
    for path in (ROOT / "dashboard").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        literal = re.findall(r":material/([a-z_]+):", text)
        allowed = {"database"} if path.name in ("branding.py", "icons.py") else set()
        assert set(literal) <= allowed, f"{path.name} hard-codes {literal}; use icon()"
        assert not emoji.search(text), f"{path.name} contains an emoji"
