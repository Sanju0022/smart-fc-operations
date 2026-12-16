"""Helpers shared by pages."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import data

DAY_ABBR = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri", 5: "Sat", 6: "Sun"}


def focus_day() -> str:
    return st.session_state.get("focus_day", "All week")


def set_focus_from_chart(chart_key: str):
    """Callback: clicking a day bar sets the global focus day."""
    ev = st.session_state.get(chart_key)
    try:
        pts = ev["selection"]["points"]
    except (TypeError, KeyError):
        return
    if pts:
        x = pts[0].get("customdata", [None])[0] if pts[0].get("customdata") else pts[0].get("x")
        days = data.kpis()["daily_service"].order_date.tolist()
        if x in days:
            st.session_state.focus_day = x


def day_short(d: str) -> str:
    return pd.Timestamp(d).strftime("%a %d")


def hours_for_focus(df: pd.DataFrame, col: str = "hour_ts") -> pd.DataFrame:
    f = focus_day()
    if f == "All week":
        return df
    return df[df[col].str.startswith(f)]
