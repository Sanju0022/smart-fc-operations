"""Ops checks: Little's Law, Pareto of late orders, Theory of Constraints (all from fc_sim/opscheck.py)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, nav, ui
from fc_sim import opscheck as O


@st.cache_data(show_spinner=False)
def _load() -> dict:
    late = O.late_orders()
    return {"little": O.littles_law(), "causes": O.pareto_causes(late), "trucks": O.pareto_trucks(late), "n_late": len(late),
            "toc": O.constraint_tests(), "next": {s: O.next_constraint(s) for s in ("S00", "S01", "S03")}}


def _pareto(d: pd.DataFrame, labels, height: int, ytitle: str, hover: str):
    """Bars in one unit (% of late orders) plus the running total in the same unit, so there is a single axis."""
    t = ui.tok()
    fig = go.Figure()
    fig.add_bar(x=labels, y=d.share * 100, name="Share of late orders", marker_color=t["series"][0], marker_cornerradius=4,
                customdata=d[["late_orders"]].values, hovertemplate=hover + "<br>%{y:.1f}% of late orders (%{customdata[0]:,})<extra></extra>")
    fig.add_scatter(x=labels, y=d.cum_share * 100, name="Running total", mode="lines+markers", line=dict(color=t["series"][1], width=2),
                    marker=dict(size=8), hovertemplate="Running total %{y:.1f}%<extra></extra>")
    fig.add_hline(y=80, line_dash="dot", line_color=t["ink2"], annotation_text="80%", annotation_font_color=t["ink2"])
    fig.update_yaxes(title=ytitle, range=[0, 105])
    return ui.plot_layout(fig, height=height)


def render():
    r = _load()
    t = ui.tok()
    ui.hero("Ops checks", "Three textbook tools an operations manager would use, run on this fulfillment center.",
            [("Simulated data", "sim"), ("Calculated: fc_sim/opscheck.py", "calc")])

    # ---------------------------------------------------------------- Little's Law
    L = r["little"].set_index("queue")
    tot, pick = L.loc["all_open_orders"], L.loc["pick"]
    st.subheader("1 · Little's Law: do the numbers add up?")
    ui.plain("Little's Law says: <b>items waiting = arrivals per hour × hours each one waits</b>. If a queue count and the waiting times "
             "disagree, something is wrong with the data. It is a data check: it does not prove the model matches a real FC.")
    st.latex(rf"L = \lambda W \;:\; {tot.arrivals_per_h:.1f}\ \text{{orders/h}} \times {tot.avg_time_h:.2f}\ \text{{h}} = "
             rf"{tot.predicted_l:.0f}\ \text{{open orders}}\quad(\text{{counted: }} {tot.measured_l:.0f})")
    show = L.reset_index()
    show["queue"] = show.queue.map({**data.ROLE_LABEL, "all_open_orders": "All open orders"})
    show["gap_pct"] *= 100
    st.dataframe(show[["queue", "arrivals_per_h", "avg_time_h", "predicted_l", "measured_l", "gap_pct"]], hide_index=True, width="stretch",
                 column_config={"queue": "Queue", "arrivals_per_h": st.column_config.NumberColumn("Arrivals per hour (λ)", format="%.1f"),
                                "avg_time_h": st.column_config.NumberColumn("Hours waited (W)", format="%.2f"),
                                "predicted_l": st.column_config.NumberColumn("λ × W", format="%.1f"),
                                "measured_l": st.column_config.NumberColumn("Counted queue (L)", format="%.1f"),
                                "gap_pct": st.column_config.NumberColumn("Gap", format="%.1f%%")})
    ui.note(f"Across the whole FC the gap is <b>{tot.gap_pct:.2%}</b>. The largest single-queue gap is {r['little'].gap_pct.abs().max():.1%}. "
            f"It appears because the queue is counted on the hour, exactly when a new wave of orders is released, not continuously. "
            f"Useful in practice: on average {pick.measured_l:.0f} orders wait for a picker, so <b>halving the pick wait would halve that queue</b>.")

    # ---------------------------------------------------------------- Pareto
    st.subheader("2 · Pareto: which few things cause most late orders?")
    c, tr = r["causes"], r["trucks"]
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("**Longest delay of each late order**")
        short = {"pick_queue": "Queue for<br>a picker", "closed": "FC closed<br>overnight", "sort_queue": "Queue for<br>sorter",
                 "stage_queue": "Queue for<br>stager", "pack_queue": "Queue for<br>packer", "touch": "Hands-on<br>work", "release": "Release<br>wave"}
        ui.show(_pareto(c, c.key.map(short), 340, "% of late orders", "%{x}"), key="oc_cause")
        two = c.head(2)
        ui.note(f"<b>{two.cum_share.iloc[-1]:.0%}</b> of the {r['n_late']:,} late orders lost most of their time in one of two ways: "
                f"{two.cause.iloc[0].lower()} ({two.share.iloc[0]:.0%}) or {two.cause.iloc[1][0].lower() + two.cause.iloc[1][1:]} ({two.share.iloc[1]:.0%}). "
                "This shows where the time went. The scenario tests below show what fixes it.")
    with c2:
        st.markdown("**Late orders by promised truck**")
        d = tr["table"].head(20)
        lab = [pd.Timestamp(x).strftime("%d %b %H:%M") for x in d.key]
        fig = _pareto(d, lab, 340, "% of late orders", "%{x} truck")
        fig.update_xaxes(tickangle=-60)
        ui.show(fig, key="oc_trucks")
        ui.note(f"<b>{tr['trucks_for_80pct']} of {tr['trucks']} trucks</b> hold {tr['share_covered']:.0%} of all late orders, and "
                f"{tr['trucks'] - tr['trucks_with_late']} trucks had none. The problem is a few bad days, not every day.")

    # ---------------------------------------------------------------- TOC
    st.subheader("3 · Theory of Constraints: spend only at the bottleneck")
    bn = data.kpis()["bottleneck"].iloc[0]
    ui.plain("An FC ships only as fast as its slowest step. So: <b>find</b> that step, <b>get more from it</b> for free, "
             "<b>make the rest follow it</b>, only then <b>pay for more</b> of it, and <b>check again</b> for the next slowest step.")
    d = r["toc"].copy()
    d["label"] = d.name
    col = {"Exploit": t["series"][0], "Subordinate": t["series"][3], "Elevate": t["series"][2], "Not the bottleneck": t["muted"]}
    order = d.sort_values(["step", "delta_on_time_pts"], key=lambda x: x.map({k: i for i, k in enumerate(col)}) if x.name == "step" else -x)
    fig = go.Figure()
    for step, color in col.items():
        g = order[order.step == step]
        fig.add_bar(y=g.label, x=g.delta_on_time_pts, name=step, orientation="h", marker_color=color, marker_cornerradius=4,
                    error_x=dict(type="data", array=g.delta_on_time_ci95_pts, color=t["ink2"], thickness=1.2, width=3),
                    customdata=g[["delta_total_cost_aed", "on_time_rate", "avg_dock_to_stock_h"]].values,
                    hovertemplate="%{y}<br>%{x:+.2f} points on time → %{customdata[1]:.2%}<br>Cost %{customdata[0]:+,.0f} AED/week"
                                  "<br>Dock-to-stock %{customdata[2]:.1f} h<extra></extra>")
    fig.update_yaxes(categoryorder="array", categoryarray=order.label.tolist()[::-1])
    fig.update_xaxes(title="Change in on-time dispatch (points; line = 95% confidence interval)")
    ui.show(ui.plot_layout(fig, height=460), key="oc_toc")
    i = r["toc"].set_index("scenario")
    n1, n3 = r["next"]["S01"], r["next"]["S03"]
    ui.note(f"<b>Find:</b> picking, {bn.utilization:.1%} busy. <b>Same money, different place:</b> two extra pickers cost AED "
            f"{i.loc['S03', 'delta_total_cost_aed']:,.0f} a week and add {i.loc['S03', 'delta_on_time_pts']:.1f} points; two extra sorters cost "
            f"AED {i.loc['S19', 'delta_total_cost_aed']:,.0f} and add {i.loc['S19', 'delta_on_time_pts']:.1f}. "
            f"<b>Check again:</b> with one extra picker the busiest team is still {data.ROLE_LABEL[n1[0]]} ({n1[1]:.1%}); with two it is "
            f"{data.ROLE_LABEL[n3[0]]} ({n3[1]:.1%}), on the inbound side, so more pickers would bring little.")
    ui.note(f"Picking 10% faster (S21) has no cost in the model because slotting work was not priced. Moving a receiver to picking looks free too, "
            f"but dock-to-stock rises from {i.loc['S01', 'avg_dock_to_stock_h']:.1f} to {i.loc['S09', 'avg_dock_to_stock_h']:.1f} hours.",
            title="Limits")
    a, b, _ = st.columns([1, 1, 2])
    with a:
        nav.link("scenarios", "All 33 scenarios →")
    with b:
        nav.link("whatif", "Try your own change →")
