"""EDA report: interactive version of reports/EDA_REPORT.md (same functions: fc_sim/eda.py)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui
from fc_sim import eda as E


@st.cache_resource(show_spinner=False)
def _e():
    return E.load(data.DB)


@st.cache_data(show_spinner=False)
def _cached(name: str):
    e = _e()
    return {"stats": E.stage_stats, "hm": E.hourly_heatmap, "dd": E.daily_demand, "db": E.daily_backlog, "hb": E.backlog_by_hour_of_day,
            "wu": E.worker_utilisation, "shp": E.shift_performance, "wave": E.wave_performance, "qs": E.quality_by_size, "corr": E.daily_correlation,
            "prof": E.data_profile, "size": E.size_summary, "find": E.findings, "smp": E.sample_tasks, "pbu": E.pick_time_by_units}[name](e)


def render():
    t = ui.tok()
    sz = _cached("size")
    ui.hero("Exploratory data analysis (EDA)", f"{sz['orders']:,} orders, {sz['tasks']:,} worker tasks and {sz['worker_shifts']:,} worker-shifts "
            f"from {sz['from']} to {sz['to']} — what the data shows, before any modelling decisions.",
            [("Simulated data", "sim"), ("Same code as reports/EDA_REPORT.md", "calc")])
    ui.plain("EDA means <b>looking at the data from every angle</b> before drawing conclusions: when orders arrive, how long each step takes, "
             "where work waits, how busy people are. Each finding at the bottom says what the data shows, what it means, and what to check next. "
             "Patterns that only go together (correlation) are never treated as proof of cause.")
    tabs = st.tabs(["Findings", "Data quality", "Demand", "Stations", "Queues & backlog", "Labour", "Quality & cycle time", "Correlation"])

    with tabs[0]:
        for f in _cached("find"):
            with st.expander(f"**{f['id']} · {f['title']}**", expanded=f["id"] in ("F2", "F3")):
                st.markdown(f"- **What the data shows:** {f['data']}\n- **Operational issue:** {f['issue']}\n- **Process affected:** {f['process']}\n"
                            f"- **Possible contributing factors:** {f['factors']}\n- **What to investigate:** {f['action']}")
        st.download_button("Download the full EDA report (Markdown)", (data.ROOT / "reports" / "EDA_REPORT.md").read_bytes(), "EDA_REPORT.md",
                           mime="text/markdown")

    with tabs[1]:
        c = st.columns(5)
        for col, (lab, v) in zip(c, [("Orders", sz["orders"]), ("Order lines", sz["order_lines"]), ("Units", sz["units"]), ("Tasks", sz["tasks"]),
                                     ("Cartons in", sz["cartons"])]):
            col.metric(lab, f"{v:,}")
        prof = _cached("prof")
        st.markdown("**Missing values in the measured window** (everything not listed is 100% complete)")
        if prof.empty:
            st.success("No missing values.")
        else:
            st.dataframe(prof.assign(reason=prof.column.map(lambda c: E.MISSING_REASON.get(c, "see data dictionary"))), hide_index=True, width="stretch",
                         column_config={"missing_pct": st.column_config.NumberColumn("Missing %", format="percent")})
        st.caption("Keys, foreign keys, CHECK constraints and timestamp order are enforced by database/schema.sql and tested in tests/ (pytest).")

    with tabs[2]:
        hm = _cached("hm")
        seq = [[i / (len(t["seq"]) - 1), c] for i, c in enumerate(t["seq"] if ui.mode() == "light" else t["seq"][::-1])]
        fig = go.Figure(go.Heatmap(z=hm.T.values, x=[f"{h:02d}:00" for h in hm.index], y=hm.columns, colorscale=seq,
                                   hovertemplate="%{y} %{x}: %{z:.0f} orders/h<extra></extra>", colorbar=dict(title="orders/h")))
        fig.add_vrect(x0=-0.5, x1=5.5, line_dash="dot", line_color=t["ink2"], annotation_text="no shift", annotation_font_color=t["ink2"])
        fig.update_layout(title="Average orders per hour, by weekday")
        ui.show(ui.plot_layout(fig, height=330, legend=False), key="eda_hm")
        dd = _cached("dd")
        fig = go.Figure(go.Bar(x=[f"{w} {d[5:]}" for w, d in zip(dd.weekday, dd.date)], y=dd.orders, marker_color=t["series"][0], marker_cornerradius=4,
                               hovertemplate="%{x}: %{y:,} orders<extra></extra>"))
        fig.update_layout(title="Orders per day")
        ui.show(ui.plot_layout(fig, height=280, legend=False), key="eda_dd")
        o = _e().orders
        c1, c2 = st.columns(2)
        with c1:
            u = o.units.value_counts().sort_index()
            fig = go.Figure(go.Bar(x=u.index, y=u.values, marker_color=t["series"][0], marker_cornerradius=3)); fig.update_layout(title="Units per order")
            ui.show(ui.plot_layout(fig, height=260, legend=False), key="eda_units")
        with c2:
            fig = go.Figure(go.Histogram(x=o.total_weight_kg, nbinsx=60, marker_color=t["series"][0])); fig.update_xaxes(type="log", title="kg (log)")
            fig.update_layout(title="Order weight")
            ui.show(ui.plot_layout(fig, height=260, legend=False), key="eda_w")

    with tabs[3]:
        stt = _cached("stats")
        st.dataframe(stt.assign(stage=stt.stage.map(E.STAGE_LABEL)), hide_index=True, width="stretch", column_config={
            "stage": "Station", "tasks": st.column_config.NumberColumn("Tasks", format="%,d"),
            **{c: st.column_config.NumberColumn(c.replace("_", " "), format="%.2f") for c in stt.columns if c.startswith(("touch", "wait"))},
            "wait_share": st.column_config.ProgressColumn("Share of time waiting", format="percent", min_value=0, max_value=1)})
        smp = _cached("smp")
        c1, c2 = st.columns(2)
        for col, (val, ttl, log) in zip((c1, c2), [("duration_min", "Processing (touch) time per task, min", False), ("wait_min", "Waiting time before the task, min (log)", True)]):
            with col:
                fig = go.Figure()
                for i, s_ in enumerate([s for s in E.STAGES if s in set(smp.stage)]):
                    v = smp[smp.stage == s_][val] + (0.01 if log else 0)
                    fig.add_box(y=v, name=E.STAGE_LABEL[s_], marker_color=t["series"][0], boxpoints=False, line_width=1.5)
                if log:
                    fig.update_yaxes(type="log")
                fig.update_layout(title=ttl)
                ui.show(ui.plot_layout(fig, height=320, legend=False), key=f"eda_box_{val}")
        pbu = _cached("pbu")
        fig = go.Figure(go.Scatter(x=pbu.units, y=pbu["mean"], mode="lines+markers", line=dict(color=t["series"][0], width=2), marker=dict(size=8),
                                   hovertemplate="%{x} units: %{y:.2f} min<extra></extra>"))
        fig.update_layout(title="Pick time grows with the number of units"); fig.update_xaxes(title="units in the order"); fig.update_yaxes(title="avg pick minutes")
        ui.show(ui.plot_layout(fig, height=260, legend=False), key="eda_pbu")

    with tabs[4]:
        hb = _cached("hb")
        fig = go.Figure()
        for i, (c, nm) in enumerate([("pick_queue", "Waiting to pick"), ("staged_orders", "In truck lanes"), ("pack_queue", "Waiting to pack"),
                                     ("stage_queue", "Waiting to stage")]):
            fig.add_scatter(x=hb.hour, y=hb[c], name=nm, mode="lines", line=dict(width=2, color=t["series"][i]))
        fig.update_layout(title="Average queue by hour of day", hovermode="x unified"); fig.update_xaxes(title="hour", dtick=2)
        ui.show(ui.plot_layout(fig, height=320), key="eda_q")
        db = _cached("db")
        fig = go.Figure(go.Scatter(x=db.open_at_0600, y=db.on_time_rate * 100, mode="markers", text=[pd.Timestamp(d).strftime("%a %d %b") for d in db.date],
                                   marker=dict(size=12, color=[ui.STATUS["good"] if v >= .98 else ui.STATUS["critical"] for v in db.on_time_rate],
                                               line=dict(width=2, color=t["surface"])),
                                   hovertemplate="%{text}<br>backlog at 06:00: %{x:,}<br>on-time %{y:.1f}%<extra></extra>"))
        fig.add_hline(y=98, line_dash="dot", line_color=t["ink2"])
        fig.update_layout(title="Morning backlog vs that day's on-time rate"); fig.update_xaxes(title="open orders at 06:00"); fig.update_yaxes(title="on-time %")
        ui.show(ui.plot_layout(fig, height=330, legend=False), key="eda_sc")

    with tabs[5]:
        wu = _cached("wu")
        fig = go.Figure()
        for r in [x for x in E.STAGES if x in set(wu.role)]:
            fig.add_box(y=wu[wu.role == r].utilization * 100, name=E.STAGE_LABEL[r], marker_color=t["series"][0], boxpoints="outliers")
        fig.add_hrect(y0=75, y1=90, fillcolor=ui.STATUS["good"], opacity=0.08, line_width=0, annotation_text="healthy 75–90%",
                      annotation_font_color=t["ink2"])
        fig.update_layout(title="Utilisation of every worker-shift, by station"); fig.update_yaxes(title="busy %")
        ui.show(ui.plot_layout(fig, height=330, legend=False), key="eda_wu")
        shp = _cached("shp")
        st.dataframe(shp, hide_index=True, width="stretch", column_config={
            "arrival_shift": "Shift on the floor when the order arrived (OFF = nobody)", "on_time_rate": st.column_config.NumberColumn("On-time", format="percent"),
            "avg_click_to_ship_h": st.column_config.NumberColumn("Avg click-to-ship h", format="%.2f"), "share": st.column_config.NumberColumn("Share", format="percent")})

    with tabs[6]:
        qs = _cached("qs")
        fig = go.Figure()
        fig.add_bar(x=qs["size"], y=qs.pick_error_rate * 100, name="Pick error", marker_color=t["series"][0], marker_cornerradius=3)
        fig.add_bar(x=qs["size"], y=qs.pack_defect_rate * 100, name="Pack defect", marker_color=t["series"][1], marker_cornerradius=3)
        fig.update_layout(title="Error rate by order size (%)", barmode="group"); fig.update_xaxes(title="units in the order")
        ui.show(ui.plot_layout(fig, height=280), key="eda_qs")
        o = _e().orders
        c = o.click_to_ship_h.dropna()
        fig = go.Figure(go.Histogram(x=c, nbinsx=70, marker_color=t["series"][0]))
        for q, lab in [(np.quantile(c, .5), "P50"), (np.quantile(c, .9), "P90")]:
            fig.add_vline(x=q, line_dash="dot", line_color=t["ink2"], annotation_text=f"{lab} {q:.1f} h", annotation_font_color=t["ink2"])
        fig.update_layout(title="Click-to-ship time (hours)")
        ui.show(ui.plot_layout(fig, height=280, legend=False), key="eda_ct")
        wv = _cached("wave")
        st.dataframe(wv, hide_index=True, width="stretch", column_config={"wave": "Promised truck", "on_time_rate": st.column_config.NumberColumn("On-time", format="percent"),
                                                                          "avg_slack_h": st.column_config.NumberColumn("Avg slack (h before truck)", format="%.2f")})

    with tabs[7]:
        corr = _cached("corr")
        div = [[0, t["series"][0]], [0.5, t["surface"]], [1, t["series"][1]]]
        fig = go.Figure(go.Heatmap(z=corr.values, x=corr.columns, y=corr.index, zmin=-1, zmax=1, colorscale=div, text=np.round(corr.values, 2),
                                   texttemplate="%{text:+.2f}", hovertemplate="%{y} vs %{x}: %{z:+.2f}<extra></extra>"))
        fig.update_layout(title="Daily correlations (Spearman rank, 21 days)")
        ui.show(ui.plot_layout(fig, height=420, legend=False), key="eda_corr")
        ui.note("Strong links: the 06:00 backlog with late orders, and the previous day's orders with the 06:00 backlog. "
                "With only 21 days these are descriptive; the simulation (not the correlation) shows the mechanism.", title="Read with care")
