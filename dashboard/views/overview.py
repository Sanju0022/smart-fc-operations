"""Overview: headline KPIs, alerts, the story in four lines, and the recommendation."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, motion, nav, twin3d, ui
from dashboard.views.common import day_short, set_focus_from_chart


def render():
    k = data.kpis()
    s = k["kpi_summary"].iloc[0]
    T = data.TARGETS
    m = data.run_meta()
    n_weeks = len(k["daily_service"]) / 7
    ui.hero("Smart FC Operations Control Tower",
            "Find bottlenecks, backlogs and missed truck cut-offs in a simulated fulfillment center, "
            "then test staffing changes before making them.",
            [("Simulated data", "sim"), (f"{data.day_label(m['measured_from'])[4:]} – {data.day_label(m['measured_to'])[4:]} 2026 "
                                         f"({n_weeks:.0f} weeks) · seed {m['seed']}", ""), ("KPIs calculated in SQL", "calc"),
             ("Author: Sanjay Seemakurti", "")])

    ui.kpi_cards([
        {"label": "On-time dispatch", "value": s.on_time_rate, "fmt": "pct",
         "sub": f"target ≥ {T['on_time_rate']:.0%}", "status": ui.status_of(s.on_time_rate, T["on_time_rate"])},
        {"label": "Late orders", "value": s.late_orders, "fmt": "int", "sub": f"of {int(s.orders):,} orders",
         "status": "good" if s.late_orders == 0 else "critical"},
        {"label": "Click-to-ship", "value": s.avg_click_to_ship_h, "fmt": "h", "sub": f"P90 {s.p90_click_to_ship_h:.1f} h"},
        {"label": "Units ordered", "value": s.units, "fmt": "int", "sub": f"{int(s.orders):,} orders"},
        {"label": "Pick accuracy", "value": s.pick_accuracy, "fmt": "pct", "sub": f"target ≥ {T['pick_accuracy']:.1%}",
         "status": ui.status_of(s.pick_accuracy, T["pick_accuracy"])},
        {"label": "Labour cost / order", "value": s.labor_cost_per_order_aed, "fmt": "aed2",
         "sub": f"AED {s.labor_cost_aed / n_weeks:,.0f} per week*"},
        {"label": "Dock-to-stock", "value": s.avg_dock_to_stock_h, "fmt": "h", "sub": "truck arrival → stowed"},
        {"label": "Units / paid hour", "value": s.units_per_paid_hour, "fmt": "dec1", "sub": f"{s.paid_labor_hours:,.0f} paid hours"},
    ], key="ov")
    st.caption("*Labour cost uses an illustrative AED 30 per paid hour. All values: simulated data, calculated with sql/01_kpi_summary.sql.")

    c1, c2 = st.columns([1.15, 1], gap="large")
    with c1:
        st.subheader("Daily on-time dispatch")
        d = k["daily_service"]
        t = ui.tok()
        colors = [ui.STATUS["good"] if v >= T["on_time_rate"] else ui.STATUS["critical"] for v in d.on_time_rate]
        fig = go.Figure(go.Bar(
            x=[day_short(x) for x in d.order_date], y=d.on_time_rate * 100, marker_color=colors, marker_cornerradius=4,
            customdata=d[["order_date", "late_orders", "orders"]].values,
            text=[f"{v * 100:.1f}%" if v < T["on_time_rate"] else "" for v in d.on_time_rate], textposition="outside",
            textfont=dict(color=t["ink"]),
            hovertemplate="%{x}<br>On-time %{y:.2f}%<br>Late %{customdata[1]:,} of %{customdata[2]:,}<extra></extra>",
            name="On-time %"))
        fig.add_hline(y=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"],
                      annotation_text=f"target {T['on_time_rate']:.0%}", annotation_position="top left",
                      annotation_font_color=t["ink2"])
        fig.update_yaxes(range=[min(80, d.on_time_rate.min() * 100 - 3), 101], title="On-time %")
        ui.show(ui.plot_layout(fig, height=320, legend=False), key="ov_daily", on_select=lambda: set_focus_from_chart("ov_daily"),
                selection_mode="points")
        worst = d.loc[d.on_time_rate.idxmin()]
        wd = d.assign(dow=pd.to_datetime(d.order_date).dt.dayofweek).groupby("dow")[["orders", "late_orders"]].sum()
        wd["ot"] = 1 - wd.late_orders / wd.orders
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        good = [names[i] for i in wd.index if wd.loc[i, "ot"] >= T["on_time_rate"]]
        bad = [f"{names[i]} {wd.loc[i, 'ot']:.1%}" for i in wd.index if wd.loc[i, "ot"] < T["on_time_rate"]]
        ui.note(f"The same pattern repeats every week: <b>{', '.join(good) or 'no day'}</b> meet the target; "
                f"<b>{', '.join(bad) or 'none'}</b> fall short (3-week averages). Worst day: <b>{data.day_label(worst.order_date)}</b> "
                f"({worst.on_time_rate:.1%}, {int(worst.late_orders):,} late). "
                f"Green ✔ = on target, red ✖ = below. Click a bar to focus the hourly charts on that day.")
    with c2:
        st.subheader("Where the work gets stuck")
        bn = k["bottleneck"].sort_values("utilization")
        cols = []
        for u in bn.utilization:
            cols.append(ui.STATUS["critical"] if u > 0.97 else ui.STATUS["warning"] if u > T["util_high"]
                        else ui.STATUS["good"] if u >= T["util_low"] else ui.tok()["series"][0])
        fig = go.Figure(go.Bar(
            y=[data.ROLE_LABEL[r] for r in bn.stage], x=bn.utilization * 100, orientation="h", marker_color=cols,
            marker_cornerradius=4, customdata=bn[["avg_wait_min", "peak_hourly_queue"]].values,
            hovertemplate="%{y}: %{x:.1f}% busy<br>Avg wait %{customdata[0]:.1f} min · peak queue %{customdata[1]:,}<extra></extra>"))
        fig.add_vrect(x0=T["util_low"] * 100, x1=T["util_high"] * 100, fillcolor=ui.STATUS["good"], opacity=0.08, line_width=0,
                      annotation_text="healthy 75–90%", annotation_position="top left",
                      annotation_font_color=ui.tok()["ink2"])
        fig.update_xaxes(range=[0, 105], title="Utilisation % (time on tasks ÷ shift time)")
        sel = ui.show(ui.plot_layout(fig, height=320, legend=False), key="ov_util", on_select="rerun", selection_mode="points")
        try:
            pts = sel["selection"]["points"]
        except (TypeError, KeyError):
            pts = []
        if pts:
            lab = pts[0].get("y")
            role = next((r for r, l in data.ROLE_LABEL.items() if l == lab), None)
            if role and st.session_state.get("_ov_dlg") != role:
                st.session_state["_ov_dlg"] = role
                station_dialog(role)
        else:
            st.session_state.pop("_ov_dlg", None)
        st.caption("Tip: click a bar to open that station's details.")
        top = k["bottleneck"].iloc[0]
        ui.note(f"<b>{data.ROLE_LABEL[top.stage]}</b> is the bottleneck: busy {top.utilization:.1%} of the shift, "
                f"orders wait {top.avg_wait_min:.0f} min on average and up to {int(top.peak_hourly_queue):,} tasks queue at once. "
                f"Every other station has spare time.")

    st.subheader("▶ Time-lapse: watch the queues build through a day")
    days = k["daily_service"]
    worst = days.loc[days.on_time_rate.idxmin(), "order_date"]
    f = st.session_state.get("focus_day", "All week")
    opts = days.order_date.tolist()
    dsel = st.selectbox("Day", opts, index=opts.index(f if f in opts else worst), format_func=data.day_label, key="ov_tl_day",
                        help="Defaults to the worst day (or the Focus day in the sidebar). Press ▶ Play under the chart.")
    ui.show(motion.day_timelapse(dsel), key=f"ov_tl_{dsel}")
    ui.note("Press <b>▶ Play</b> (or drag the slider) to step through the day hour by hour. Watch the pick queue fill overnight, "
            "drain once shift A starts at 06:00, and the truck lanes fill and empty at each departure. Bars turn amber above 100 and red above 500 waiting.",
            title="How to use it")

    st.subheader("The story in four lines")
    hb = k["hourly_backlog"]
    morn = hb[hb.hour_ts.str.endswith("06:00:00")]
    mw = morn.groupby(pd.to_datetime(morn.hour_ts).dt.dayofweek).open_orders.mean()
    _DN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    cut = k["cutoff_performance"].set_index("promised_wave")
    worst_wave = cut.late_orders.idxmax(); late_10 = cut.loc[worst_wave, "late_orders"]
    lat = k["lateness"]
    th = k["throughput_daily"]
    st.markdown(
        f"1. **Capacity cap:** shipments stay between {th.orders_shipped.min():,} and {th.orders_shipped.max():,} orders a day "
        f"whatever the demand — that is the pick capacity.\n"
        f"2. **Backlog builds every week:** the 06:00 backlog is highest on {_DN[int(mw.idxmax())]} mornings (on average {int(mw.max()):,}; peak "
        f"{int(morn.open_orders.max()):,} on {data.ts_label(morn.loc[morn.open_orders.idxmax(), 'hour_ts'])[:10]}) because there is no night shift and "
        f"Monday–Wednesday are the busiest days, then falls to about {int(mw.min()):,} on {_DN[int(mw.idxmin())]} after the quiet weekend.\n"
        f"3. **Crunch point:** the {worst_wave} truck is missed most — {int(late_10):,} of {int(s.late_orders):,} late orders "
        f"({late_10 / s.late_orders:.0%}).\n"
        + (f"4. **Short delays:** every late order left on the next truck (avg {lat.avg_hours_late.iloc[0]:.1f} h late), so this is a crunch, not a breakdown."
           if len(lat) == 1 else
           f"4. **How late:** {lat.orders.iloc[0] / lat.orders.sum():.0%} of late orders left on the next truck; the rest waited "
           f"{int(lat.trucks_late.max())} trucks at most (avg {(lat.orders * lat.avg_hours_late).sum() / lat.orders.sum():.1f} h late)."))

    runs = data.scenario_runs()
    sc = data.scenario_summary().set_index("scenario")
    b = sc.loc["S00"]
    same = [x for x in ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S11", "S19", "S20", "S21", "S26", "S27", "S31"] if x in sc.index]
    ss = sc.loc[same].copy()
    if "delta_total_cost_aed" in ss:                     # labour + other costs (e.g. sorter maintenance)
        ss["delta_cost_aed"] = ss["delta_total_cost_aed"]
    # "zero cost" = same paid headcount as today (reallocation or rules); S21 is a process project whose cost is not modelled
    # ...and it must not just move the problem inbound (dock-to-stock stays within best-in-class 3.1 h, receivers not overloaded)
    zero = ss[(ss.headcount_week == b.headcount_week) & (ss.index != "S21") & (ss.delta_cost_aed.abs() < 100) & (ss.avg_dock_to_stock_h < 3.1) & (ss.util_receive <= 0.97)]
    zero = zero.sort_values(["on_time_rate", "delta_cost_aed"], ascending=[False, True])
    paid = ss[(ss.headcount_week > b.headcount_week) & (ss.on_time_rate >= T["on_time_rate"])].copy()
    # scenario costs use AED 30/h for every shift; a real night shift would carry the +25% premium used by the optimiser
    paid["eff_cost"] = paid.delta_cost_aed * np.where(paid.name.str.contains("Night"), 1.25, 1.0)
    paid = paid.sort_values("eff_cost")
    st.subheader(f"Management insights (from {int(runs.weeks.sum()):,} simulated weeks)")
    st.caption("First: what the data shows (calculated). Then: proposed actions, each one tested in the simulation (mean of 10 × 3-week runs).")
    oc = st.container()
    ac = st.container()
    cap_txt = ", ".join(f"{sc.loc[x, 'name']} → {sc.loc[x, 'delta_on_time_pts']:+.2f} pts" for x in ["S19", "S20"] if x in sc.index) or "not tested"
    with oc, st.container(border=True):
        st.markdown("**Observed**")
        obs = [f"- Baseline on-time over 30 simulated weeks: **{b.on_time_rate:.2%}** (target met in {b.share_weeks_meeting_target:.0%} of weeks; "
               f"this recorded run: {s.on_time_rate:.2%}).",
               f"- Bottleneck: **{data.ROLE_LABEL[k['bottleneck'].iloc[0].stage]}** at {k['bottleneck'].iloc[0].utilization:.1%} utilisation (of available time).",
               f"- Extra sort or staging capacity: {cap_txt}."]
        if "absence_rate" in sc:
            obs.append(f"- Real life: breaks take 1 h of every 8; no-shows {sc.loc['S00', 'absence_rate']:.1%} of shifts; sorter available "
                       f"{sc.loc['S00', 'sorter_availability']:.1%} of its running time (Safety, people & equipment page).")
        if "S12" in sc.index:
            obs.append(f"- Demand +15% with today's staff: **{sc.loc['S12', 'on_time_rate']:.1%}** on time.")
        st.markdown("\n".join(obs))
    with ac:
        rc = st.columns(3)
        cards = []
        if len(zero) and zero.iloc[0].delta_on_time_pts > 0.5:
            cards.append(("1 · No extra people", zero.index[0]))
        if len(paid):
            cards.append(("2 · Cheapest paid fix", paid.index[0]))
        grow = [x for x in ["S22", "S23", "S24", "S15"] if x in sc.index]
        if grow:
            g = max(grow, key=lambda x: sc.loc[x, "orders_week"])
            cards.append(("3 · Peak demand plan", g))
        for col, (ttl, sid) in zip(rc, cards):
            r = sc.loc[sid]
            with col, st.container(border=True):
                st.markdown(f"**{ttl}**")
                st.markdown(f"{r['name']}  \n<small>{r.change}</small>", unsafe_allow_html=True)
                st.metric("On-time (30-week avg)", f"{r.on_time_rate:.2%}", f"{r.delta_on_time_pts:+.2f} pts vs today" if abs(r.orders_week - b.orders_week) < 1 else "at higher demand",
                          delta_arrow="off", delta_color="off")
                st.caption(f"{r.delta_cost_aed:+,.0f} AED/week ({r.delta_cost_aed / b.labor_cost_aed:+.1%} labour) · {r.share_weeks_meeting_target:.0%} of weeks ≥ 98%")
    ui.note("Each action was simulated with the same 10 seeds as the baseline (paired comparison). Details and 95% confidence intervals: "
            "<b>Scenarios</b> page. Cheapest roster for next week's forecast: <b>Optimiser</b> page.", title="Evidence")


@st.dialog("Station details", width="large")
def station_dialog(role: str):
    k = data.kpis()
    bn = k["bottleneck"].set_index("stage")
    stt = k["stage_times"].set_index("stage")
    lab = k["labor_utilization"]; lab = lab[lab["shift"] == "ALL"].set_index("role")
    u, w = float(bn.loc[role, "utilization"]), float(stt.loc[role, "avg_wait_min"])
    lvl = data.station_status(u, w)
    st.markdown(f"### {data.ROLE_LABEL[role]} &nbsp; {ui.status_chip(lvl)}", unsafe_allow_html=True)
    c = st.columns(4)
    c[0].metric("Busy", f"{u:.1%}"); c[1].metric("Avg wait before it", f"{w:.0f} min")
    c[2].metric("Peak queue", f"{int(bn.loc[role, 'peak_hourly_queue']):,}"); c[3].metric("Productivity", f"{lab.loc[role, 'items_per_paid_hour']:.0f} {lab.loc[role, 'item_type']}/h")
    hb = k["hourly_backlog"]
    col = f"{role}_queue" if f"{role}_queue" in hb else "staged_orders"
    t = ui.tok()
    fig = go.Figure(go.Scatter(x=pd.to_datetime(hb.hour_ts), y=hb[col], mode="lines", line=dict(color=ui.STATUS.get(lvl, t["series"][0]), width=1.6),
                               fill="tozeroy", hovertemplate="%{x|%a %d %b %H:00}: %{y:,} waiting<extra></extra>"))
    fig.update_yaxes(title="waiting")
    st.markdown("**Queue at this station, every hour of the 3 weeks**")
    ui.show(ui.plot_layout(fig, height=240, legend=False), key=f"dlg_{role}")
    peak_t = float(hb.loc[hb[col].idxmax(), "hour_min"])
    zone = {"stow": "storage", "stage": "ship"}.get(role, role)
    view = {"receive": "inbound", "stow": "storage", "pick": "pick", "pack": "pick", "sort": "outbound", "stage": "outbound"}[role]
    if twin3d.available() and st.button(f"🧊 Watch {data.ROLE_LABEL[role]} at its peak in the 3D Control Room", type="primary", width="stretch"):
        twin3d.send(t=peak_t, select=zone, view=view, overlay="queue", play=False)
        nav.go("control")
