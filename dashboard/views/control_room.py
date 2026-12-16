"""3D Control Room: the full 3D twin and Streamlit talking to each other.

Click anything in 3D -> the panel on the right drills into that station / person / truck at that minute.
Use the Streamlit controls or click the backlog timeline -> the 3D clock, camera and overlay follow.
"""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, twin3d, ui
from dashboard.twin3d import OVERLAYS, SPEEDS, VIEWS, ZONE_ROLE, send

ROLE_TXT = {"receive": "Receive", "stow": "Stow", "pick": "Pick", "pack": "Pack", "sort": "Sort", "stage": "Stage & dispatch"}
ZONE_VIEW = {"receive": "inbound", "stow": "storage", "storage": "storage", "pick": "pick", "pack": "pick", "sort": "outbound", "ship": "outbound"}


@st.cache_data(show_spinner=False)
def stage_hourly() -> pd.DataFrame:
    """Tasks finished per hour per station (whole run) — the throughput line in the drill-down."""
    with data._ro(data.DB) as con:
        t = pd.read_sql("select stage, cast(end_min / 60 as integer) h, count(*) n, avg(duration_min) touch "
                        "from tasks group by stage, h", con)
    return t


@st.cache_data(show_spinner=False)
def touch_min() -> dict:
    s = data.kpis()["stage_times"].set_index("stage")
    return s.avg_touch_min.to_dict()


@st.cache_data(show_spinner=False)
def jumps() -> dict:
    k = data.kpis()
    hb = k["hourly_backlog"]
    out = {}
    pk = hb.loc[hb.open_orders.idxmax()]
    out["Peak backlog"] = (float(pk.hour_min), "pick", "pick", "queue")
    tr = data.table("outbound_trucks", measured_only=False)
    o = data.table("orders")
    late = o[o.on_time == 0].groupby("promised_cutoff_min").size()
    if len(late):
        c = float(late.idxmax())
        out["Worst truck (40 min before)"] = (c - 40, "ship", "outbound", "risk")
    m = data.run_meta()
    t0 = float(hb.hour_min.iloc[0])
    out["Monday 05:58 shift change"] = (t0 + 358, "pick", "overview", "util")
    out["Quiet Sunday afternoon"] = (t0 + 6 * 1440 + 15 * 60, "pack", "pick", "util")
    return out


def ts_of(t: float) -> pd.Timestamp:
    return pd.Timestamp(data.run_meta()["start_date"]) + pd.Timedelta(minutes=float(t))


def clear_time(role: str, q: float, on: float) -> float:
    tm = touch_min().get(role, 1.0)
    return np.inf if on <= 0 and q > 0 else (q * tm / on if on else 0.0)


