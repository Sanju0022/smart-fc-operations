"""What-if simulator: run 1 or 3 new simulated weeks with your own staffing and demand."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui
from dashboard.data import WhatIf


def render():
    T = data.TARGETS
    t = ui.tok()
    ui.hero("What-if simulator", "Change staffing, demand or quality, then simulate 1 week (about 15 s) or the full 3-week baseline window (about 45 s).",
            [("Simulated live", "sim"), ("Same model + KPI SQL as the report", "calc"), ("Reproducible: fixed seed", "")])

    with st.form("whatif"):
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**Pickers**")
            pa = st.slider("Shift A (06–14)", 6, 20, 12)
            pb = st.slider("Shift B (14–22)", 6, 20, 11)
            pn = st.slider("Night (22–06)", 0, 6, 0)
        with c2:
            st.markdown("**Other stations**")
            ka = st.slider("Packers shift A", 3, 10, 6)
            kb = st.slider("Packers shift B", 3, 10, 6)
            ra = st.slider("Receivers shift A", 1, 5, 3)
            rb = st.slider("Receivers shift B", 1, 5, 3)
        with c3:
            st.markdown("**Demand & process**")
            dem = st.slider("Demand change (%)", -20, 30, 0, step=5)
            err = st.slider("Wrong-pick rate (%)", 0.0, 3.0, 1.0, step=0.25)
            pri = st.radio("Work order", ["cutoff", "fifo"], horizontal=True,
                           format_func={"cutoff": "Earliest truck first", "fifo": "Oldest first"}.get)
            seed = st.number_input("Seed", 42, 51, 42, help="42–51 are the 10 runs used in Phase 3.")
        st.markdown("**Real-life factors** — people, safety and equipment")
        r1, r2, r3, r4 = st.columns(4)
        with r1:
            absn = st.slider("No-shows per day (%)", 0.0, 12.0, 3.4, step=0.2, help="3.4% = BLS absence rate for transportation & material moving workers (2025).")
        with r2:
            brk = st.selectbox("Breaks", list(data.BREAK_OPTIONS), format_func=lambda k: data.BREAK_OPTIONS[k][0],
                               help="UAE law: no more than 5 hours of work without breaks of at least 1 hour in total.")
        with r3:
            nh = st.slider("New hires (% of positions)", 0, 50, 10, step=5, help="New people are up to 50% slower and make twice the picking errors at first.")
        with r4:
            maint = st.toggle("Sorter preventive maintenance", False, help="Half as many sorter jams, AED 150 a day (illustrative).")
            weeks = st.radio("Length", [1, 3], horizontal=True, format_func={1: "1 week (fast)", 3: "3 weeks (= baseline)"}.get,
                             help="1 week = 2–8 Nov. 3 weeks = 19 Oct – 8 Nov, the same window as the baseline and Phase 3.")
        go_ = st.form_submit_button("Run simulation", type="primary", width="stretch")

    p = WhatIf(seed=int(seed), demand_pct=int(dem), pick_a=pa, pick_b=pb, pick_night=pn, pack_a=ka, pack_b=kb,
               receive_a=ra, receive_b=rb, pick_error_pct=float(err), priority=pri, weeks=int(weeks),
               absence_pct=float(absn), breaks=brk, new_hire_pct=int(nh), sorter_maint=bool(maint))
    if go_:
        st.session_state.whatif_last = p
    p = st.session_state.get("whatif_last")
    if p is None:
        st.info("Set the sliders and press **Run simulation**. Default values = today's staffing.")
        _explain()
        return
    ref = WhatIf(seed=p.seed, demand_pct=p.demand_pct, weeks=p.weeks)   # today's staffing, same demand, seed and length
    with st.spinner(f"Simulating {p.weeks} week{'s' if p.weeks > 1 else ''} of orders, picks, packs and trucks…"):
        res = data.run_whatif(p)
        base = data.run_whatif(ref)
    s, b = res["kpi_summary"].iloc[0], base["kpi_summary"].iloc[0]
    same = p == ref
    st.caption(f"Compared with **today's staffing** at the same demand ({p.demand_pct:+d}%), seed ({p.seed}) and length ({p.weeks} week{'s' if p.weeks > 1 else ''})."
               + (" Your settings equal today's staffing." if same else ""))

    ui.kpi_cards([
        {"label": "On-time dispatch", "value": s.on_time_rate, "fmt": "pct",
         "sub": f"today's staff: {b.on_time_rate:.2%}", "status": ui.status_of(s.on_time_rate, T["on_time_rate"]), "kind": "Simulated"},
        {"label": "Late orders", "value": s.late_orders, "fmt": "int", "sub": f"today's staff: {int(b.late_orders):,}", "kind": "Simulated"},
        {"label": "Labour cost / week", "value": s.labor_cost_aed / p.weeks, "fmt": "aed",
         "sub": f"{(s.labor_cost_aed - b.labor_cost_aed) / p.weeks:+,.0f} vs today", "kind": "Simulated"},
        {"label": "Cost per order", "value": s.labor_cost_per_order_aed, "fmt": "aed2",
         "sub": f"today's staff: AED {b.labor_cost_per_order_aed:.2f}", "kind": "Simulated"},
        {"label": "Click-to-ready", "value": s.avg_click_to_ready_h, "fmt": "h", "sub": f"today's staff: {b.avg_click_to_ready_h:.2f} h",
         "kind": "Simulated"},
        {"label": "Dock-to-stock", "value": s.avg_dock_to_stock_h, "fmt": "h", "sub": f"today's staff: {b.avg_dock_to_stock_h:.2f} h",
         "kind": "Simulated"},
    ], key="wi")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("On-time by day")
        fig = go.Figure()
        for i, (r, name) in enumerate([(base, "Today's staffing"), (res, "Your settings")]):
            d = r["daily_service"]
            fig.add_bar(x=[data.day_label(x)[:6] for x in d.order_date], y=d.on_time_rate * 100, name=name,
                        marker_color=t["series"][i], marker_cornerradius=4,
                        hovertemplate="%{x}: %{y:.2f}%<extra>" + name + "</extra>")
        fig.add_hline(y=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"])
        fig.update_layout(barmode="group", bargroupgap=0.08)
        lo = min(base["daily_service"].on_time_rate.min(), res["daily_service"].on_time_rate.min()) * 100
        fig.update_yaxes(title="On-time %", range=[max(0, lo - 5), 101])
        ui.show(ui.plot_layout(fig, height=320), key="wi_daily")
    with c2:
        st.subheader("Utilisation by station")
        fig = go.Figure()
        for i, (r, name) in enumerate([(base, "Today's staffing"), (res, "Your settings")]):
            lab = r["labor_utilization"]
            lab = lab[lab["shift"] == "ALL"].set_index("role").reindex(data.ROLE_ORDER)
            fig.add_bar(x=[data.ROLE_LABEL[x] for x in lab.index], y=lab.utilization * 100, name=name,
                        marker_color=t["series"][i], marker_cornerradius=4,
                        hovertemplate="%{x}: %{y:.1f}%<extra>" + name + "</extra>")
        fig.add_hrect(y0=T["util_low"] * 100, y1=T["util_high"] * 100, fillcolor=ui.STATUS["good"], opacity=0.08, line_width=0)
        fig.update_layout(barmode="group", bargroupgap=0.08)
        fig.update_yaxes(title="Utilisation %", range=[0, 105])
        ui.show(ui.plot_layout(fig, height=320), key="wi_util")

    lab = res["labor_utilization"]
    lab = lab[lab["shift"] == "ALL"].set_index("role")
    top = lab.utilization.idxmax()
    msg = (f"With your settings on-time is <b>{s.on_time_rate:.2%}</b> ({s.on_time_rate - b.on_time_rate:+.2%} vs today's staffing) "
           f"for {(s.labor_cost_aed - b.labor_cost_aed) / p.weeks:+,.0f} AED per week. The busiest station is now "
           f"<b>{data.ROLE_LABEL[top]} at {lab.loc[top, 'utilization']:.1%}</b>.")
    if lab.loc[top, "utilization"] > 0.97:
        msg += " That station is saturated — adding staff elsewhere will not help."
    ui.note(msg)
    sp, eq = res["safety_people"], res["equipment"].iloc[0]
    comp = (sp.break_compliance * sp.worked_shifts).sum() / sp.worked_shifts.sum()
    st.caption(f"People & safety in your run: {int(sp.absent_shifts.sum())} no-show shifts ({sp.absent_shifts.sum() / sp.rostered_shifts.sum():.1%}), "
               f"{int(sp.new_hire_shifts.sum())} shifts by new hires, break compliance {comp:.0%} (longest stretch without a break "
               f"{sp.max_longest_stretch_min.max() / 60:.1f} h; legal limit 5 h). Sorter: {int(eq.jams)} jams, {eq.downtime_hours:.1f} h stopped.")
    if p.breaks == "none":
        st.error("No breaks breaks UAE labour law (Federal Decree-Law 33/2021, Art. 18). Shown only to measure what breaks cost in capacity.")
    pr = res["priority_service"].set_index("order_priority")
    st.caption(f"Express orders: {pr.loc['express', 'on_time_rate']:.2%} on time · standard: {pr.loc['standard', 'on_time_rate']:.2%}. "
               "One simulated run = one possible outcome. Phase 3 used 10 runs of 3 weeks per scenario; try other seeds to see the spread.")
    _explain()


def _explain():
    with st.expander("Formulas and assumptions used by the simulator"):
        st.markdown(
            f"- **Demand:** base {data.FCConfig().base_orders_per_day:,.0f} orders/day × weekday factor × hourly pattern × (1 + demand change). Poisson arrivals. "
            "The hourly and weekday **shape** comes from the public Olist e-commerce orders; the volume is synthetic.\n"
            "- **Breaks:** 2 × 30 min per shift in two waves (UAE law: max 5 h without a break, ≥ 1 h of breaks). **No-shows:** 3.4% a day. "
            "**New hires:** 10% of positions, up to 50% slower at first. **Sorter:** jams every ~8 running hours, ~12 min to clear.\n"
            "- **Pick time** (min) = 2.0 + 0.4 × units, lognormal, CV 0.35. **Pack** = 1.0 + 0.15 × units, CV 0.30.\n"
            "- **Wrong pick** → caught at pack (0.5 min) → back into the pick queue.\n"
            "- **Orders** are released to the floor in waves every 15 min. 15% are **express**.\n"
            "- **On time** = shipped on or before the first carrier truck ≥ 2.5 h after the order (express: ≥ 1.5 h; trucks 10:00, 14:00, 18:00, 21:30).\n"
            "- **Work order:** earliest promised truck first; on the same truck express first, then the oldest order.\n"
            "- **Labour cost** = (scheduled + overtime hours) × AED 30 (illustrative; no night premium). Breaks and no-shows are paid.\n"
            "- **Utilisation** = time on tasks inside the shift ÷ time available (present, not on a break).\n"
            "- Same seed ⇒ same orders and task times, so the comparison with today's staffing is fair.\n"
            "- Full list: `docs/ASSUMPTIONS.md`. KPIs are calculated with the same SQL files as the reports.")
