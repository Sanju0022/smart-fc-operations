"""Backlog & dispatch risk: where open orders are, how old they are, and which ones will miss their truck."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui
from dashboard.views.common import focus_day

RISK_COL = {"critical": ui.STATUS["critical"], "warning": ui.STATUS["warning"], "ok": ui.STATUS["good"]}
RISK_TXT = {"critical": "✖ Will miss its truck", "warning": "▲ Tight (< 60 min spare)", "ok": "✔ On track"}


def render():
    t = ui.tok()
    k = data.kpis()
    hb = k["hourly_backlog"]
    ui.hero("Backlog & dispatch risk", "Freeze the FC at any hour: see where every open order is, how long it has waited, and which ones are projected to miss their truck.",
            [("Simulated data", "sim"), ("Projection rule validated against what really happened", "calc")])
    ui.plain("The <b>backlog</b> is every order placed but not yet on a truck. <b>Aging</b> = how long each has been waiting. "
             "<b>Dispatch risk</b> answers: if pickers keep working in priority order at the rostered speed, will this order be staged before "
             "its truck leaves? Red ones need action now (overtime, extra pickers, or telling the customer).")
    hours = hb.hour_ts.tolist()
    f = focus_day()
    default = next((i for i, h in enumerate(hours) if f != "All week" and h.startswith(f) and h.endswith("07:00:00")), None)
    if "backlog_t" in st.session_state:          # sent from the 3D Control Room
        m = hb.index[hb.hour_min == st.session_state.pop("backlog_t")]
        if len(m):
            default = int(m[0]); st.session_state.pop("bl_snap", None)
    if default is None:
        default = int(hb.open_orders.idxmax())
    i = st.select_slider("Snapshot time", options=list(range(len(hours))), value=default, format_func=lambda j: data.ts_label(hours[j]), key="bl_snap",
                         help="Defaults to the peak-backlog hour (or 07:00 on the Focus day from the sidebar).")
    tm = float(hb.hour_min.iloc[i])
    a = data.backlog_snapshot(tm)
    risk = a.risk.value_counts()
    ui.kpi_cards([
        {"label": "Open orders", "value": len(a), "fmt": "int", "sub": f"at {data.ts_label(hours[i])}", "kind": "Calculated"},
        {"label": "Projected to miss", "value": int(risk.get("critical", 0)), "fmt": "int", "sub": "critical", "kind": "Projected",
         "status": "critical" if risk.get("critical", 0) else "good"},
        {"label": "Tight (< 60 min spare)", "value": int(risk.get("warning", 0)), "fmt": "int", "sub": "warning", "kind": "Projected",
         "status": "warning" if risk.get("warning", 0) else "good"},
        {"label": "Oldest open order", "value": float(a.age_h.max()) if len(a) else 0, "fmt": "h", "sub": "since the customer clicked", "kind": "Calculated"},
        {"label": "Express in backlog", "value": int((a.order_priority == "express").sum()), "fmt": "int", "sub": "served first", "kind": "Calculated"},
    ], key="bl")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Where the backlog is")
        steps = [s for s in data.STEP_ORDER if s in set(a.step)]
        fig = go.Figure()
        for r in ["ok", "warning", "critical"]:
            g = a[a.risk == r].step.value_counts().reindex(steps, fill_value=0)
            fig.add_bar(y=steps, x=g.values, orientation="h", name=RISK_TXT[r], marker_color=RISK_COL[r],
                        hovertemplate="%{y}: %{x:,}<extra>" + RISK_TXT[r] + "</extra>")
        fig.update_layout(barmode="stack"); fig.update_yaxes(autorange="reversed"); fig.update_xaxes(title="orders")
        ui.show(ui.plot_layout(fig, height=300), key="bl_step")
    with c2:
        st.subheader("Backlog aging")
        fig = go.Figure()
        cats = ["< 1 h", "1–2 h", "2–4 h", "4–8 h", "8–12 h", "12 h +"]
        for r in ["ok", "warning", "critical"]:
            g = a[a.risk == r].age_bucket.value_counts().reindex(cats, fill_value=0)
            fig.add_bar(x=cats, y=g.values, name=RISK_TXT[r], marker_color=RISK_COL[r])
        fig.update_layout(barmode="stack"); fig.update_xaxes(title="time since the order was placed"); fig.update_yaxes(title="orders")
        ui.show(ui.plot_layout(fig, height=300), key="bl_age")

    st.subheader("Backlog over the 3 weeks")
    fig = go.Figure()
    fig.add_scatter(x=pd.to_datetime(hb.hour_ts), y=hb.open_orders, name="Open orders", mode="lines", line=dict(color=t["series"][0], width=1.6),
                    hovertemplate="%{x|%a %d %b %H:00}: %{y:,}<extra>open</extra>")
    fig.add_scatter(x=pd.to_datetime(hb.hour_ts), y=hb.pick_queue, name="Waiting to pick", mode="lines", line=dict(color=t["series"][1], width=1.2),
                    hovertemplate="%{x|%a %d %b %H:00}: %{y:,}<extra>pick queue</extra>")
    fig.add_vline(x=pd.Timestamp(hours[i]).value / 1e6, line_color=t["ink2"], line_dash="dot")
    fig.update_yaxes(title="orders")
    ui.show(ui.plot_layout(fig, height=260), key="bl_trend")

    with st.expander("🏔️ 3D backlog landscape — drag to rotate, scroll to zoom", expanded=False):
        from dashboard import motion
        ui.show(motion.backlog_landscape(), key="bl_3d")
        st.caption("Each ridge is a night: orders pile up from 22:00 to 06:00 when nobody works, then the floor digs out during the day. "
                   "The highest peaks are the days that missed trucks.")

    st.subheader("Orders at risk right now")
    show = a[a.risk != "ok"].sort_values(["risk", "promised_cutoff_min", "created_min"], key=lambda s: s.map({"critical": 0, "warning": 1}) if s.name == "risk" else s)
    if show.empty:
        st.success("No order is projected to miss its truck at this moment.")
    else:
        start = pd.Timestamp(data.run_meta()["start_date"])
        tbl = pd.DataFrame({
            "Risk": show.risk.map(RISK_TXT), "Order": show.order_id, "Priority": show.order_priority, "Where now": show.step,
            "Waiting (h)": show.age_h.round(1),
            "Promised truck": [(start + pd.Timedelta(minutes=m)).strftime("%a %H:%M") for m in show.promised_cutoff_min],
            "Projected ready": [(start + pd.Timedelta(minutes=m)).strftime("%a %H:%M") if m == m and m < 1e8 else "—" for m in show.projected_ready_min],
            "Actually made it?": show.will_be_late.map({True: "✖ late", False: "✔ on time"})})
        st.dataframe(tbl.head(500), hide_index=True, width="stretch", height=320)
        st.download_button("Download the at-risk list (CSV)", tbl.to_csv(index=False).encode(), f"at_risk_{hours[i][:13].replace(' ', '_')}.csv", "text/csv")

    with st.expander("How good is the risk projection? (checked on 168 snapshots)", expanded=False):
        v = data.risk_rule_validation()
        c = st.columns(4)
        c[0].metric("Flagged 'will miss' that really missed", f"{v['precision_critical']:.0%}", "precision")
        c[1].metric("Real misses flagged red", f"{v['recall_critical']:.0%}", "recall (critical)")
        c[2].metric("Real misses flagged red or amber", f"{v['recall_critical_or_warning']:.0%}", "recall")
        c[3].metric("Share of open orders that end up late", f"{v['base_rate']:.1%}", "base rate", delta_color="off", delta_arrow="off")
        st.caption("Every 3rd hour of the 3 weeks, the rule was applied using only what was known at that time (queue, roster, promise) and "
                   "compared with what the simulation later recorded. Capacity counts only pickers who showed up and are not on a break; the rule ignores rework, so it is slightly optimistic for orders "
                   "that later fail a quality check.")
