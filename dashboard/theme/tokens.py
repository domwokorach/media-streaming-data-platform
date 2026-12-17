"""Design tokens: the single source for colours, spacing, radius and icon sizes.

.streamlit/config.toml applies the colour tokens to Streamlit's native theme;
tests/test_components.py checks that the two stay in step.
"""

from dataclasses import dataclass

PRIMARY = "#2563EB"
PRIMARY_HOVER = "#1D4ED8"
SECONDARY = "#64748B"
SUCCESS = "#16A34A"
WARNING = "#D97706"
ERROR = "#DC2626"
INFO = "#0284C7"


@dataclass(frozen=True)
class Palette:
    background: str
    surface: str
    text: str
    border: str


LIGHT = Palette(background="#F8FAFC", surface="#FFFFFF", text="#0F172A", border="#E2E8F0")
DARK = Palette(background="#0F172A", surface="#1E293B", text="#F1F5F9", border="#334155")

SPACING_PX = (4, 8, 12, 16, 24, 32, 48)
RADIUS_PX = 8
ICON_SIZES_PX = (16, 20, 24, 32)
FONT_STACK = 'Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'

# Streamlit's named colours (used by st.badge and coloured Markdown) for each semantic role.
# The hex values above are applied to these names in .streamlit/config.toml.
SEMANTIC = {
    "primary": "blue",
    "success": "green",
    "warning": "orange",
    "error": "red",
    "info": "blue",
    "neutral": "gray",
}


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG 2.2 contrast ratio between two hex colours."""

    def luminance(hex_colour: str) -> float:
        channels = [int(hex_colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


# Text shades for status colours. The brand tokens above are used for icons, borders and
# chart marks (WCAG non-text contrast, 3:1); text needs 4.5:1, so each theme gets shades
# that pass on both its background and its surface colour.
TEXT_ON_LIGHT = {
    "blue": "#1D4ED8",
    "green": "#15803D",
    "orange": "#B45309",
    "red": "#B91C1C",
    "gray": "#475569",
    "link": "#1D4ED8",
}
TEXT_ON_DARK = {
    "blue": "#93C5FD",
    "green": "#4ADE80",
    "orange": "#FBBF24",
    "red": "#FCA5A5",
    "gray": "#CBD5E1",
    "link": "#93C5FD",
}

# Categorical chart colours, in order. Each passes 3:1 against its theme's surfaces.
CHART_COLOURS_LIGHT = (PRIMARY, "#0D9488", WARNING, "#7C3AED", "#DB2777", SECONDARY)
CHART_COLOURS_DARK = ("#60A5FA", "#2DD4BF", "#FBBF24", "#A78BFA", "#F472B6", "#94A3B8")
