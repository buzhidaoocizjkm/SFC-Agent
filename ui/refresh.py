"""Refresh the current UI region; full reruns remain a safe initial-run fallback."""

import streamlit as st
from streamlit.errors import StreamlitAPIException


def refresh():
    try:
        st.rerun(scope="fragment")
    except StreamlitAPIException:
        st.rerun()
