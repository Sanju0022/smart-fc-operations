"""Data & methods: assumptions, KPI definitions, data dictionary, raw data explorer, exports."""
from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui

DOCS = data.ROOT / "docs"


def render():
    ui.hero("Data & methods", "How the numbers were made, and where to check them.",
            [("Simulated data", "sim"), ("Reproducible: seed 42", "")])
    m = data.run_meta()
    st.markdown(
        f"**Run:** seed {m['seed']} · start {m['start_date']} · measured window {m['measured_from']} → {m['measured_to']} "
        f"(1 warm-up day and 2 drain days excluded).\n\n"
        "**Pipeline:** SimPy discrete-event simulation → SQLite (`data/fc_baseline.db`) → KPI SQL (`sql/*.sql`) → this dashboard. "
        "The dashboard does not recalculate KPIs in its own way: it runs the same SQL files as the reports.")
    st.markdown("**Labels used on every page**")
    st.markdown("- **Simulated** — produced by the simulation model (not real company data).\n"
                "- **Calculated** — a KPI computed from the simulated records by the SQL files.\n"
                "- **Targets** are illustrative (on-time ≥ 98%, pick accuracy ≥ 99.5%, damage ≤ 1%, utilisation 75–90%).")

    _demand_shape()
    tabs = st.tabs(["Assumptions", "KPI definitions", "Data dictionary", "Benchmarks", "Requirements", "Architecture", "Explore data", "Export"])
    with tabs[3]:
        st.markdown(_doc("BENCHMARKS.md"))
    with tabs[4]:
        st.markdown(_doc("REQUIREMENTS.md"))
    with tabs[5]:
        st.markdown(_doc("ARCHITECTURE.md"))
    with tabs[0]:
        st.markdown(_doc("ASSUMPTIONS.md"))
    with tabs[1]:
        st.markdown(_doc("KPI_DEFINITIONS.md"))
    with tabs[2]:
        st.markdown(_doc("DATA_DICTIONARY.md"))
    with tabs[6]:
        name = st.selectbox("Table or view", data.EXPLORE_TABLES,
                            help="Base tables and the per-operation views defined in database/schema.sql.")
        df = data.table(name, measured_only=name not in ("tasks", "outbound_trucks"))
        st.caption(f"{len(df):,} rows" + (" (measured weeks only)" if "is_measured" in df.columns else ""))
        st.dataframe(df.head(5000), hide_index=True, width="stretch", height=380)
        if len(df) > 5000:
            st.caption("Showing the first 5,000 rows. Download for the full table.")
        st.download_button(f"Download {name}.csv", df.to_csv(index=False), f"{name}.csv", "text/csv")
    with tabs[7]:
        k = data.kpis()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, d in k.items():
                z.writestr(f"kpi_{n}.csv", d.to_csv(index=False))
            z.writestr("scenario_summary.csv", data.scenario_summary().to_csv(index=False))
        st.download_button("Download all KPI tables + scenario summary (ZIP)", buf.getvalue(), "smart_fc_kpis.zip",
                           "application/zip", type="primary")
        st.dataframe(pd.DataFrame({"KPI table": list(k), "rows": [len(v) for v in k.values()]}), hide_index=True)
    st.subheader("How the numbers are checked")
    st.markdown("Run everything with **`pytest`** (quick set: `pytest -m \"not slow\"`). Results: `reports/TESTING_REPORT.md`.\n"
                "- `tests/test_data.py` — keys, constraints, flow rules, staging station, dataset size (wraps `check_phase1.py`).\n"
                "- `tests/test_kpis.py` — every SQL KPI recomputed independently in pandas, benchmark rules, EDA consistency.\n"
                "- `tests/test_simulation.py` — scenarios, browser engine vs Python, conservation, reproducibility, dispatch-risk accuracy.\n"
                "- `tests/test_optimization.py` — every MILP deadline and staffing limit re-checked, sensitivity monotonicity.\n"
                "- `tests/test_integration.py` — dashboard numbers vs reports, 3D file vs database, every page renders.")


def _demand_shape():
    """Where the order-arrival pattern comes from: the public Olist orders file (shape only; volumes are synthetic)."""
    p = data.ROOT / "data" / "reference" / "olist_demand_profile.json"
    if not p.exists():
        return
    o = json.loads(p.read_text(encoding="utf-8"))
    st.subheader("Where the demand pattern comes from (real public data)")
    t = ui.tok()
    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        fig = go.Figure()
        fig.add_bar(x=[f"{h:02d}:00" for h in range(24)], y=[v * 100 for v in o["hourly_share"]], marker_color=t["series"][0], marker_cornerradius=3,
                    hovertemplate="%{x}: %{y:.1f}% of the day's orders<extra></extra>")
        fig.update_yaxes(title="% of a day's orders")
        ui.show(ui.plot_layout(fig, height=280, title="Orders by hour of day"), key="dm_hour")
    with c2:
        wd = o["weekday_multiplier"]
        fig = go.Figure()
        fig.add_bar(x=[n[:3] for n in o["weekday_names"]], y=[wd[str(i)] for i in range(7)], marker_color=t["series"][1], marker_cornerradius=3,
                    hovertemplate="%{x}: ×%{y:.2f} of an average day<extra></extra>")
        fig.add_hline(y=1, line_dash="dot", line_color=t["ink2"])
        fig.update_yaxes(title="× average day")
        ui.show(ui.plot_layout(fig, height=280, title="Orders by day of week"), key="dm_wd")
    st.caption(f"Source: {o['source']} ({o['source_url']}; licence: {o['source_licence']}). {o['rows_used']:,} purchase timestamps from "
               f"{o['window'][0]} to {o['window'][1]} (Black Friday {o['excluded_promotion_days'][0][:4]} excluded). Only these 31 numbers are used: "
               "the simulation's daily volume is synthetic, and Brazilian shopping hours stand in for a UAE fulfilment centre's — an assumption. "
               "Rebuild with `python -I tools/olist_demand_profile.py <olist_orders_dataset.csv>`.")


def _doc(name: str) -> str:
    p = DOCS / name
    return p.read_text(encoding="utf-8") if p.exists() else f"_{name} not found._"
