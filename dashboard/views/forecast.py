"""Forecast & staffing (Phase 6): next week's demand forecast and the optimised pick/pack roster, checked in simulation."""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui

SHIFT_LABEL = {"E": "E 04–12", "A": "A 06–14", "M": "M 10–18", "B": "B 14–22", "N": "N 22–06 (+25%)"}
DAYS = ["Mon 9", "Tue 10", "Wed 11 (11.11)", "Thu 12", "Fri 13", "Sat 14", "Sun 15"]


def render():
    P = data.phase6()
    S, nw, hist, bt, val, plan, it = P["summary"], P["next_week"], P["history"], P["backtest"], P["validation"], P["plan"], P["iterations"]
    t = ui.tok()
    best = S["best_model"]
    btm = bt.groupby("model")[["wape", "mae", "bias", "daily_wape"]].mean().sort_values("wape")
    acc = S["accuracy_on_actual"][best]
    agg = val.groupby("plan").agg(on_time=("on_time_rate", "mean"), worst=("on_time_rate", "min"),
                                  weeks=("on_time_rate", lambda x: int((x >= 0.98).sum())), late=("late_orders", "mean"),
                                  cost=("labour_cost_aed", "mean"), cpo=("cost_per_order_aed", "mean"),
                                  pick_shifts=("pick_shifts", "mean"), pack_shifts=("pack_shifts", "mean"))
    rec = agg[agg.index.str.contains("recommended")].iloc[0]
    today = agg.loc[[i for i in agg.index if i.startswith("Today")][0]]
    daily = nw.groupby("date")[["forecast", "upper", "actual"]].sum()
    peak = daily.forecast.idxmax()

    ui.hero("Forecast & staffing", "Next week (Mon 9 – Sun 15 Nov) includes the 11.11 sale. Forecast the hourly orders, "
            "then find the cheapest pick/pack roster that still ships 98% on time — and prove it in simulation.",
            [("Predicted · ML forecast", "calc"), ("Optimised · MILP (HiGHS)", "calc"), ("Simulated · 10 weeks per plan", "sim")])
    ui.kpi_cards([
        {"label": "Forecast error (backtest)", "value": btm.wape.iloc[0], "fmt": "pct", "sub": f"{best}, hourly WAPE", "kind": "Calculated"},
        {"label": "Forecast for 11.11", "value": daily.loc[peak, "forecast"], "fmt": "int",
         "sub": f"actual {daily.loc[peak, 'actual']:,.0f} (under by {1 - daily.loc[peak, 'forecast'] / daily.loc[peak, 'actual']:.0%})", "kind": "Predicted"},
        {"label": "On-time · today's roster", "value": today.on_time, "fmt": "pct", "sub": f"{int(today.weeks)} of 10 weeks ≥ 98%",
         "status": ui.status_of(today.on_time, 0.98), "kind": "Simulated"},
        {"label": "On-time · optimised roster", "value": rec.on_time, "fmt": "pct", "sub": f"worst week {rec.worst:.2%} · {int(rec.weeks)}/10 ≥ 98%",
         "status": ui.status_of(rec.worst, 0.98), "kind": "Simulated"},
        {"label": "Extra labour cost", "value": rec.cost - today.cost, "fmt": "aed", "sub": f"+{rec.cost / today.cost - 1:.1%} a week", "kind": "Simulated"},
    ], key="p6")

    # ---- forecast chart
    st.subheader("Hourly orders: history, forecast and what arrived")
    h = hist[hist.week >= 0].copy()   # last observed week (= the baseline simulation)
    import pandas as pd
    h["ts"] = pd.to_datetime(h.date) + pd.to_timedelta(h.hour, unit="h")
    nw2 = nw.copy(); nw2["ts"] = pd.to_datetime(nw2.date) + pd.to_timedelta(nw2.hour, unit="h")
    fig = go.Figure()
    fig.add_scatter(x=h.ts, y=h.orders, mode="lines", name="Last week (observed)", line=dict(color=t["muted"], width=1.5),
                    hovertemplate="%{x|%a %d %b %H:00}<br>%{y:,.0f} orders<extra>History</extra>")
    fig.add_scatter(x=nw2.ts, y=nw2.upper, mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=nw2.ts, y=nw2.lower, mode="lines", line=dict(width=0), fill="tonexty", fillcolor="rgba(57,135,229,0.35)" if ui.mode() == "dark" else "rgba(42,120,214,0.25)",
                    name="P10–P90 band", hoverinfo="skip")
    fig.add_scatter(x=nw2.ts, y=nw2.forecast, mode="lines", name=f"Forecast ({best})", line=dict(color=t["series"][0], width=2),
                    hovertemplate="%{x|%a %d %b %H:00}<br>forecast %{y:,.0f}<extra></extra>")
    fig.add_scatter(x=nw2.ts, y=nw2.actual, mode="lines", name="Actual (simulated)", line=dict(color=t["series"][1], width=1.5, dash="dot"),
                    hovertemplate="%{x|%a %d %b %H:00}<br>actual %{y:,.0f}<extra></extra>")
    fig.update_yaxes(title="Orders per hour", rangemode="tozero")
    fig.update_xaxes(tickformat="%a %d %b", nticks=10, tickangle=0)
    fig.add_vline(x=pd.Timestamp("2026-11-09").value / 1e6, line_dash="dot", line_color=t["ink2"], annotation_text="forecast starts",
                  annotation_font_color=t["ink2"], annotation_position="top left")
    ui.show(ui.plot_layout(fig, height=360), key="p6_fc")
    ui.note(f"The model learned the weekly pattern and the sale effect, and puts <b>11.11 as the peak day</b>. Over next week its hourly "
            f"error is {acc['wape']:.1%} (bias {acc['bias']:+.1%}), but it <b>under-forecast 11.11</b> "
            f"({daily.loc[peak, 'forecast']:,.0f} vs {daily.loc[peak, 'actual']:,.0f}): this sale was bigger than the two it learned from. "
            f"The P90 band covered {S['days_inside_upper_band'] * 7:.0f} of 7 days, so plan sale days with extra margin.")

    c1, c2 = st.columns([1, 1.15], gap="large")
    with c1:
        st.subheader("Which forecasting model?")
        b2 = btm.reset_index().sort_values("wape", ascending=False)
        cols = [t["series"][0] if m == best else t["axis"] for m in b2.model]
        fig = go.Figure(go.Bar(x=b2.wape * 100, y=b2.model, orientation="h", marker=dict(color=cols, cornerradius=4),
                               text=[f"{v:.2%}" for v in b2.wape], textposition="outside", textfont=dict(color=t["ink2"]),
                               customdata=b2[["mae", "bias", "daily_wape"]].values,
                               hovertemplate="%{y}<br>WAPE %{x:.2f}%<br>MAE %{customdata[0]:.1f} orders/h<br>bias %{customdata[1]:+.2%}"
                                             "<br>daily WAPE %{customdata[2]:.2%}<extra></extra>"))
        fig.update_xaxes(title="Hourly WAPE (%), mean of 4 test weeks", range=[0, float(b2.wape.max()) * 100 * 1.3])
        ui.show(ui.plot_layout(fig, height=300, legend=False), key="p6_models")
        ui.note(f"Each model predicted each of the last 4 weeks using only earlier weeks. <b>{best}</b> had the lowest error and was "
                "picked automatically. Seasonal naive (copy last week) is the simple benchmark every model should beat.")
    with c2:
        st.subheader("Plans for next week (10 simulated weeks each)")
        order = [i for i in agg.index if i.startswith("Today")] + [i for i in agg.index if i.startswith("Phase 3")] + \
                [i for i in agg.index if i.startswith("Optimised") and "recommended" not in i] + [i for i in agg.index if "recommended" in i]
        a2 = agg.loc[order]
        names = [n.replace(" — recommended", " ★") for n in a2.index]
        fig = go.Figure()
        fig.add_scatter(x=a2.worst * 100, y=names, mode="markers", name="Worst week", marker=dict(symbol="line-ns-open", size=14, color=t["ink2"]),
                        hovertemplate="%{y}<br>worst week %{x:.2f}%<extra></extra>")
        fig.add_scatter(x=a2.on_time * 100, y=names, mode="markers", name="Mean",
                        marker=dict(size=12, color=[ui.STATUS["good"] if v >= 0.98 else ui.STATUS["critical"] for v in a2.worst],
                                    line=dict(width=2, color=t["surface"])),
                        customdata=a2[["cost", "late", "weeks"]].values,
                        hovertemplate="%{y}<br>mean %{x:.2f}% on time<br>AED %{customdata[0]:,.0f} a week<br>%{customdata[1]:,.0f} late orders"
                                      "<br>%{customdata[2]}/10 weeks ≥ 98%<extra></extra>")
        fig.add_vline(x=98, line_dash="dot", line_color=t["ink2"], annotation_text="target 98%", annotation_font_color=t["ink2"], annotation_position="bottom left")
        fig.update_xaxes(title="On-time % next week", range=[30, 101])
        ui.show(ui.plot_layout(fig, height=300), key="p6_plans")
        ui.note(f"With today's roster only {today.on_time:.0%} of next week's orders ship on time — the backlog snowballs from 11.11. "
                f"The optimised roster reaches <b>{rec.on_time:.2%}</b> (worst week {rec.worst:.2%}) for "
                f"<b>+AED {rec.cost - today.cost:,.0f} a week</b> ({rec.pick_shifts - today.pick_shifts:+.0f} picker shifts).")

    # ---- roster
    st.subheader("Recommended pickers per shift and day")
    pk = plan[(plan.role == "pick") & plan.planned]
    pa = plan[(plan.role == "pack") & plan.planned]
    shifts = [s for s in ["E", "A", "M", "B", "N"] if s in pk["shift"].unique()]
    z = [[int(pk[(pk["shift"] == s) & (pk.sim_day == d)].workers.sum()) for d in range(1, 8)] for s in shifts]
    zt = [[int(pk[(pk["shift"] == s) & (pk.sim_day == d)].today.sum()) for d in range(1, 8)] for s in shifts]
    zp = [[int(pa[(pa["shift"] == s) & (pa.sim_day == d)].workers.sum()) for d in range(1, 8)] for s in shifts]
    txt = [[f"{z[i][j]} ({zp[i][j]})" for j in range(7)] for i in range(len(shifts))]
    fig = go.Figure(go.Heatmap(z=z, x=DAYS, y=[SHIFT_LABEL[s] for s in shifts], text=txt, texttemplate="%{text}",
                               textfont=dict(size=13), colorscale=[[i / 6, c] for i, c in enumerate(ui.TOKENS["light"]["seq"])],
                               showscale=False, xgap=2, ygap=2, customdata=zt,
                               hovertemplate="%{y} · %{x}<br>pickers %{z} (today %{customdata})<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    ui.show(ui.plot_layout(fig, height=60 * len(shifts) + 90, legend=False), key="p6_roster")
    tot = [sum(z[i][j] for i in range(len(shifts))) for j in range(7)]
    early = [DAYS[j].split(" (")[0] for j in range(7) if "E" in shifts and z[shifts.index("E")][j] >= 5]
    night = sum(z[shifts.index("N")]) if "N" in shifts else 0
    peak_day = DAYS[int(np.argmax(tot))].split(" (")[0]
    ui.note(f"Numbers are pickers (packers in brackets). "
            + (f"The plan uses <b>04:00 early starts</b> on {', '.join(early)} to clear the overnight orders before the 10:00 truck. " if early else "")
            + f"Most pickers on <b>{peak_day}</b>. Pickers per day: "
            + ", ".join(f"{d.split(' (')[0]} {n}" for d, n in zip(DAYS, tot))
            + (". No night shifts — at +25% pay, early starts are cheaper." if night == 0 else f". {night} night shifts (+25% pay)."))

    with st.expander("How the plan was found (simulation-optimisation loop)", expanded=False):
        st.markdown("A mixed-integer program chooses how many pickers, packers, sorters and stagers start on each shift each day, at lowest cost, so that "
                    "for every truck cut-off the planned capacity covers all orders promised to it (finished 30 min before it leaves for "
                    "pick, 15 min for pack, 5 min for stage) and, in every hour, packers and stagers can keep up with the pickers on duty. "
                    f"Capacity = measured minutes per order ({S['minutes_per_order']['pick']:.2f} pick, "
                    f"{S['minutes_per_order']['pack']:.2f} pack) × a target utilisation. Every plan is then run through the full "
                    "simulation for 10 versions of next week; it passes only if **at least 9 of 10** (and their average) reach 98%. If not, the target utilisation is "
                    "lowered and the plan solved again.")
        show = it.copy()
        st.dataframe(show, hide_index=True, width="stretch", column_config={
            "basis": "Demand used", "target_utilisation": st.column_config.NumberColumn("Target util.", format="percent"),
            "model_cost_aed": st.column_config.NumberColumn("Model cost (AED)", format="%,.0f"),
            "mean_on_time": st.column_config.NumberColumn("Sim on-time (mean)", format="percent"),
            "min_on_time": st.column_config.NumberColumn("Worst week", format="percent"),
            "weeks_ge_98": "Weeks ≥ 98%", "mean_cost_aed": st.column_config.NumberColumn("Sim cost (AED)", format="%,.0f"),
            "passed": "Passed?", "status": "Solver"})
    with st.expander("Limits of this analysis", expanded=False):
        st.markdown("- History before 2 Nov and the sale lifts are **simulated assumptions**, not real sales data.\n"
                    "- Any worker can work any shift template (no contracts, rest rules or overtime caps).\n"
                    "- The optimiser uses an average-rate capacity model; that is why every plan is checked in the full simulation.\n"
                    "- Sort, receive and stow staffing are left at today's levels (stagers are optimised).\n"
                    "- Full method and tables: `reports/FORECAST_AND_STAFFING.md`.")