def station_panel(role: str, ev: dict):
    t = ui.tok()
    stt = ev.get("state") or {}
    q, on, busy, rate = (stt.get(k, {}).get(role, 0) for k in ("q", "on", "busy", "rate"))
    clr = clear_time(role, q, on)
    util_now = busy / on if on else 0.0
    lvl = data.station_status(util_now if on else 0.0, None if clr == np.inf else clr)
    if clr == np.inf:
        lvl = "critical"
    when = ts_of(ev["t"])
    st.markdown(f"### {ROLE_TXT[role]} &nbsp; {ui.status_chip(lvl)}", unsafe_allow_html=True)
    st.caption(f"{when:%a %d %b · %H:%M} — live from the 3D task log")
    c = st.columns(2)
    c[0].metric("Waiting now", f"{q:,}")
    c[1].metric("Busy / on shift", f"{busy} / {on}")
    c = st.columns(2)
    c[0].metric("Finished last hour", f"{rate:,}")
    c[1].metric("Time to clear queue", "nobody on shift" if clr == np.inf else (f"{clr:.0f} min" if clr < 120 else f"{clr / 60:.1f} h"))
    if clr == np.inf:
        msg = f"{q:,} tasks are waiting but nobody is on shift — they will wait for the next shift."
    elif q == 0:
        msg = "Nothing is waiting: this step keeps up with the work arriving."
    else:
        msg = (f"{q:,} tasks wait for {on} people who are {util_now:.0%} busy. At about {touch_min().get(role, 1):.2f} min per task "
               f"that is <b>{clr:.0f} minutes</b> of work already queued.")
    ui.plain(msg, title="What you are looking at")

    # this station's day: queue and throughput by hour, with the 3D clock marked
    hb = data.kpis()["hourly_backlog"].copy()
    day0 = np.floor(ev["t"] / 1440) * 1440
    d = hb[(hb.hour_min >= day0) & (hb.hour_min < day0 + 1440)]
    sh = stage_hourly()
    thr = sh[sh.stage == role].set_index("h").n
    col = f"{role}_queue" if f"{role}_queue" in d else None
    fig = go.Figure()
    if col:
        fig.add_bar(x=pd.to_datetime(d.hour_ts), y=d[col], name="Waiting (start of hour)", marker_color=t["series"][1], marker_cornerradius=3,
                    hovertemplate="%{x|%H:00}: %{y:,} waiting<extra></extra>")
    hrs = (d.hour_min // 60).astype(int)
    fig.add_scatter(x=pd.to_datetime(d.hour_ts), y=thr.reindex(hrs).fillna(0).to_numpy(), name="Finished in the hour", mode="lines+markers",
                    line=dict(color=t["series"][0], width=2), hovertemplate="%{x|%H:00}: %{y:,} finished<extra></extra>")
    fig.add_vline(x=when, line_color=t["ink"], line_dash="dot")
    st.markdown(f"**{ROLE_TXT[role]} on {when:%a %d %b}, hour by hour**")
    ui.show(ui.plot_layout(fig, height=250), key=f"cr_day_{role}")


def truck_panel(ev: dict):
    stt = ev.get("state") or {}
    nx = stt.get("next_truck")
    st.markdown(f"### Carrier trucks &nbsp; {ui.status_chip('critical' if nx and nx.get('missed') else 'good')}", unsafe_allow_html=True)
    st.caption(f"{ts_of(ev['t']):%a %d %b · %H:%M}")
    if nx:
        c = st.columns(2)
        c[0].metric("Next truck", f"{ts_of(nx['t']):%H:%M}")
        c[1].metric("Promised to it", f"{nx['promised']:,}")
        c = st.columns(2)
        c[0].metric("Will miss it", f"{nx['missed']:,}")
        c[1].metric("In truck lanes now", f"{stt.get('staged', 0):,}")
        ui.plain("A carrier truck never waits. Every parcel staged in its lane by the cut-off goes; the rest wait for the next truck "
                 "and count as late. 'Will miss it' is read from what really happened in the simulation.")
        if st.button("⏩ Jump the 3D to 40 min before this truck", key="cr_tr_jump"):
            send(t=nx["t"] - 40, view="outbound", overlay="risk", play=True, speed=1)
            st.rerun()


def overview_panel(ev: dict | None):
    stt = (ev or {}).get("state")
    st.markdown("### Click anything in the 3D view")
    st.caption("A station, a person, a forklift, a truck — this panel drills into it at that minute. Pause or drag the timeline and the numbers follow.")
    if not stt:
        st.info("The 3D twin is loading (about 5–20 s the first time; the browser caches it afterwards).")
        return
    rows = []
    for r in ["receive", "stow", "pick", "pack", "sort", "stage"]:
        q, on, busy = stt["q"][r], stt["on"][r], stt["busy"][r]
        clr = clear_time(r, q, on)
        lvl = "critical" if clr == np.inf else data.station_status(busy / on if on else 0, clr)
        rows.append({"Station": ROLE_TXT[r], "Status": ui.STATUS_ICON[lvl] + " " + ui.STATUS_WORD[lvl], "Waiting": q, "Busy / on shift": f"{busy} / {on}",
                     "Clear in (min)": None if clr == np.inf else round(clr)})
    st.caption(f"Whole floor at {ts_of(ev['t']):%a %d %b · %H:%M}")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    c = st.columns(2)
    c[0].metric("Open orders", f"{stt['open']:,}")
    c[1].metric("Late right now", f"{stt['late_open']:,}")


def render():
    ui.hero("3D Control Room", "The full 3D twin and this dashboard work together: click in 3D to drill down here; use the controls, buttons or "
            "the timeline here to steer the 3D.", [("Simulated data · exact task log", "sim"), ("Two-way: 3D ⇄ Streamlit", "calc")])
    if not twin3d.available():
        st.warning("Run `python build_3d_dashboard.py` to create the 3D component.")
        return
    ui.plain("Think of this as the FC's <b>control tower</b>. The 3D view on the left is the warehouse, replaying every task of the 3 weeks. "
             "Click the pick area, a packer or a truck and the panel on the right explains what is happening there at that minute. "
             "Press a <b>jump</b> button to fly to an interesting moment, or click the backlog chart below to send the 3D clock there.")

    # ---- controls that drive the 3D (first take over anything another page or a jump button already sent to the 3D)
    sync = st.session_state.pop("_twin_sync", None)
    if sync:
        for k, key, allowed in (("overlay", "cr_ov", OVERLAYS), ("view", "cr_view", VIEWS), ("speed", "cr_speed", SPEEDS)):
            if k in sync and sync[k] in allowed:
                st.session_state[key] = sync[k]
        st.session_state["_cr_last"] = {**st.session_state.get("_cr_last", {}), **sync}
    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1, 1.6])
    with c1:
        ov = st.selectbox("Heat-map overlay", list(OVERLAYS), format_func=OVERLAYS.get, key="cr_ov")
    with c2:
        vw = st.selectbox("Camera", list(VIEWS), format_func=VIEWS.get, key="cr_view")
    with c3:
        sp = st.selectbox("Speed", list(SPEEDS), format_func=SPEEDS.get, key="cr_speed")
    with c4:
        st.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        play = b1.button("▶ Play", width="stretch", key="cr_play")
        pause = b2.button("❚❚ Pause", width="stretch", key="cr_pause")
    last = st.session_state.get("_cr_last", {})
    changed = {k: v for k, v in (("overlay", ov), ("view", vw), ("speed", sp)) if last.get(k) != v}
    if changed or play or pause:
        cmd = dict(changed)
        if play:
            cmd["play"] = True
        if pause:
            cmd["play"] = False
        if "_cr_last" in st.session_state or play or pause:      # first render: let the 3D keep its own defaults
            send(_sync=False, **cmd)
        st.session_state["_cr_last"] = {"overlay": ov, "view": vw, "speed": sp}
    jc = st.columns(len(jumps()))
    for col, (lab, (t, zone, view, overlay)) in zip(jc, jumps().items()):
        if col.button(f"⏩ {lab}", width="stretch", key=f"cr_j_{lab}"):
            send(t=t, select=zone, view=view, overlay=overlay, play=False)
            st.rerun()

    left, right = st.columns([2.15, 1], gap="medium")
    with left:
        ev = twin3d.twin3d(height=740, compact=True)
    if ev and ev.get("n") != st.session_state.get("_cr_seen"):
        st.session_state["_cr_seen"] = ev.get("n")
        st.session_state["_cr_ev"] = ev
    cur = st.session_state.get("_cr_ev")
    with right:
        sel = cur if cur and cur.get("event") == "select" else None
        if sel and sel.get("id") in ZONE_ROLE and sel.get("kind") in ("zone", "worker", "forklift") and sel.get("state"):
            if sel.get("kind") == "worker" and sel.get("worker"):
                st.caption(f"👷 You clicked associate **{sel['worker']}** — showing their station.")
            if sel.get("kind") == "zone" and sel.get("id") == "ship":
                truck_panel(sel)
            else:
                station_panel(ZONE_ROLE[sel["id"]], sel)
        elif sel and sel.get("kind") == "outTruck":
            truck_panel(sel)
        elif sel and sel.get("kind") == "inTruck":
            station_panel("receive", sel)
        else:
            overview_panel(cur)
        if cur:
            if st.button("🔎 See every order at risk at this minute", width="stretch", key="cr_to_backlog"):
                st.session_state["backlog_t"] = float(np.floor(cur["t"] / 60) * 60)
                from dashboard import nav
                nav.go("backlog")

    # ---- timeline: click to steer the 3D clock
    t_ = ui.tok()
    hb = data.kpis()["hourly_backlog"]
    st.markdown("**Backlog over the 3 weeks — click any point to send the 3D clock there**")
    fig = go.Figure()
    fig.add_scatter(x=pd.to_datetime(hb.hour_ts), y=hb.open_orders, mode="lines+markers", marker=dict(size=6, color=t_["series"][0]),
                    line=dict(width=1.5, color=t_["series"][0]), name="Open orders", customdata=hb.hour_min,
                    hovertemplate="%{x|%a %d %b %H:00}: %{y:,} open — click to go there<extra></extra>")
    if cur:
        fig.add_vline(x=ts_of(cur["t"]), line_color=t_["ink"], line_dash="dot")
    ev2 = ui.show(ui.plot_layout(fig, height=230, legend=False), key="cr_timeline", on_select="rerun", selection_mode="points")
    try:
        pts = ev2["selection"]["points"]
    except (TypeError, KeyError):
        pts = []
    if pts:
        cd = pts[0].get("customdata")
        tm = float(cd[0] if isinstance(cd, (list, tuple)) else cd) if cd is not None else float(hb.hour_min.iloc[int(pts[0].get("point_index", 0))])
        if st.session_state.get("_cr_tl") != tm:
            st.session_state["_cr_tl"] = tm
            send(t=tm, play=False)
            st.toast(f"3D clock → {ts_of(tm):%a %d %b %H:%M}")
            st.rerun()
    st.caption("Everything moving in 3D is read from the simulation's task log (simulated data). Two-way link: Streamlit custom component "
               "(dashboard/twin3d.py).")
