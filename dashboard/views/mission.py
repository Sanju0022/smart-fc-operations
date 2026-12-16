"""Level 4 — Mission mode: change the roster, run the real simulation, earn stars."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, nav, ui
from dashboard.data import WhatIf

NIGHT_PREMIUM = 0.25
MISSIONS = {
    "M1": {"name": "🚚 Rescue the trucks", "demand": 0, "budget": 3500,
           "brief": "A normal week (2–8 Nov) — but a tough one: breaks, a few no-shows and new hires leave pickers short, and carrier trucks keep "
                    "leaving without all their parcels. Get on-time dispatch to 98% without spending more than AED 3,500 a week extra."},
    "M2": {"name": "🛍️ Survive the big sale (+10% demand)", "demand": 10, "budget": 20000,
           "brief": "Marketing expects 10% more orders all week. With today's roster the floor drowns. Staff up — but the extra labour "
                    "budget is AED 20,000 a week. (Hard: plan pickers and packers together.)"},
    "M3": {"name": "♻️ Zero budget challenge", "demand": 0, "budget": 0,
           "brief": "No extra money at all. Can you reach 98% just by moving people between stations (e.g. cross-trained receivers or "
                    "sorters helping to pick)? Labour cost must not go up."},
}
STAR_RULES = [(0.995, 3, "best-in-class (≥ 99.5%)"), (0.98, 2, "target (≥ 98%)"), (0.95, 1, "close (≥ 95%)")]


def cost_of(res, p: WhatIf) -> float:
    s = res["kpi_summary"].iloc[0]
    lab = res["labor_utilization"]
    night_h = float(lab[(lab["shift"] == "N")].scheduled_hours.sum())
    return (float(s.labor_cost_aed) + NIGHT_PREMIUM * night_h * 30.0) / p.weeks


def stars(ot: float, within: bool) -> tuple[int, str]:
    if not within:
        return 0, "over budget"
    for thr, n, why in STAR_RULES:
        if ot >= thr:
            return n, why
    return 0, "below 95%"


def render():
    ui.hero("Level 4 · Mission: fix the FC", "You are the operations manager. Choose a mission, change the roster, and run the same simulation the analysis uses.",
            [("Simulated live", "sim"), ("1 simulated week ≈ 10–20 s", ""), ("Same model + KPI SQL as the reports", "calc")])
    ui.plain("Every run plays out about <b>30,000 orders</b> minute by minute with your roster. Stars: ⭐ ≥ 95% on time, ⭐⭐ ≥ 98% (the FC's target), "
             "⭐⭐⭐ ≥ 99.5% (industry best-in-class) — and you must stay within the budget. Tip: put people where the queue is (Level 3).")
    mid = st.segmented_control("Choose a mission", list(MISSIONS), format_func=lambda m: MISSIONS[m]["name"], default="M1", key="ms_id") or "M1"
    M = MISSIONS[mid]
    st.info(M["brief"])
    today = WhatIf(seed=42, demand_pct=M["demand"], weeks=1)
    with st.spinner("Simulating today's roster for this mission (once)…"):
        base = data.run_whatif(today)
    bcost = cost_of(base, today)
    bs = base["kpi_summary"].iloc[0]
    st.caption(f"Today's roster in this mission: **{bs.on_time_rate:.2%} on time**, {int(bs.late_orders):,} late orders, labour AED {bcost:,.0f}/week.")

    with st.form(f"ms_form_{mid}"):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.markdown("**🧺 Pickers**")
            pa = st.number_input("Shift A 06–14", 4, 24, 12, key=f"{mid}pa"); pb = st.number_input("Shift B 14–22", 4, 24, 11, key=f"{mid}pb")
            pe = st.number_input("Early 04–12", 0, 8, 0, key=f"{mid}pe"); pn = st.number_input("Night 22–06 (+25% pay)", 0, 8, 0, key=f"{mid}pn")
        with c2:
            st.markdown("**📦 Packers**")
            ka = st.number_input("Shift A", 2, 12, 6, key=f"{mid}ka"); kb = st.number_input("Shift B", 2, 12, 6, key=f"{mid}kb")
        with c3:
            st.markdown("**🔀 Sort · 🛗 Stage**")
            sa = st.number_input("Sorters A", 1, 5, 2, key=f"{mid}sa"); sb = st.number_input("Sorters B", 1, 5, 2, key=f"{mid}sb")
            ga = st.number_input("Stagers A", 1, 5, 2, key=f"{mid}ga"); gb = st.number_input("Stagers B", 1, 5, 2, key=f"{mid}gb")
        with c4:
            st.markdown("**🚛 Receivers**")
            ra = st.number_input("Shift A", 1, 5, 3, key=f"{mid}ra"); rb = st.number_input("Shift B", 1, 5, 3, key=f"{mid}rb")
            st.caption("Fewer receivers = slower restocking (dock-to-stock rises).")
        go_ = st.form_submit_button("▶ Run the simulation", type="primary", width="stretch")
    p = WhatIf(seed=42, demand_pct=M["demand"], pick_a=int(pa), pick_b=int(pb), pick_early=int(pe), pick_night=int(pn), pack_a=int(ka), pack_b=int(kb),
               sort_a=int(sa), sort_b=int(sb), stage_a=int(ga), stage_b=int(gb), receive_a=int(ra), receive_b=int(rb), weeks=1)
    key = f"ms_last_{mid}"
    if go_:
        st.session_state[key] = p
    p = st.session_state.get(key)
    if p is None:
        return
    with st.spinner("Running your FC for a week: orders, pickers, packers, trucks…"):
        res = data.run_whatif(p)
    s = res["kpi_summary"].iloc[0]
    cost = cost_of(res, p)
    extra = cost - bcost
    within = extra <= M["budget"] + 1e-6
    n, why = stars(float(s.on_time_rate), within)
    g = ui._game()
    att = {"mission": mid, "on_time": float(s.on_time_rate), "extra": extra, "stars": n, "late": int(s.late_orders),
           "roster": f"P {p.pick_a}/{p.pick_b}" + (f" +E{p.pick_early}" if p.pick_early else "") + (f" +N{p.pick_night}" if p.pick_night else "")
                     + f" · K {p.pack_a}/{p.pack_b} · S {p.sort_a}/{p.sort_b} · G {p.stage_a}/{p.stage_b} · R {p.receive_a}/{p.receive_b}"}
    if go_ and (not g["missions"] or g["missions"][-1] != att):
        g["missions"].append(att)

    t = ui.tok()
    st.html(f"""<div class="ms-score"><div class="stars">{''.join(f'<span style="animation-delay:{i * .25:.2f}s" class="{"on" if i < n else "off"}">★</span>' for i in range(3))}</div>
      <div><div class="big">{s.on_time_rate:.2%} on time</div><div class="sm">{why} · {int(s.late_orders):,} late orders · extra labour
      <b style="color:{ui.STATUS['good'] if within else ui.STATUS['critical']}">{extra:+,.0f} AED/week</b> (budget {M['budget']:+,} AED)</div></div></div>
      <style>.ms-score{{display:flex;gap:18px;align-items:center;border:1px solid {t['border']};border-radius:14px;padding:14px 18px;background:{t['surface']};margin:8px 0 12px}}
      .ms-score .stars span{{font-size:2.6rem;display:inline-block;animation:pop .5s cubic-bezier(.2,1.4,.4,1) both}}
      .ms-score .stars .on{{color:#eda100}} .ms-score .stars .off{{color:{t['grid']}}}
      .ms-score .big{{font-size:1.6rem;font-weight:800;color:{t['ink']}}} .ms-score .sm{{color:{t['ink2']}}}
      @keyframes pop{{from{{transform:scale(.2);opacity:0}}to{{transform:none;opacity:1}}}}
      @media (prefers-reduced-motion: reduce){{.ms-score .stars span{{animation:none}}}}</style>""")
    if n >= 2:
        ui.award(badge="rescuer", xp=50)
        ui.award("L4")
    if n == 3:
        ui.award(badge="best", xp=80)

    lab = res["labor_utilization"]; lab = lab[lab["shift"] == "ALL"].set_index("role")
    blab = base["labor_utilization"]; blab = blab[blab["shift"] == "ALL"].set_index("role")
    roles = [r for r in data.ROLE_ORDER if r in lab.index]
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("How busy each station was")
        fig = go.Figure()
        fig.add_bar(y=[data.ROLE_LABEL[r] for r in roles], x=[blab.loc[r, "utilization"] * 100 for r in roles], orientation="h", name="Today's roster",
                    marker_color=t["grid"], hovertemplate="%{y}: %{x:.1f}%<extra>today</extra>")
        fig.add_bar(y=[data.ROLE_LABEL[r] for r in roles], x=[lab.loc[r, "utilization"] * 100 for r in roles], orientation="h", name="Your roster",
                    marker_color=[ui.STATUS[data.station_status(lab.loc[r, "utilization"])] for r in roles], hovertemplate="%{y}: %{x:.1f}%<extra>yours</extra>")
        fig.add_vrect(x0=75, x1=90, fillcolor=ui.STATUS["good"], opacity=0.08, line_width=0)
        fig.update_layout(barmode="group"); fig.update_xaxes(range=[0, 105], title="busy %")
        ui.show(ui.plot_layout(fig, height=300), key="ms_util")
    with c2:
        st.subheader("On-time by day")
        fig = go.Figure()
        for i, (r, nm) in enumerate([(base, "Today's roster"), (res, "Your roster")]):
            d = r["daily_service"]
            fig.add_bar(x=[data.day_label(x)[:6] for x in d.order_date], y=d.on_time_rate * 100, name=nm,
                        marker_color=t["grid"] if i == 0 else t["series"][0], marker_cornerradius=4)
        fig.add_hline(y=98, line_dash="dot", line_color=t["ink2"])
        lo = min(base["daily_service"].on_time_rate.min(), res["daily_service"].on_time_rate.min()) * 100
        fig.update_yaxes(range=[max(0, lo - 5), 101], title="on-time %")
        ui.show(ui.plot_layout(fig, height=300), key="ms_daily")

    tips = []
    for r in roles:
        u = lab.loc[r, "utilization"]
        if u > 0.97:
            tips.append(f"🔴 **{data.ROLE_LABEL[r]}** is still overloaded ({u:.0%} busy) — that is where parcels wait.")
        elif u < 0.6:
            tips.append(f"🔵 **{data.ROLE_LABEL[r]}** has lots of spare time ({u:.0%} busy) — could someone move from here?")
    if not within:
        tips.append(f"💸 You are {extra - M['budget']:,.0f} AED/week over budget. Remove people where utilisation is low, or avoid the night premium.")
    if s.on_time_rate >= 0.98 and within and extra > M["budget"] * 0.6 and M["budget"] > 0:
        tips.append("💡 Target met! Can you do it cheaper? Try removing one person at a time.")
    if float(s.avg_dock_to_stock_h) > 3.1:
        tips.append(f"📦 Dock-to-stock is {s.avg_dock_to_stock_h:.1f} h (best-in-class < 3.1 h) — inbound got slower.")
    if tips:
        with st.container(border=True):
            st.markdown("**Coach's notes (from your run)**")
            for x in tips:
                st.markdown(x)

    att_df = pd.DataFrame([a for a in g["missions"] if a["mission"] == mid])
    if len(att_df):
        st.subheader("Your attempts")
        att_df = att_df.sort_values(["stars", "on_time", "extra"], ascending=[False, False, True])
        st.dataframe(att_df.drop(columns=["mission"]), hide_index=True, width="stretch", column_config={
            "on_time": st.column_config.NumberColumn("On-time", format="percent"), "extra": st.column_config.NumberColumn("Extra AED/week", format="%+,.0f"),
            "stars": st.column_config.NumberColumn("★", format="%d"), "late": "Late orders", "roster": "Roster (P pick · K pack · S sort · G stage · R receive)"})
    st.caption("Mission runs simulate one week (2–8 Nov, seed 42, empty FC at the start). The Scenarios page tests the same ideas over 10 × 3 weeks, "
               "which is the evidence to use for real decisions.")
    nav.link("optimiser", "See what the optimiser recommends →")
    nav.link("benchmarks", "Level 5 · Beat the benchmark →")
