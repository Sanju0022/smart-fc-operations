"""Level 5 — Beat the benchmark: the simulated FC vs industry best-in-class (WERC DC Measures)."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, nav, ui

FMT = {"pct": lambda v: f"{v:.2%}", "h": lambda v: f"{v:.2f} h", "dec1": lambda v: f"{v:.1f}"}


def closing_note(bid: str, sc, runs) -> str:
    same = ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S11", "S19", "S20", "S21"]
    sc2 = sc.loc[[s for s in same if s in sc.index]]
    if bid == "on_time":
        b = sc2.on_time_rate.idxmax()
        z = sc2[(sc2.headcount_week == sc.loc["S00", "headcount_week"]) & (sc2.index != "S21") & (sc2.avg_dock_to_stock_h < 3.1)].on_time_rate
        zero = f" With no extra people, **{sc.loc[z.idxmax(), 'name']}** averages {z.max():.2%}." if len(z) else ""
        return (f"Tested: **{sc.loc[b, 'name']}** averages {sc.loc[b, 'on_time_rate']:.2%} over {int(sc.loc[b, 'replications'])} × 3 simulated weeks "
                f"({sc.loc[b, 'delta_cost_aed']:+,.0f} AED/week).{zero}")
    if bid == "pick_accuracy" and "S11" in set(runs.scenario):
        a = runs[runs.scenario == "S11"].pick_accuracy.mean()
        return f"Tested: halving wrong picks (scenario S11) gives {a:.2%} — still short of 99.7%; needs scan-to-verify or pick-to-light (not modelled)."
    if bid in ("internal_cycle", "ready_cycle"):
        return "Most of the time is queueing for pickers and waiting for one of only 4 trucks a day; more pick capacity and more carrier departures shorten it."
    if bid == "lines_per_hour":
        return "Our model is fully manual (walk-and-pick carts). Best-in-class sites use batch/zone picking and automation; try 'Picking 10% faster' (S21)."
    if bid == "receipts_damage_free":
        return "Damage is a fixed model assumption (2% of cartons); improving it needs supplier packaging standards, not floor staffing."
    if bid == "dock_to_stock":
        return "Already better than best-in-class: inbound has spare receivers and forklifts."
    return ""


def render():
    ui.hero("Level 5 · Beat the benchmark", "How does this FC compare with the best warehouses in the industry?",
            [("Simulated FC", "sim"), ("Benchmarks: WERC DC Measures (public summaries)", "calc")])
    ui.plain("Industry groups survey hundreds of warehouses every year. <b>Best-in-class</b> means the top 20% of them. "
             "Here the simulated FC is compared with those values. They are a <b>reference, not an exact target</b>: the surveyed sites "
             "are mostly general distribution centres, and some metrics are defined slightly differently (noted under each card).")
    b = data.benchmark_table()
    sc = data.scenario_summary().set_index("scenario")
    runs = data.scenario_runs()
    meets = int((b.status == "good").sum())
    st.markdown(f"#### Scorecard: meets best-in-class on **{meets} of {len(b)}** measures")
    t = ui.tok()
    cols = st.columns(2, gap="medium")
    for i, r in enumerate(b.itertuples()):
        with cols[i % 2], st.container(border=True):
            f = FMT[r.fmt]
            st.markdown(f"**{r.metric}** &nbsp; {ui.status_chip(r.status, 'Meets best-in-class' if r.status == 'good' else None)}", unsafe_allow_html=True)
            st.caption(r.plain)
            a, c = st.columns(2)
            a.metric("This FC", f(r.our_value))
            c.metric(f"Best-in-class ({r.year})", ("≥ " if r.higher else "< ") + f(r.value))
            # bullet bar: ours vs benchmark on the same axis
            lo = min(r.our_value, r.value); hi = max(r.our_value, r.value)
            pad = (hi - lo) * 0.6 + (0.002 if r.fmt == "pct" else 0.3)
            fig = go.Figure()
            fig.add_bar(x=[r.our_value], y=[""], orientation="h", marker_color=ui.STATUS.get(r.status, t["series"][0]), width=0.45,
                        hovertemplate=f"This FC: {f(r.our_value)}<extra></extra>")
            fig.add_vline(x=r.value, line_width=3, line_color=t["ink"], annotation_text="best-in-class", annotation_font_color=t["ink2"],
                          annotation_position="top")
            fig.update_xaxes(range=[max(0, lo - pad), hi + pad], tickformat=".1%" if r.fmt == "pct" else None)
            ui.plot_layout(fig, height=110, legend=False); fig.update_layout(margin=dict(l=4, r=4, t=24, b=4))
            ui.show(fig, key=f"bm_{r.id}")
            st.markdown(f"<small>{closing_note(r.id, sc, runs)}</small>", unsafe_allow_html=True)
            st.markdown(f"<small style='color:{t['muted']}'>{r.note} Source: <a href='{r.source_url}' target='_blank'>{r.source_title}</a></small>",
                        unsafe_allow_html=True)
    ui.note("Best-in-class values come from public summaries of the WERC DC Measures reports (2025 and 2026). This FC's values are calculated "
            "from the simulated baseline with the same SQL as every other page. A simulated FC is compared with real survey data only to show "
            "<b>where the gaps would be</b>; it is not a claim about any real operation.", title="How to read this")
    ui.award("L5", "analyst", xp=20)
    nav.link("academy", "← Back to the Academy map")
