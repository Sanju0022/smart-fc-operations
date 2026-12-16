"""Quality & inbound: error rates, rework, supplier trucks, dock-to-stock."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui


def render():
    k = data.kpis()
    T = data.TARGETS
    t = ui.tok()
    q = k["quality"].iloc[0]
    ib = k["inbound_daily"]
    ui.hero("Quality & inbound", "How often work is redone, and how fast supplier stock reaches the shelves.",
            [("Simulated data", "sim"), ("sql/09, 10", "calc")])
    ui.kpi_cards([
        {"label": "Pick accuracy", "value": q.pick_accuracy, "fmt": "pct", "sub": f"{int(q.pick_errors):,} wrong picks",
         "status": ui.status_of(q.pick_accuracy, T["pick_accuracy"])},
        {"label": "Pack first-pass yield", "value": q.pack_first_pass_yield, "fmt": "pct", "sub": f"{int(q.pack_defects):,} repacks",
         "status": ui.status_of(q.pack_first_pass_yield, T["pack_first_pass_yield"])},
        {"label": "Perfect orders", "value": q.perfect_order_rate, "fmt": "pct", "sub": "no pick error, no repack"},
        {"label": "Rework time", "value": q.rework_minutes / 60, "fmt": "dec1", "sub": f"hours · {q.rework_share:.2%} of outbound work"},
        {"label": "Carton damage", "value": q.carton_damage_rate, "fmt": "pct", "sub": f"{int(q.damaged_cartons):,} of {int(q.cartons):,} cartons",
         "status": ui.status_of(q.carton_damage_rate, T["carton_damage_rate"], higher_is_better=False)},
    ], key="ql")
    sc = data.scenario_summary().set_index("scenario")
    cut = -sc.loc["S11", "delta_late_orders"] / sc.loc["S00", "late_orders"]
    ui.note("Errors cost little labour in total, but every wrong pick sends the order back into the <b>pick queue</b> — "
            "the busiest queue in the building — so each error adds hours of delay. In Scenarios, halving wrong picks "
            f"cuts late orders by <b>{cut:.0%}</b> on its own (average of 10 runs × 3 weeks).")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Dock-to-stock by arrival day")
        fig = go.Figure()
        x = [data.day_label(dd) for dd in ib.arrival_date]
        fig.add_scatter(x=x, y=ib.avg_dock_to_stock_h, name="Average", mode="lines+markers",
                        line=dict(width=2, color=t["series"][0]), marker=dict(size=8),
                        hovertemplate="%{x}: avg %{y:.2f} h<extra></extra>")
        fig.add_scatter(x=x, y=ib.p90_dock_to_stock_h, name="P90", mode="lines+markers",
                        line=dict(width=2, color=t["series"][1]), marker=dict(size=8),
                        hovertemplate="%{x}: P90 %{y:.2f} h<extra></extra>")
        fig.update_layout(hovermode="x unified")
        fig.update_yaxes(title="Hours from truck arrival to stowed", rangemode="tozero")
        ui.show(ui.plot_layout(fig, height=320), key="ql_d2s")
        ui.note(f"Stock reaches the shelves in about {ib.avg_dock_to_stock_h.mean():.1f} h on average "
                f"(P90 up to {ib.p90_dock_to_stock_h.max():.1f} h). Dock doors are never the constraint: "
                f"maximum dock wait over the 3 weeks = {ib.max_dock_wait_min.max():.0f} min.")
    with c2:
        st.subheader("Damaged cartons by day")
        rate = ib.damaged_cartons / ib.cartons
        cols = [ui.STATUS["critical"] if r > T["carton_damage_rate"] else ui.STATUS["good"] for r in rate]
        fig = go.Figure(go.Bar(x=x, y=rate * 100, marker_color=cols, marker_cornerradius=4,
                               customdata=ib[["damaged_cartons", "cartons"]].values,
                               hovertemplate="%{x}: %{y:.2f}%<br>%{customdata[0]} of %{customdata[1]:,} cartons<extra></extra>"))
        fig.add_hline(y=T["carton_damage_rate"] * 100, line_dash="dot", line_color=t["ink2"],
                      annotation_text=f"target ≤ {T['carton_damage_rate']:.0%}", annotation_font_color=t["ink2"])
        fig.update_yaxes(title="Damaged %", rangemode="tozero")
        ui.show(ui.plot_layout(fig, height=320, legend=False), key="ql_dmg")
        n_over = int((rate > T["carton_damage_rate"]).sum())
        ui.note(f"Damage is above the {T['carton_damage_rate']:.0%} target on <b>{n_over} of {len(rate)} days</b>. Damaged cartons are "
                "set aside at receiving and never stowed — in this model it is a supplier/packaging issue, not an FC labour issue.")
    st.subheader("Inbound trucks by day")
    st.dataframe(ib.assign(arrival_date=ib.arrival_date.map(data.day_label)), hide_index=True, width="stretch", column_config={
        "arrival_date": "Day", "trucks": "Trucks", "cartons": "Cartons", "damaged_cartons": "Damaged",
        "avg_dock_wait_min": st.column_config.NumberColumn("Avg dock wait (min)", format="%.1f"),
        "max_dock_wait_min": st.column_config.NumberColumn("Max dock wait (min)", format="%.1f"),
        "avg_unload_min": st.column_config.NumberColumn("Avg unload (min)", format="%.1f"),
        "avg_dock_to_stock_h": st.column_config.NumberColumn("Avg dock-to-stock (h)", format="%.2f"),
        "p90_dock_to_stock_h": st.column_config.NumberColumn("P90 dock-to-stock (h)", format="%.2f")})
