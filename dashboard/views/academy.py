"""FC Academy — the start page: a game-style map that teaches how a fulfillment center works, step by step."""
from __future__ import annotations

import streamlit as st

from dashboard import data, nav, ui

KEYS = {"L1": "learn_flow", "L2": "learn_order", "L3": "learn_bottleneck", "L4": "mission", "L5": "benchmarks"}
ICONS = {"L1": "🏭", "L2": "📦", "L3": "🔎", "L4": "🎯", "L5": "🏆"}


def render():
    k = data.kpis()
    s = k["kpi_summary"].iloc[0]
    bn = k["bottleneck"].iloc[0]
    n_days = len(k["daily_service"])
    ui.hero("🎮 FC Academy — learn how a warehouse ships your order",
            "Five short levels. No warehouse knowledge needed. Everything you see is computed from a simulated fulfillment center "
            f"that handled {int(s.orders):,} orders in {n_days} days.",
            [("Simulated data — not a real company", "sim"), ("Every number traceable to SQL / simulation", "calc")])

    c1, c2, c3 = st.columns(3)
    c1.metric("Orders shipped on the promised truck", f"{s.on_time_rate:.1%}", f"best-in-class ≥ 99.5%", delta_color="off", delta_arrow="off")
    c2.metric("Slowest step (the bottleneck)", data.ROLE_LABEL[bn.stage], f"busy {bn.utilization:.0%} of every shift", delta_color="off", delta_arrow="off")
    c3.metric("Average wait for that step", f"{bn.avg_wait_min / 60:.1f} h", "the rest of the order's journey takes minutes", delta_color="off", delta_arrow="off")
    ui.plain("A fulfillment center (FC) is a warehouse that turns online orders into parcels on trucks. "
             "In this game you will <b>see the steps</b>, <b>follow an order</b>, <b>find what slows it down</b>, "
             "<b>fix it yourself</b> in a live simulation, and <b>compare</b> the result with the best warehouses in the industry.",
             title="The 20-second version")

    g = ui._game()
    st.subheader("Your levels")
    cols = st.columns(5)
    for c, (lid, name, desc, xp) in zip(cols, ui.LEVELS):
        done = lid in g["levels"]
        with c, st.container(border=True):
            st.markdown(f"<div style='font-size:2rem;line-height:1'>{ICONS[lid]}</div>", unsafe_allow_html=True)
            st.markdown(f"**{lid[1]} · {name}**")
            st.caption(desc)
            st.caption(("✅ Done" if done else f"＋{xp} XP"))
            nav.link(KEYS[lid], "Play again" if done else "Start →")
    with st.container(border=True):
        g1, g2 = st.columns([3, 1])
        with g1:
            st.markdown("**🎮 Bonus: FC Manager, the 3D game** — five weeks, five problems (a normal week, flu season, peak hiring, a jamming sorter, "
                        "a White Friday sale). Set the team and the breaks, simulate the week in seconds, win stars for service, budget and safety, "
                        "and compare your plan with the coach's — then watch both side by side in 3D.")
        with g2:
            nav.link("control", "Play in the 3D Control Room →")
            st.caption("Or open Smart_FC_3D_Dashboard.html and press 🎮 Play.")
    st.subheader("Badges")
    bc = st.columns(len(ui.BADGES))
    for c, (bid, (e, n, d)) in zip(bc, ui.BADGES.items()):
        got = bid in g["badges"]
        c.markdown(f"<div style='text-align:center;opacity:{1 if got else .35}'><div style='font-size:1.8rem'>{e}</div>"
                   f"<div style='font-weight:700;font-size:.85rem'>{n}</div><div style='font-size:.72rem'>{d}</div></div>", unsafe_allow_html=True)

    st.subheader("Already know warehouses? Jump straight in")
    j = st.columns(4)
    with j[0]:
        nav.link("overview", "📊 Executive command center")
    with j[1]:
        nav.link("control", "🧊 3D Control Room (3D ⇄ charts)")
    with j[2]:
        nav.link("eda", "🔬 EDA report")
    with j[3]:
        nav.link("optimiser", "🧮 Optimiser")
    st.caption("Progress and badges are kept for this browser session only. Independent portfolio project inspired by how fulfillment centers "
               "work; it uses no company's internal data, systems or performance figures.")
