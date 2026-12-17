"""Shared look for the Streamlit dashboard, matching the web dashboard (dashboard/web/tokens.css).

Colours come from the Streamlit theme in .streamlit/config.toml. This module adds typography (Inter, Roboto Mono,
Material Symbols), card-style metrics and sidebar branding. It only injects static CSS, never user data.
"""
import streamlit as st

FONTS = (
    "@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&"
    "family=Roboto+Mono:wght@400;500&display=swap');"
)

CSS = FONTS + """
html, body, .stApp, .stApp [class*="st-"]:not([data-testid="stIconMaterial"]):not([class*="material"]) {
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif; }
/* Streamlit's own icons are a ligature font: never override it, or they render as words like "keyboard_double_arrow_right" */
[data-testid="stIconMaterial"], [class*="material-symbols"] { font-family: 'Material Symbols Rounded', 'Material Symbols Outlined' !important; }
code, pre, [data-testid="stCode"] * { font-family: 'Roboto Mono', ui-monospace, monospace !important; }
.block-container { padding-top: 2rem; max-width: 1440px; }
h1 { font-size: 1.5rem !important; font-weight: 600 !important; letter-spacing: -0.01em; }
h2, h3 { font-weight: 600 !important; letter-spacing: -0.005em; }
h3 { font-size: 1.15rem !important; }
[data-testid="stMetric"] {
  background: var(--secondary-background-color, transparent);
  border: 1px solid rgba(128, 128, 128, .28); border-radius: 12px; padding: 14px 16px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .06);
}
[data-testid="stMetricLabel"] p { font-size: .8125rem; opacity: .75; }
[data-testid="stMetricValue"] { font-size: 1.6rem; font-weight: 600; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
[data-testid="stSidebar"] { border-right: 1px solid rgba(128, 128, 128, .28); }
[data-testid="stDataFrame"], [data-testid="stExpander"] { border-radius: 12px; }
.brand { display: flex; gap: 10px; align-items: center; margin: 0 0 1rem; }
.brand .mark { width: 32px; height: 32px; border-radius: 8px; background: #2563EB; color: #fff; display: grid; place-items: center; font-size: 18px; }
.brand b { display: block; font-size: .95rem; line-height: 1.2; }
.brand small { opacity: .7; font-size: .75rem; }
.source { display: inline-flex; gap: 6px; align-items: center; font-size: .75rem; padding: 2px 10px; border-radius: 999px;
  border: 1px solid rgba(128, 128, 128, .35); opacity: .9; margin: 0 6px 6px 0; }
@media (max-width: 640px) { .block-container { padding: 3.5rem .75rem 4rem; } }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
"""


def apply() -> None:
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


def brand() -> None:
    st.markdown(
        '<div class="brand"><span class="mark">▮</span><div><b>Media Streaming</b><small>Data Platform</small></div></div>',
        unsafe_allow_html=True,
    )


def source(label: str, classification: str) -> None:
    """Provenance badge, same wording as the web dashboard's SourceBadge."""
    st.markdown(f'<span class="source">{label} · {classification}</span>', unsafe_allow_html=True)


def accent() -> str:
    """Chart colour for the active Streamlit theme (token --primary)."""
    theme = getattr(getattr(st, "context", None), "theme", None)
    return "#60A5FA" if getattr(theme, "type", None) == "dark" else "#2563EB"
