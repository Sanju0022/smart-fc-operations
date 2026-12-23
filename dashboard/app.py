"""
Smart FC Operations Control Tower — Streamlit dashboard (Phase 4).

Run from the project folder:
    streamlit run dashboard/app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

st.set_page_config(page_title="Smart FC Control Tower", page_icon="📦", layout="wide",
                   initial_sidebar_state="auto")

from dashboard import data, nav as navreg, ui  # noqa: E402
from dashboard.views import (academy, backlog, benchmarks, control_room, data_methods, eda, forecast, labour,  # noqa: E402
                             learn_bottleneck, learn_flow, learn_order, mission, ops_checks, optimiser, overview, people, quality,
                             scenarios, service, start, twin_page, whatif)

if "motion" not in st.session_state:
    st.session_state.motion = True
if "focus_day" not in st.session_state:
    st.session_state.focus_day = "All week"

ui.inject_css()

# first load: build all cached KPI tables behind a loading message
if not data.db_matches():
    with st.spinner("First start: preparing the simulated FC database (unpacking, or simulating 3 weeks if needed)…"):
        data.ensure_db()
if "loaded" not in st.session_state:
    with st.spinner("Loading the simulated FC (3 weeks of orders) and running the KPI SQL…"):
        data.kpis()
        data.twin_payload()
        data.scenario_summary()
    st.session_state.loaded = True

P = {
    "start": st.Page(start.render, title="Start here (3 minutes)", icon=":material/flag:", url_path="start", default=True),
    "academy": st.Page(academy.render, title="FC Academy", icon=":material/sports_esports:", url_path="academy"),
    "learn_flow": st.Page(learn_flow.render, title="1 · How an FC works", icon=":material/factory:", url_path="how-it-works"),
    "learn_order": st.Page(learn_order.render, title="2 · Follow one order", icon=":material/package_2:", url_path="follow-an-order"),
    "learn_bottleneck": st.Page(learn_bottleneck.render, title="3 · Find the bottleneck", icon=":material/search:", url_path="find-the-bottleneck"),
    "mission": st.Page(mission.render, title="4 · Mission: fix the FC", icon=":material/target:", url_path="mission"),
    "benchmarks": st.Page(benchmarks.render, title="5 · Beat the benchmark", icon=":material/trophy:", url_path="benchmarks"),
    "overview": st.Page(overview.render, title="Executive command center", icon=":material/space_dashboard:", url_path="overview"),
    "control": st.Page(control_room.render, title="3D Control Room", icon=":material/3d_rotation:", url_path="control-room"),
    "twin": st.Page(twin_page.render, title="Digital twin (3D)", icon=":material/view_in_ar:", url_path="digital-twin"),
    "service": st.Page(service.render, title="Service & dispatch", icon=":material/local_shipping:", url_path="service"),
    "backlog": st.Page(backlog.render, title="Backlog & dispatch risk", icon=":material/hourglass_top:", url_path="backlog"),
    "labour": st.Page(labour.render, title="Labour & bottleneck", icon=":material/groups:", url_path="labour"),
    "quality": st.Page(quality.render, title="Quality & inbound", icon=":material/verified:", url_path="quality"),
    "people": st.Page(people.render, title="Safety, people & equipment", icon=":material/health_and_safety:", url_path="safety-people"),
    "eda": st.Page(eda.render, title="EDA report", icon=":material/query_stats:", url_path="eda"),
    "ops": st.Page(ops_checks.render, title="Ops checks", icon=":material/fact_check:", url_path="ops-checks"),
    "scenarios": st.Page(scenarios.render, title="Scenarios", icon=":material/compare_arrows:", url_path="scenarios"),
    "whatif": st.Page(whatif.render, title="What-if simulator", icon=":material/tune:", url_path="what-if"),
    "optimiser": st.Page(optimiser.render, title="Optimiser", icon=":material/calculate:", url_path="optimiser"),
    "forecast": st.Page(forecast.render, title="Forecast & staffing", icon=":material/insights:", url_path="forecast"),
    "methods": st.Page(data_methods.render, title="Data & methods", icon=":material/menu_book:", url_path="methods"),
}
navreg.PAGES.update(P)
pages = {
    "Overview": [P["start"]],
    "Learn (game mode)": [P[k] for k in ("academy", "learn_flow", "learn_order", "learn_bottleneck", "mission", "benchmarks")],
    "Monitor": [P[k] for k in ("overview", "control", "twin", "service", "backlog", "labour", "quality", "people")],
    "Analyse & decide": [P[k] for k in ("eda", "ops", "scenarios", "whatif", "optimiser", "forecast")],
    "Reference": [P["methods"]],
}
nav = st.navigation(pages, position="sidebar", expanded=True)

with st.sidebar:
    st.markdown("### 📦 Smart FC Control Tower")
    ui.progress_widget()
    ui.glossary_popover()
    st.caption("Simulated fulfillment center · 19 Oct – 8 Nov 2026 (3 weeks)")
    days = data.kpis()["daily_service"].order_date.tolist()
    st.selectbox("Focus day", ["All week"] + days, key="focus_day",
                 format_func=lambda d: "All days" if d == "All week" else data.day_label(d),
                 help="Filters the hourly charts and sets the start time of the digital twin. "
                      "You can also click a day on the daily service chart.")
    st.toggle("Animations", key="motion", help="Count-up numbers, card motion and 3D movement. "
              "Also switched off automatically if your device asks for reduced motion.")
    al = data.alerts()
    with st.expander(f"🔔 Alerts ({len(al)})", expanded=False):
        t = ui.tok()
        for a in al:
            col = ui.STATUS.get(a["level"], t["muted"])
            st.html(f'<div class="fc-alert"><span class="i" style="color:{col}">{ui.STATUS_ICON.get(a["level"], "•")}</span>'
                    f'<div><div>{a["title"]}</div><div class="d">{a["detail"]} · see {a["page"]}</div></div></div>')
    st.caption("Theme: follows your system. Switch light/dark in ⋮ → Settings.")

nav.run()
