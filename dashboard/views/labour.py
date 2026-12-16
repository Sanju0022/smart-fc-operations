"""Labour & bottleneck: utilisation by role and shift, waits, productivity, overtime."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui


def render():
    k = data.kpis()
    T = data.TARGETS
    t = ui.tok()
    ui.hero("Labour & bottleneck", "Who is overloaded, who has spare time, and what it costs.",
            [("Simulated data", "sim"), ("sql/05, 07, 11", "calc")])
    lab = k["labor_utilization"]
    allr = lab[lab["shift"] == "ALL"].set_index("role")
    bn = k["bottleneck"]
    s = k["kpi_summary"].iloc[0]
    ui.kpi_cards([
        {"label": "Bottleneck", "value": bn.utilization.iloc[0], "fmt": "pct1",
         "sub": f"{data.ROLE_LABEL[bn.stage.iloc[0]]} utilisation", "status": "critical" if bn.utilization.iloc[0] > 0.97 else "warning"},
        {"label": "Workers on the roster", "value": int(allr.headcount.sum()), "fmt": "int", "sub": "two 8-hour shifts, 7 days a week"},
        {"label": "Paid hours", "value": s.paid_labor_hours, "fmt": "int", "sub": "scheduled + overtime"},
        {"label": "Overtime", "value": float(allr.overtime_hours.sum()), "fmt": "dec1", "sub": "hours finishing last task"},
        {"label": "Labour cost", "value": s.labor_cost_aed, "fmt": "aed", "sub": "at AED 30/h (illustrative)"},
    ], key="lb")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Utilisation by role and shift")
        sh = lab[lab["shift"] != "ALL"]
        fig = go.Figure()
        for i, shift in enumerate(sorted(sh["shift"].unique())):
            g = sh[sh["shift"] == shift].set_index("role").reindex(data.ROLE_ORDER)
            name = {"A": "Shift A 06–14", "B": "Shift B 14–22"}.get(shift, shift)
            fig.add_bar(x=[data.ROLE_LABEL[r] for r in g.index], y=g.utilization * 100, name=name,
                        marker_color=t["series"][i], marker_cornerradius=4,
                        customdata=g[["headcount", "busy_hours", "overtime_hours"]].values,
                        hovertemplate="%{x} · " + name + "<br>%{y:.1f}% busy<br>%{customdata[0]} workers, "
                                      "%{customdata[1]:.0f} busy h, %{customdata[2]:.1f} h overtime<extra></extra>")
        fig.add_hrect(y0=T["util_low"] * 100, y1=T["util_high"] * 100, fillcolor=ui.STATUS["good"], opacity=0.08, line_width=0)
        fig.update_layout(barmode="group", bargroupgap=0.08)
        fig.update_yaxes(range=[0, 105], title="Utilisation %")
        ui.show(ui.plot_layout(fig, height=340), key="lb_util")
        spare = allr[allr.utilization < T["util_low"]].index.tolist()
        top = allr.utilization.idxmax()
        ui.note(f"<b>{data.ROLE_LABEL[top]}</b> is the busiest role ({allr.loc[top, 'utilization']:.1%}). "
                + (f"{' and '.join(data.ROLE_LABEL[r] for r in spare)} sit below the healthy 75–90% band (shaded), "
                   "so cross-training one of them is the cheapest way to add capacity where it is needed (see Scenarios)." if spare else ""))
    with c2:
        st.subheader("Waiting time before each station")
        stt = k["stage_times"].set_index("stage").reindex(data.ROLE_ORDER)
        fig = go.Figure()
        fig.add_bar(x=[data.ROLE_LABEL[r] for r in stt.index], y=stt.avg_wait_min, name="Average", marker_color=t["series"][0],
                    marker_cornerradius=4, hovertemplate="%{x}: avg %{y:.1f} min<extra></extra>")
        fig.add_bar(x=[data.ROLE_LABEL[r] for r in stt.index], y=stt.p90_wait_min, name="P90 (9 in 10 wait less)",
                    marker_color=t["series"][1], marker_cornerradius=4, hovertemplate="%{x}: P90 %{y:.1f} min<extra></extra>")
        fig.update_layout(barmode="group", bargroupgap=0.08)
        fig.update_yaxes(title="Minutes in queue", rangemode="tozero")
        ui.show(ui.plot_layout(fig, height=340), key="lb_wait")
        pk = stt.loc["pick"]
        ui.note(f"An order waits <b>{pk.avg_wait_min:.0f} min on average</b> before picking (P90 {pk.p90_wait_min:.0f} min) "
                f"but only {stt.loc['pack', 'avg_wait_min']:.1f} min before packing. Hands-on pick time is just "
                f"{pk.avg_touch_min:.1f} min — the delay is queueing, not slow work.")

    st.subheader("Bottleneck ranking")
    tbl = bn.assign(stage=bn.stage.map(data.ROLE_LABEL))
    st.dataframe(tbl, hide_index=True, width="stretch", column_config={
        "stage": "Station",
        "utilization": st.column_config.ProgressColumn("Utilisation", format="percent", min_value=0, max_value=1),
        "avg_wait_min": st.column_config.NumberColumn("Avg wait (min)", format="%.1f"),
        "avg_hourly_queue": st.column_config.NumberColumn("Avg queue (hourly)", format="%.1f"),
        "peak_hourly_queue": st.column_config.NumberColumn("Peak queue", format="%d"),
        "utilization_rank": st.column_config.NumberColumn("Rank", format="%d")})
    st.subheader("Productivity and overtime by role and shift")
    st.dataframe(lab.assign(role=lab.role.map(data.ROLE_LABEL)), hide_index=True, width="stretch", column_config={
        "role": "Role", "shift": "Shift", "headcount": "Workers",
        "scheduled_hours": st.column_config.NumberColumn("Scheduled h", format="%.0f"),
        "overtime_hours": st.column_config.NumberColumn("Overtime h", format="%.2f"),
        "busy_hours": st.column_config.NumberColumn("Busy h", format="%.1f"),
        "utilization": st.column_config.ProgressColumn("Utilisation", format="percent", min_value=0, max_value=1),
        "tasks": st.column_config.NumberColumn("Tasks", format="%d"),
        "items": st.column_config.NumberColumn("Items", format="%d"),
        "item_type": "Unit",
        "items_per_paid_hour": st.column_config.NumberColumn("Items / paid h", format="%.1f")})
    ui.note("Utilisation = time on tasks inside the shift ÷ scheduled shift time. Items per paid hour counts units (outbound) "
            "or cartons (inbound), including rework, divided by scheduled + overtime hours.", title="How it is calculated")
