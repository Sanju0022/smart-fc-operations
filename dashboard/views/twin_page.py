"""Digital twin: 3D FC replaying the measured 3 weeks hour by hour."""
from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from dashboard import data, ui
from dashboard.twin import build_html
from dashboard.views.common import focus_day


FULL = data.ROOT / "Smart_FC_3D_Dashboard.html"


@st.cache_resource(show_spinner=False)
def _full_html(mtime: float) -> str:
    return FULL.read_text(encoding="utf-8")


def render():
    ui.hero("Digital twin (3D)",
            "Walk through the simulated FC. The full twin replays every task of the 3 weeks (every picker, tote, forklift and truck); "
            "the light twin shows hour-by-hour snapshots for slower devices.",
            [("Simulated data", "sim"), ("Built from the same database and KPI SQL", "calc")])
    ui.plain("This is a <b>video game version of the warehouse</b>, driven by the simulation log — nothing moves unless the data says it did. "
             "Press ▶ to play, choose a speed (0.5×–4× presets or faster), click any station or person to inspect it, and use the "
             "<b>Overlay</b> menu to colour the floor by utilisation, capacity, queues, backlog or dispatch risk. 🧪 Lab runs two rosters side by side.")
    mode = st.segmented_control("Twin", ["full", "light"], default="full", key="twin_mode",
                                format_func={"full": "🧊 Full 3D twin (task-by-task)", "light": "🪶 Light twin (hourly)"}.get) or "full"
    if mode == "full":
        if not FULL.exists():
            st.warning("Smart_FC_3D_Dashboard.html not found — run `python build_3d_dashboard.py`.")
        else:
            h = st.slider("Viewer height (px)", 560, 1100, 780, 20, key="twin_h")
            from dashboard import twin3d
            if twin3d.available():
                twin3d.twin3d(height=h, key="twin_page_3d")      # served as a component: cached by the browser, not re-sent each rerun
            else:
                components.html(_full_html(FULL.stat().st_mtime), height=h, scrolling=False)
            from dashboard import nav
            nav.link("control", "Want the 3D and the charts linked? Open the 3D Control Room →", icon=":material/3d_rotation:")
            st.download_button("⬇ Download the standalone 3D dashboard (works offline, opens full screen)", FULL.read_bytes(),
                               "Smart_FC_3D_Dashboard.html", "text/html")
            st.caption("Keyboard: Space play/pause · ←/→ one hour · 1–6 camera views · L lab · A charts · O overlay. "
                       "If 3D is not available on this device the twin switches to a 2D floor plan automatically.")
        return
    p = data.twin_payload()
    hours = [h["ts"] for h in p["hours"]]

    c1, c2, c3 = st.columns([2, 1, 1])
    f = focus_day()
    default = 0 if f == "All week" else next((i for i, ts in enumerate(hours) if ts.startswith(f) and ts.endswith("06:00:00")), 0)
    with c1:
        start = st.select_slider("Start at", options=list(range(len(hours))), value=default,
                                 format_func=lambda i: data.ts_label(hours[i]), key=f"twin_start_{f}",
                                 help="Set by the Focus day in the sidebar; drag to pick any hour.")
    with c2:
        cam = st.selectbox("Camera", ["overview", "inbound", "outbound", "top"], format_func=str.capitalize)
    with c3:
        auto = st.toggle("Auto-play", value=False, disabled=not ui.motion_on(),
                         help="Off when animations are switched off.")
    height = 620
    html = build_html(p, ui.mode(), ui.motion_on(), height=height, start_hour=start,
                      autoplay=auto, cam=cam)
    components.html(html, height=height + 4, scrolling=False)
    st.caption("Drag to rotate · right-drag or Shift+drag to pan · scroll or pinch to zoom · click a station for details · "
               "Space = play/pause, ←/→ = step one hour. Shows a 2D view automatically if WebGL is unavailable.")

    with st.expander("How to read the twin", expanded=True):
        st.markdown(
            "- **Platform colour** = the station's utilisation over the 3 weeks (blue < 75% spare · green 75–90% · amber 90–97% · red > 97%).\n"
            "- **Orange boxes** = tasks waiting at that station at that hour (1 box = 10 tasks). At the outbound dock they are orders sorted and waiting for the next truck.\n"
            "- **Figures** = workers on shift at that hour (from the shift table). They move only while work is waiting.\n"
            "- **Storage racks** fill as cartons are stowed through the 3 weeks. **Trucks** at the inbound dock are supplier trucks being unloaded; "
            "a truck at the outbound dock means a carrier left within the last hour.")
    sat = max(range(len(hours)), key=lambda i: p["hours"][i]["open"])
    o = data.table("orders")
    lw = o[o.on_time == 0].groupby("promised_cutoff_ts").size().sort_values(ascending=False)
    wt_label, wt_late = (data.ts_label(lw.index[0]) + " truck", int(lw.iloc[0])) if len(lw) else ("none", 0)
    ui.note(f"Watch the pick station: its pile grows every evening after 22:00 (no night shift) and peaks at "
            f"<b>{p['hours'][sat]['open']:,} open orders on {data.ts_label(hours[sat])}</b>. Other stations empty quickly. "
            f"The worst departure is <b>{wt_label}</b> ({wt_late:,} orders promised to it left late). "
            "Set Focus day to that day and press play to watch it happen.")
