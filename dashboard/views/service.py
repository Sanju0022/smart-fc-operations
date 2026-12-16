"""Service & dispatch: on-time by day and truck wave, lateness, hourly backlog (drill-down by day)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui
from dashboard.views.common import day_short, focus_day, hours_for_focus, set_focus_from_chart


def render():
    k = data.kpis()
    s = k["kpi_summary"].iloc[0]
    T = data.TARGETS
    t = ui.tok()
    ui.hero("Service & dispatch", "Is the customer promise kept, and where does the backlog come from?",
            [("Simulated data", "sim"), ("sql/02, 03, 04, 06, 08", "calc")])

    d = k["daily_service"]
    th = k["throughput_daily"]
    lat = k["lateness"]
    ui.kpi_cards([
        {"label": "On-time dispatch", "value": s.on_time_rate, "fmt": "pct", "sub": f"target ≥ {T['on_time_rate']:.0%}",
         "status": ui.status_of(s.on_time_rate, T["on_time_rate"])},
        {"label": "Days below target", "value": int((d.on_time_rate < T["on_time_rate"]).sum()), "fmt": "int", "sub": "of 7"},
        {"label": "Avg hours late", "fmt": "h",
         "value": float((lat.avg_hours_late * lat.orders).sum() / lat.orders.sum()) if len(lat) else 0.0,
         "sub": f"late orders left ≤ {int(lat.trucks_late.max()) if len(lat) else 0} truck after promise"},
        {"label": "Avg click-to-ready", "value": s.avg_click_to_ready_h, "fmt": "h", "sub": "FC processing time"},
        {"label": "Peak open orders", "value": int(k["hourly_backlog"].open_orders.max()), "fmt": "int",
         "sub": data.ts_label(k["hourly_backlog"].loc[k["hourly_backlog"].open_orders.idxmax(), "hour_ts"])},
    ], key="sv")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Orders placed vs shipped per day")
        m = d[["order_date", "orders"]].merge(th, left_on="order_date", right_on="work_date")
        fig = go.Figure()
        fig.add_bar(x=[day_short(x) for x in m.order_date], y=m.orders, name="Placed", marker_color=t["series"][0],
                    marker_cornerradius=4, customdata=m[["order_date"]].values,
                    hovertemplate="%{x}: %{y:,} placed<extra></extra>")
        fig.add_bar(x=[day_short(x) for x in m.order_date], y=m.orders_shipped, name="Shipped", marker_color=t["series"][1],
                    marker_cornerradius=4, customdata=m[["order_date"]].values,
                    hovertemplate="%{x}: %{y:,} shipped<extra></extra>")
        fig.update_layout(barmode="group", bargroupgap=0.08)
        fig.update_yaxes(title="Orders", rangemode="tozero")
        ui.show(ui.plot_layout(fig, height=330), key="sv_flow", on_select=lambda: set_focus_from_chart("sv_flow"),
                selection_mode="points")
        ui.note(f"Shipped stays between <b>{th.orders_shipped.min():,} and {th.orders_shipped.max():,}</b> a day while placed orders "
                f"range {d.orders.min():,}–{d.orders.max():,}. When more is placed than shipped, the gap rolls into tomorrow's backlog. "
                "Click a day to drill into its hours below.")
    with c2:
        st.subheader("On-time by promised truck")
        cw = k["cutoff_performance"]
        cols = [ui.STATUS["good"] if v >= T["on_time_rate"] else ui.STATUS["critical"] for v in cw.on_time_rate]
        fig = go.Figure(go.Bar(x=cw.promised_wave, y=cw.on_time_rate * 100, marker_color=cols, marker_cornerradius=4,
                               customdata=cw[["orders", "late_orders", "avg_slack_h"]].values,
                               text=[f"{int(v):,} late" for v in cw.late_orders], textposition="outside",
                               textfont=dict(color=t["ink2"]),
                               hovertemplate="%{x} truck<br>On-time %{y:.2f}%<br>%{customdata[0]:,} orders, "
                                             "%{customdata[1]:,} late<br>Avg slack %{customdata[2]:.1f} h<extra></extra>"))
        fig.add_hline(y=T["on_time_rate"] * 100, line_dash="dot", line_color=t["ink2"])
        fig.update_yaxes(range=[min(85, cw.on_time_rate.min() * 100 - 3), 101], title="On-time %")
        fig.update_xaxes(title="Carrier truck the order was promised to")
        ui.show(ui.plot_layout(fig, height=330, legend=False), key="sv_wave")
        ww = cw.set_index("promised_wave").late_orders.idxmax(); w10 = cw.set_index("promised_wave").loc[ww]
        ui.note(f"The <b>{ww} truck</b> holds {int(w10.late_orders):,} of {int(cw.late_orders.sum()):,} late orders "
                f"({w10.late_orders / max(1, cw.late_orders.sum()):.0%}). "
                + ("It carries the orders placed overnight, when nobody is picking." if ww == "10:00" else ""))

    f = focus_day()
    st.subheader("Hourly backlog" + ("" if f == "All week" else f" — {data.day_label(f)}"))
    hb = hours_for_focus(k["hourly_backlog"]).copy()
    hb["when"] = pd.to_datetime(hb.hour_ts)
    fig = go.Figure()
    for i, (col, name) in enumerate([("open_orders", "Open orders (placed, not yet staged)"),
                                     ("pick_queue", "Waiting to be picked"),
                                     ("staged_orders", "In truck lanes, waiting for truck")]):
        fig.add_scatter(x=hb.when, y=hb[col], name=name, mode="lines", line=dict(width=2, color=t["series"][i]),
                        hovertemplate="%{y:,}<extra>" + name + "</extra>")
    tr = data.table("outbound_trucks", measured_only=False)
    tr = tr[(tr.cutoff_ts >= hb.hour_ts.min()) & (tr.cutoff_ts <= hb.hour_ts.max())]
    for r in tr.itertuples():
        fig.add_vline(x=pd.Timestamp(r.cutoff_ts), line_width=1, line_dash="dot", line_color=t["axis"])
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(title="Orders", rangemode="tozero")
    ui.show(ui.plot_layout(fig, height=360), key="sv_hourly")
    st.caption("Dotted lines = carrier truck departures. Use Focus day in the sidebar (or click a day above) to zoom in.")
    if f == "All week":
        morn = hb[hb.hour_ts.str.endswith("06:00:00")].nlargest(2, "open_orders")
        top2 = " and ".join(f"{data.day_label(r.hour_ts[:10])} ({int(r.open_orders):,})" for r in morn.itertuples())
        share = hb.pick_queue.sum() / max(1, hb.open_orders.sum())
        ui.note(f"The orange line almost hides the blue one: <b>{share:.0%}</b> of open orders are waiting at picking. "
                "Open orders climb every night when nobody works (22:00–06:00), then fall through the day. "
                f"The highest 06:00 backlogs are <b>{top2}</b>. Order-level detail and dispatch risk: <b>Backlog & dispatch risk</b> page.")
    else:
        day = hb
        pk = day.loc[day.open_orders.idxmax()]
        dd = d.set_index("order_date").loc[f]
        ui.note(f"On {data.day_label(f)} the backlog peaks at <b>{int(pk.open_orders):,} open orders at {pk.hour_ts[11:16]}</b>. "
                f"Orders placed this day: {int(dd.orders):,}, on time {dd.on_time_rate:.2%} ({int(dd.late_orders):,} late).")

    with st.expander("Lateness detail and daily table"):
        st.dataframe(lat.rename(columns={"trucks_late": "Trucks late", "orders": "Late orders", "avg_hours_late": "Avg hours late"}),
                     hide_index=True, width="stretch")
        st.dataframe(d.assign(order_date=d.order_date.map(data.day_label)), hide_index=True, width="stretch",
                     column_config={"on_time_rate": st.column_config.ProgressColumn("On-time", format="percent", min_value=0, max_value=1),
                                    "avg_click_to_ship_h": st.column_config.NumberColumn("Click-to-ship (h)", format="%.2f"),
                                    "avg_click_to_ready_h": st.column_config.NumberColumn("Click-to-ready (h)", format="%.2f")})
