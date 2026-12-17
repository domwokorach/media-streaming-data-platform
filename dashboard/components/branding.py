"""Brand constants and logo resolution.

This module deliberately does not import Streamlit, so the asset path and
fallback rules can be tested without the dashboard dependencies installed.
"""

import os
from pathlib import Path

APP_NAME = "Media Streaming Data Platform"
APP_TAGLINE = "Audience analytics & platform operations"

ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
LOGO_PATH = ASSETS_DIR / "images" / "media_streaming_data_platform_icon.png"

# Google Material Symbol used wherever the logo file cannot be found.
FALLBACK_ICON = ":material/database:"

# Maximum logo heights in pixels. Width follows the image's aspect ratio.
SIDEBAR_LOGO_PX = 44
COLLAPSED_LOGO_PX = 40
HEADER_LOGO_PX = 48


def resolve_logo(path: Path = LOGO_PATH) -> Path | None:
    """Return the logo path if it is a readable file, otherwise ``None``."""
    return path if path.is_file() and os.access(path, os.R_OK) else None


def brand_mark(path: Path = LOGO_PATH) -> str:
    """Return the logo file path as a string, or the Material Symbol fallback.

    The result is accepted by ``st.set_page_config(page_icon=...)`` and ``st.logo``.
    """
    logo = resolve_logo(path)
    return str(logo) if logo else FALLBACK_ICON
