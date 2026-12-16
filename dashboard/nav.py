"""Page registry so pages can link to each other (filled in by dashboard/app.py)."""
from __future__ import annotations

import streamlit as st

PAGES: dict = {}


def link(key: str, label: str, icon: str | None = None):
    p = PAGES.get(key)
    if p is not None:
        st.page_link(p, label=label, icon=icon)


def go(key: str):
    p = PAGES.get(key)
    if p is not None:
        st.switch_page(p)
