"""YAML preview with copy (st.code's copy button) and download."""

import streamlit as st

from dashboard.components.icons import icon


def yaml_preview(text: str, *, file_name: str, key: str, label: str = "Download YAML") -> None:
    st.code(text, language="yaml", line_numbers=False)
    st.caption(f"{icon('content_copy')} Use the copy button in the top-right corner of the block "
               "to copy the configuration.")
    st.download_button(label, text, file_name=file_name, mime="application/yaml",
                       icon=icon("download"), key=key)
