"""Scenarios: Phase 3 results — every scenario × 10 runs of 3 weeks, paired against the baseline."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui

GROUPS = {"-": "Baseline", "Q1": "Extra day pickers", "Q2": "Early / night shift", "Q3": "Reallocate staff (zero cost)",
          "Q4": "Quality", "Process": "Process rule", "Q5": "Demand +15%", "Q6": "Demand +10 / 20 / 30%",
          "Q7": "Capacity at other stations (sort, stage)", "Q8": "Faster processing",
          "Q9": "Safety & people (breaks, absence, new hires)", "Q10": "Equipment (sorter jams)"}
DEMAND_Q = ("Q5", "Q6")


def render():
    sc = data.scenario_summary()
    runs = data.scenario_runs()
    T = data.TARGETS
    t = ui.tok()
    b = sc.set_index("scenario").loc["S00"]
    ui.hero("Scenarios", "Each change was simulated with the same 10 runs (3 weeks each, 30 weeks) as the baseline, so differences come only from the change.",
            [("Simulated · 10 runs × 3 weeks per scenario", "sim"), ("KPIs via the same SQL", "calc"), ("± = 95% confidence interval", "")])

    ui.kpi_cards([
        {"label": "Baseline on-time (30 wks)", "value": b.on_time_rate, "fmt": "pct", "sub": f"± {b.on_time_ci95 * 100:.2f} pts",
         "status": ui.status_of(b.on_time_rate, T["on_time_rate"]), "kind": "Simulated"},
        {"label": "Weeks meeting 98%", "value": b.share_weeks_meeting_target * 30, "fmt": "int", "sub": "of 30 baseline weeks",
         "status": "critical" if b.share_weeks_meeting_target < 0.8 else "warning", "kind": "Simulated"},
        {"label": "Worst baseline week", "value": b.worst_week_on_time, "fmt": "pct", "sub": "lowest of 30 weeks", "kind": "Simulated"},
        {"label": "Express on time", "value": b.on_time_express, "fmt": "pct", "sub": f"standard {b.on_time_standard:.2%}", "kind": "Simulated"},
        {"label": "Scenarios tested", "value": len(sc), "fmt": "int", "sub": f"{int(runs.weeks.sum()):,} simulated weeks", "kind": "Simulated"},
    ], key="scn")

    ui.plain("A <b>scenario</b> is one change (e.g. +1 picker) tested in the simulation. Each one is run 10 times with the same random "
             "orders as the baseline, so the difference you see is caused by the change, not by luck. The bar around each dot is the 95% "
             "confidence interval: if two bars don't overlap, the difference is clear.")
    normal = sc[~sc.question.isin(DEMAND_Q)]
    groups = st.multiselect("Show scenario groups", [g for g in GROUPS if g not in DEMAND_Q], default=[g for g in GROUPS if g not in DEMAND_Q],
                            format_func=GROUPS.get)
    view = normal[normal.question.isin(groups)].sort_values("on_time_rate")

    c1, c2 = st.columns([1.1, 1], gap="large")
    with c1:
        st.subheader("On-time dispatch by scenario (normal demand)")
        cols = [ui.STATUS["good"] if v >= T["on_time_rate"] else ui.STATUS["critical"] for v in view.on_time_rate]
        fig = go.Figure(go.Scatter(
            x=view.on_time_rate * 100, y=view.name, mode="markers",
            marker=dict(size=11, color=cols, line=dict(width=2, color=t["surface"])),
            error_x=dict(type="data", array=view.on_time_ci95 * 100, color=t["ink2"], thickness=1.5, width=4),
            customdata=view[["scenario", "share_weeks_meeting_target", "late_orders", "delta_cost_aed"]].values,
            hovertemplate="%{y} (%{customdata[0]})<br>On-time %{x:.2f}% ± CI<br>Weeks ≥ 98%: %{customdata[1]:.0%}"
                          "<br>Late orders/week %{customdata[2]:,.0f}<br>Extra cost AED %{customdata[3]:,.0f}<extra></extra>"))
        fig.add_vline(x=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"],
                      annotation_text="target 98%", annotation_font_color=t["ink2"], annotation_position="bottom right")
        lo = float(((view.on_time_rate - view.on_time_ci95.fillna(0)) * 100).min()) if len(view) else 95
        fig.update_xaxes(title="On-time % (mean of 10 runs, bar = 95% CI)", range=[min(97, lo - 0.5), 100.4])
        ui.show(ui.plot_layout(fig, height=max(300, 34 * len(view) + 80), legend=False), key="sc_dots")
        miss = normal[normal.on_time_rate < T["on_time_rate"]].name.tolist()
        si = sc.set_index("scenario")
        pk1 = [x for x in ["S01", "S02", "S07"] if x in si.index]
        extra = (f"<b>One extra picker</b> (any shift) gives {si.loc[pk1, 'on_time_rate'].min():.2%}–{si.loc[pk1, 'on_time_rate'].max():.2%}. " if pk1 else "")
        oth = [x for x in ["S19", "S20"] if x in si.index]
        oth_txt = ", ".join(f"{si.loc[x, 'delta_on_time_pts']:+.2f}" for x in oth)
        extra += (f"Extra sorters / stagers change on-time by only {oth_txt} pts — they are not the bottleneck." if oth else "")
        ui.note(f"Below the target on average: <b>{', '.join(miss) or 'none'}</b>. " + extra)
    with c2:
        st.subheader("Cost vs late orders")
        v2 = view[view.scenario != "S00"]
        fig = go.Figure(go.Scatter(
            x=v2.delta_cost_aed, y=v2.late_orders, mode="markers+text", text=v2.scenario, textposition="top center",
            textfont=dict(color=t["ink2"], size=11), marker=dict(size=10, color=t["series"][0], line=dict(width=2, color=t["surface"])),
            customdata=v2[["name"]].values,
            hovertemplate="%{customdata[0]}<br>+AED %{x:,.0f}/week<br>%{y:,.0f} late orders/week<extra></extra>"))
        fig.add_scatter(x=[0], y=[b.late_orders], mode="markers+text", text=["Baseline"], textposition="top center",
                        marker=dict(size=10, color=ui.STATUS["critical"], symbol="x"), textfont=dict(color=t["ink2"]),
                        hovertemplate=f"Baseline: {b.late_orders:,.0f} late/week<extra></extra>")
        fig.update_xaxes(title="Extra labour cost vs baseline (AED / week)")
        fig.update_yaxes(title="Late orders per week", rangemode="tozero")
        ui.show(ui.plot_layout(fig, height=360, legend=False), key="sc_cost")
        bl = v2[v2.delta_cost_aed <= v2.delta_cost_aed.quantile(0.5)].nsmallest(3, "late_orders").scenario.tolist() if len(v2) else []
        ui.note("Bottom-left is best: few late orders for little money" + (f" — here <b>{', '.join(bl)}</b>." if bl else ".")
                + " Points far to the right add cost without removing more late orders.")

    st.subheader("🧊 Scenario space in 3D — drag to rotate")
    from dashboard import motion
    ui.show(motion.scenario_space(sc), key="sc_3d")
    st.caption(f"Every scenario ({len(sc)} × 10 runs) placed by extra labour cost, late orders and how busy pickers are; colour = on-time. "
               "The best region is low cost, few late orders and pickers below 97% busy. Diamonds = higher demand.")

    st.subheader("Full results")
    show = sc.copy()
    show["group"] = show.question.map(GROUPS)
    st.dataframe(show[["scenario", "name", "group", "change", "on_time_rate", "on_time_ci95", "share_runs_meeting_target",
                       "late_orders", "util_pick", "util_pack", "util_stage", "util_receive", "avg_dock_to_stock_h", "headcount_week",
                       "delta_cost_aed", "labor_cost_per_order_aed"]],
                 hide_index=True, width="stretch", height=420, column_config={
                     "scenario": "ID", "name": "Scenario", "group": "Question", "change": "Change",
                     "on_time_rate": st.column_config.NumberColumn("On-time", format="percent"),
                     "on_time_ci95": st.column_config.NumberColumn("± 95% CI", format="percent"),
                     "share_runs_meeting_target": st.column_config.ProgressColumn("Weeks ≥ 98%", format="percent", min_value=0, max_value=1),
                     "late_orders": st.column_config.NumberColumn("Late / week", format="%.0f"),
                     "util_pick": st.column_config.NumberColumn("Pick util.", format="percent"),
                     "util_pack": st.column_config.NumberColumn("Pack util.", format="percent"),
                     "util_receive": st.column_config.NumberColumn("Receive util.", format="percent"),
                     "util_stage": st.column_config.NumberColumn("Stage util.", format="percent"),
                     "avg_dock_to_stock_h": st.column_config.NumberColumn("Dock-to-stock h", format="%.2f"),
                     "headcount_week": st.column_config.NumberColumn("Workers", format="%d"),
                     "delta_cost_aed": st.column_config.NumberColumn("Extra AED/week", format="%.0f"),
                     "labor_cost_per_order_aed": st.column_config.NumberColumn("AED / order", format="%.2f")})
    st.download_button("Download scenario summary (CSV)", sc.to_csv(index=False), "scenario_summary.csv", "text/csv")

    st.subheader("Compare two scenarios run by run")
    names = dict(zip(sc.scenario, sc.scenario + " · " + sc.name))
    a1, a2 = st.columns(2)
    with a1:
        sa = st.selectbox("Scenario A", list(names), index=0, format_func=names.get)
    with a2:
        sb = st.selectbox("Scenario B", list(names), index=list(names).index("S09"), format_func=names.get)
    ra = runs[runs.scenario == sa].sort_values("seed")
    rb = runs[runs.scenario == sb].sort_values("seed")
    fig = go.Figure()
    for i, (r, sid) in enumerate([(ra, sa), (rb, sb)]):
        fig.add_scatter(x=[f"Run {j + 1}" for j in range(len(r))], y=r.on_time_rate * 100, name=names[sid], mode="lines+markers",
                        line=dict(width=2, color=t["series"][i]), marker=dict(size=8),
                        customdata=r[["seed", "late_orders_week", "worst_week_on_time"]].values,
                        hovertemplate="%{x} (seed %{customdata[0]}): %{y:.2f}% over 3 weeks · %{customdata[1]:,.0f} late/week"
                                      " · worst week %{customdata[2]:.2%}<extra></extra>")
    fig.add_hline(y=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"])
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(title="On-time %")
    ui.show(ui.plot_layout(fig, height=320), key="sc_cmp")
    ra_i, rb_i = ra.set_index("seed"), rb.set_index("seed")
    common = ra_i.index.intersection(rb_i.index)
    diff = (rb_i.loc[common, "on_time_rate"] - ra_i.loc[common, "on_time_rate"]) * 100
    better = int((diff > 1e-12).sum())
    ui.note(f"Same 10 runs, same orders. B is better than A in <b>{better} of {len(common)} runs</b>; "
            f"average difference {diff.mean():+.2f} pts. Run-to-run swings come from random demand and task times.")

    st.subheader("Demand growth: what extra demand does, and the staff it needs")
    si = sc.set_index("scenario")
    lv = []
    for pct_, today_, staffed in [(10, "S16", "S22"), (15, "S12", "S15"), (20, "S17", "S23"), (30, "S18", "S24")]:
        if today_ in si.index:
            lv.append({"demand": f"+{pct_}%", "today": si.loc[today_, "on_time_rate"], "staffed": si.loc[staffed, "on_time_rate"] if staffed in si.index else None,
                       "plan": si.loc[staffed, "change"] if staffed in si.index else "", "extra": si.loc[staffed, "delta_cost_aed"] if staffed in si.index else None,
                       "cpo": si.loc[staffed, "labor_cost_per_order_aed"] if staffed in si.index else None})
    if lv:
        import pandas as pd
        lv = pd.DataFrame(lv)
        fig = go.Figure()
        fig.add_bar(x=lv.demand, y=lv.today * 100, name="Today's staff", marker_color=ui.STATUS["critical"], marker_cornerradius=4,
                    hovertemplate="%{x}: %{y:.1f}%<extra>today's staff</extra>")
        fig.add_bar(x=lv.demand, y=lv.staffed * 100, name="With the planned extra staff", marker_color=ui.STATUS["good"], marker_cornerradius=4,
                    hovertemplate="%{x}: %{y:.2f}%<extra>planned staff</extra>")
        fig.add_hline(y=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"])
        fig.update_layout(barmode="group"); fig.update_yaxes(title="On-time % (30-week avg)", range=[0, 102]); fig.update_xaxes(title="Demand vs today")
        p1, p2 = st.columns([1, 1], gap="large")
        with p1:
            ui.show(ui.plot_layout(fig, height=320), key="sc_growth")
        with p2:
            st.dataframe(lv, hide_index=True, width="stretch", column_config={
                "demand": "Demand", "today": st.column_config.NumberColumn("Today's staff", format="percent"),
                "staffed": st.column_config.NumberColumn("Planned staff", format="percent"), "plan": "Planned staffing",
                "extra": st.column_config.NumberColumn("Extra AED/week", format="%+,.0f"), "cpo": st.column_config.NumberColumn("AED / order", format="%.2f")})
        ui.note("Even +10% demand overwhelms today's roster: picking already runs at capacity. Growth needs pickers <b>and</b> packers "
                "planned together (and stagers at +30%). Cost per order changes little because volume grows with the staff. "
                "For a cheaper, day-by-day roster see the <b>Optimiser</b>.", title="What this tells you")
    st.caption("Limits: simulated data; no night-pay premium in Phase 3 scenarios; cross-trained staff assumed to pick at full speed. "
               "Breaks, no-shows (3.4%), new hires (10%) and sorter jams are in every run, including the baseline (Phase 11).")
