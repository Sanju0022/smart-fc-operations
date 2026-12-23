"""Start here: the project in three minutes - problem, cause, decision, limits."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, nav, ui
from dashboard.views.common import day_short
from fc_sim.memo import facts

REAL_DATA = [
    ("Scan timestamps per step", "Real waiting and task times, instead of assumed ones"),
    ("Rates by person-hour and experience", "How fast new starters really speed up"),
    ("Planned vs actual attendance", "Real no-show patterns by day and shift"),
    ("Truck departures: planned vs actual", "Whether trucks wait, and how late orders are handled"),
]


def render():
    f = facts()
    k = data.kpis()
    T = data.TARGETS
    t = ui.tok()
    ui.hero("Start here: the project in 3 minutes",
            "A fulfillment center is missing its trucks. What is the cause, and what is the cheapest fix?",
            [("Simulated data, not a real company", "sim"), ("By Sanjay Seemakurti", "")])

    ui.kpi_cards([
        {"label": "Today, on time", "value": f["base"], "fmt": "pct1", "sub": f"target {T['on_time_rate']:.0%} · average of 30 weeks",
         "status": "critical", "kind": "Simulated"},
        {"label": "With 1 more picker", "value": f["one"], "fmt": "pct1", "sub": f"{f['one_weeks']} of 30 weeks on target (today {f['base_weeks']})",
         "status": "good", "kind": "Simulated"},
        {"label": "Extra cost", "value": f["one_cost"], "fmt": "aed", "sub": f"a week, +{f['one_cost_pct']:.1%} labour", "kind": "Simulated"},
        {"label": "Fewer late orders", "value": f["one_late_avoided"], "fmt": "int", "sub": f"a week, about AED {f['cost_per_late']:.2f} each",
         "kind": "Simulated"},
    ], key="start")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("1 · The problem: late orders come in bursts")
        d = k["daily_service"]
        fig = go.Figure(go.Bar(x=[day_short(x) for x in d.order_date], y=d.on_time_rate * 100, marker_cornerradius=4,
                               marker_color=[ui.STATUS["good"] if v >= T["on_time_rate"] else ui.STATUS["critical"] for v in d.on_time_rate],
                               customdata=d[["late_orders", "orders"]].values,
                               hovertemplate="%{x}<br>%{y:.1f}% on time<br>%{customdata[0]:,} late of %{customdata[1]:,}<extra></extra>"))
        fig.add_hline(y=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"], annotation_text="target 98%",
                      annotation_font_color=t["ink2"], annotation_position="top left")
        fig.update_yaxes(title="On-time %", range=[0, 112], tickvals=[0, 25, 50, 75, 100])
        ui.show(ui.plot_layout(fig, height=300, legend=False), key="start_days")
        ui.note(f"In the 3 recorded weeks {f['rec_late']:,} of {f['rec_orders']:,} orders missed their truck. "
                f"<b>{f['trucks80']} of {f['trucks']} trucks</b> carry {f['trucks80_share']:.0%} of them, mostly Wednesday to Friday, once a backlog has built up.")
    with c2:
        st.subheader("2 · The cause: one slow step")
        s = k["stage_times"].set_index("stage").reindex(["pick", "pack", "sort", "stage"])
        fig = go.Figure(go.Bar(y=[data.ROLE_LABEL[r] for r in s.index], x=s.avg_wait_min, orientation="h", marker_cornerradius=4,
                               marker_color=[ui.STATUS["critical"]] + [t["muted"]] * 3, text=[f"{v:.0f} min" for v in s.avg_wait_min],
                               textposition="outside", textfont=dict(color=t["ink"]), hovertemplate="%{y}: %{x:.1f} min wait<extra></extra>"))
        fig.update_yaxes(autorange="reversed")
        fig.update_xaxes(title="Average wait before each step (min)", range=[0, s.avg_wait_min.max() * 1.2])
        ui.show(ui.plot_layout(fig, height=300, legend=False), key="start_wait")
        ui.note(f"Pickers are busy <b>{f['pick_util']:.0%}</b> of their available time, so orders queue in front of them. "
                "Picking itself takes under 3 minutes. The order is waiting, not being worked on.")

    st.subheader("3 · The decision: add one picker to the evening shift")
    o = f["options"]
    fig = go.Figure(go.Scatter(y=o.label, x=o.on_time * 100, mode="markers+text", text=[f"{v:.1%}" for v in o.on_time], textposition="top center",
                               textfont=dict(color=t["ink"]),
                               marker=dict(size=13, color=[t["series"][0] if x == "S01" else t["muted"] for x in o.scenario],
                                           line=dict(width=2, color=t["surface"])),
                               error_x=dict(type="data", array=o.ci95 * 100, color=t["ink2"], thickness=1.5, width=4),
                               customdata=o[["cost", "weeks", "dock"]].values,
                               hovertemplate="%{y}<br>%{x:.1f}% on time<br>%{customdata[0]:+,.0f} AED/week<br>%{customdata[1]} of 30 weeks on target"
                                             "<br>Dock-to-stock %{customdata[2]:.1f} h<extra></extra>"))
    fig.add_vline(x=98, line_dash="dot", line_color=t["ink2"], annotation_text="target 98%", annotation_font_color=t["ink2"],
                  annotation_position="top")
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title="On-time dispatch %", range=[86, 101])
    ui.show(ui.plot_layout(fig, height=380, legend=False), key="start_opts")
    st.caption("Dot = average of 30 simulated weeks. Line = 95% confidence interval.")
    ui.note(f"<b>Recommended: one extra picker, 14:00–22:00.</b> It is the cheapest hire that reaches the target on average. "
            f"The honest catch: {30 - f['one_weeks']} of 30 weeks still miss it. A second picker brings that down to {30 - f['two_weeks']} weeks "
            f"for AED {f['two_cost']:,.0f} a week in total. Moving a receiver costs nothing, but goods then wait longer at the inbound dock.")

    c1, c2 = st.columns([1.2, 1], gap="large")
    with c1:
        st.subheader("4 · What I would check with real data")
        for a, b in REAL_DATA:
            st.markdown(f"- **{a}:** {b}")
        st.caption("Order volumes, task times and wages here are assumptions. Only the hourly and weekly order pattern, the no-show rate and the "
                   "benchmarks come from public sources.")
    with c2:
        st.subheader("Where next?")
        nav.link("control", "See it in 3D", icon=":material/3d_rotation:")
        nav.link("whatif", "Test your own fix", icon=":material/tune:")
        nav.link("ops", "Check the reasoning (Little's Law, Pareto, constraints)", icon=":material/fact_check:")
        nav.link("academy", "New to warehouses? Learn it as a game", icon=":material/sports_esports:")
