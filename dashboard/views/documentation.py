"""Documentation: onboarding, architecture, runbooks and decisions from the repository."""

import streamlit as st

from dashboard.adapters.repository import documents
from dashboard.components.icons import icon
from dashboard.views._common import header

START = ("Onboarding", "Self service", "Architecture")


def render() -> None:
    header("documentation", "Onboarding, architecture, runbooks and decisions.")
    docs = documents()
    titles = list(docs)
    default = next((t for t in START if t in docs), titles[0])
    left, right = st.columns([1, 3])
    with left:
        query = st.text_input("Filter", placeholder="Filter documents", icon=icon("search"),
                              label_visibility="collapsed")
        visible = [t for t in titles if query.lower() in t.lower()] or titles
        chosen = st.radio("Document", visible, index=visible.index(default)
                          if default in visible else 0, label_visibility="collapsed")
    with right:
        path = docs[chosen]
        st.caption(f"{icon('article')} {path.name}")
        text = path.read_text(encoding="utf-8")
        # Relative images and links point into the repository and do not resolve here.
        st.markdown(text, unsafe_allow_html=False)
