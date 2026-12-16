"""Level 1 — How an FC works: an animated map of the 7 outbound steps (+ inbound), every number from the data."""
from __future__ import annotations

import json

import streamlit as st
import streamlit.components.v1 as components

from dashboard import data, nav, ui

PLAIN = {
    "arrive": ("🛒", "Order arrives", "A customer presses <b>Buy</b>. The order gets a promise: which carrier truck it will leave on "
               "(2.5 h later for standard, 1.5 h for express).", "Like a ticket printed at a deli counter.",
               "Orders keep arriving at night, when nobody is working."),
    "release": ("🧾", "Order release", "The warehouse computer (WMS) hands new orders to the floor in a <b>wave</b> every 15 minutes, "
                "most urgent first.", "Like a kitchen printing the next batch of order tickets.", "No people needed — but a wave can contain more work than the floor can handle."),
    "pick": ("🧺", "Pick", "A picker pushes a cart to each shelf location, takes the items and drops the tote on the conveyor.",
             "Like a supermarket shopper with a list — the further the walk, the slower.", "The slowest step here; walking takes most of the time."),
    "pack": ("📦", "Pack", "A packer checks the items (wrong items are sent back to be picked again), boxes, seals and labels the parcel.",
             "Like a gift-wrapping desk with a quality check.", "Errors from picking land here and create rework."),
    "sort": ("🔀", "Sort", "The sorter scans each parcel and sends it down the chute for its carrier truck.",
             "Like a post office sorting letters by city.", "Very fast per parcel; rarely the problem."),
    "stage": ("🛗", "Stage", "A dispatch associate moves the parcel from the chute into its truck's lane, onto a cage or pallet.",
              "Like lining up suitcases at the right gate before boarding.", "If too few people stage, parcels miss the truck even when picked on time."),
    "dispatch": ("🚚", "Dispatch", "Carrier trucks leave at 10:00, 14:00, 18:00 and 21:30. Everything staged goes; anything else waits for the next truck.",
                 "Like a bus that leaves on schedule — it never waits.", "An order not staged by its truck time is late."),
    "receive": ("🚛", "Receive (inbound)", "Supplier trucks are unloaded at 3 dock doors; each carton is checked and damaged ones set aside.",
                "Like checking a grocery delivery before putting it away.", "Damage and late trucks."),
    "stow": ("🏗️", "Stow (inbound)", "Forklifts put good cartons away in the racks so pickers can find them.",
             "Like restocking supermarket shelves.", "Stock not yet stowed can't be picked."),
}
OUT = ["arrive", "release", "pick", "pack", "sort", "stage", "dispatch"]


@st.cache_data(show_spinner=False)
def station_numbers() -> dict:
    k = data.kpis()
    s = k["kpi_summary"].iloc[0]
    lab = k["labor_utilization"]; lab = lab[lab["shift"] == "ALL"].set_index("role")
    stt = k["stage_times"].set_index("stage")
    bn = k["bottleneck"].set_index("stage")
    o = data.table("orders")
    n_days = o.order_date.nunique()
    trucks = data.table("outbound_trucks")
    out = {}
    for r in ["pick", "pack", "sort", "stage", "receive", "stow"]:
        st_ = data.station_status(float(lab.loc[r, "utilization"]), float(stt.loc[r, "avg_wait_min"]))
        hc = data.table("worker_shifts")
        hc = hc[(hc.role == r) & (hc.shift_day == hc.shift_day.min())].groupby("shift").size().to_dict()
        out[r] = {"util": float(lab.loc[r, "utilization"]), "wait": float(stt.loc[r, "avg_wait_min"]), "touch": float(stt.loc[r, "avg_touch_min"]),
                  "queue": float(bn.loc[r, "avg_hourly_queue"]), "peak": int(bn.loc[r, "peak_hourly_queue"]), "status": st_,
                  "per_hour": float(lab.loc[r, "items_per_paid_hour"]), "item": str(lab.loc[r, "item_type"]),
                  "staff": " / ".join(f"{v} on shift {k_}" for k_, v in sorted(hc.items()))}
    rel = float((o.released_min - o.created_min).mean())
    out["arrive"] = {"status": "good", "per_day": len(o) / n_days, "express": float((o.order_priority == "express").mean()),
                     "night": float((o.arrival_shift == "OFF").mean())}
    out["release"] = {"status": "good", "wait": rel}
    cp = k["cutoff_performance"]
    out["dispatch"] = {"status": data.station_status(0) if s.on_time_rate >= data.TARGETS["on_time_rate"] else "critical",
                       "on_time": float(s.on_time_rate), "late": int(s.late_orders), "trucks_day": len(trucks) / max(1, trucks.sim_day.nunique()),
                       "worst_wave": str(cp.loc[cp.on_time_rate.idxmin(), "promised_wave"]), "worst_wave_ot": float(cp.on_time_rate.min())}
    return out


def numbers_text(sid: str, n: dict) -> list[tuple[str, str]]:
    if sid == "arrive":
        return [("Orders per day", f"{n['per_day']:,.0f}"), ("Express share", f"{n['express']:.0%}"), ("Arrive at night (no shift)", f"{n['night']:.0%}")]
    if sid == "release":
        return [("Average wait for the next wave", f"{n['wait']:.1f} min"), ("Wave every", "15 min")]
    if sid == "dispatch":
        return [("On-time dispatch", f"{n['on_time']:.2%}"), ("Late orders (3 weeks)", f"{n['late']:,}"),
                ("Trucks per day", f"{n['trucks_day']:.0f}"), ("Hardest truck", f"{n['worst_wave']} ({n['worst_wave_ot']:.1%} on time)")]
    return [("People", n["staff"]), ("Busy (utilisation)", f"{n['util']:.1%}"), ("Average wait before this step", f"{n['wait']:.0f} min"),
            ("Hands-on time per task", f"{n['touch']:.2f} min"), ("Typical queue", f"{n['queue']:,.0f} (peak {n['peak']:,})"),
            ("Speed", f"{n['per_hour']:,.0f} {n['item']} per paid hour")]


def flow_html(nums: dict, selected: str, dark: bool, motion: bool) -> str:
    st_col = {"good": ui.STATUS["good"], "warning": ui.STATUS["warning"], "critical": ui.STATUS["critical"]}
    nodes = []
    for i, sid in enumerate(OUT):
        e, name, *_ = PLAIN[sid]
        n = nums[sid]
        sub = (f"{n['util']:.0%} busy · {n['wait']:.0f} min wait" if "util" in n else
               f"{n['per_day']:,.0f} orders/day" if sid == "arrive" else f"wave every 15 min" if sid == "release" else f"{n['on_time']:.1%} on time")
        q = n.get("queue", 0)
        nodes.append({"id": sid, "e": e, "name": name, "sub": sub, "col": st_col.get(n["status"], "#888"), "q": q, "status": n["status"]})
    inb = []
    for sid in ["receive", "stow"]:
        e, name, *_ = PLAIN[sid]; n = nums[sid]
        inb.append({"id": sid, "e": e, "name": name.replace(" (inbound)", ""), "sub": f"{n['util']:.0%} busy · {n['wait']:.0f} min wait",
                    "col": st_col.get(n["status"], "#888"), "q": n["queue"], "status": n["status"]})
    t = ui.tok()
    payload = json.dumps({"out": nodes, "inb": inb, "sel": selected, "motion": motion})
    return f"""
<div id="fl"></div>
<style>
 body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:transparent;color:{t['ink']}}}
 #fl{{position:relative}}
 svg{{width:100%;height:auto;display:block}}
 .nm{{font-weight:700;font-size:15px;fill:{t['ink']}}} .sb{{font-size:11.5px;fill:{t['ink2']}}} .lg{{font-size:11px;fill:{t['muted']}}}
 .card{{transition:transform .35s cubic-bezier(.2,.8,.2,1)}}
 .sel rect.box{{stroke-width:3}}
 @keyframes pulse{{0%,100%{{opacity:.25}}50%{{opacity:.75}}}}
 .halo{{animation:pulse 1.6s ease-in-out infinite}}
</style>
<script>
const D = {payload};
const W = 1180, H = 380, NS = "http://www.w3.org/2000/svg";
const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`); document.getElementById("fl").appendChild(svg);
const el = (n, a, p) => {{ const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); (p || svg).appendChild(e); return e; }};
const xs = D.out.map((_, i) => 80 + i * (W - 160) / (D.out.length - 1)), yo = 262, yi = 92;
// conveyor path
el("path", {{d: `M${{xs[0]}} ${{yo}} L${{xs[xs.length-1]}} ${{yo}}`, stroke: "{t['grid']}", "stroke-width": 14, "stroke-linecap": "round", fill: "none"}});
el("path", {{d: `M${{xs[0]}} ${{yo}} L${{xs[xs.length-1]}} ${{yo}}`, stroke: "{t['axis']}", "stroke-width": 2, "stroke-dasharray": "6 8", fill: "none", id: "belt"}});
// inbound: supplier -> receive -> stow -> racks -> pick
const xi = [xs[0], xs[1], xs[2]];
el("path", {{d: `M${{xi[0]}} ${{yi}} L${{xi[2]}} ${{yi}} L${{xs[2]}} ${{yo - 44}}`, stroke: "{t['grid']}", "stroke-width": 8, fill: "none", "stroke-linecap": "round"}});
el("text", {{x: xi[0] - 40, y: yi + 70, class: "lg"}}).textContent = "INBOUND — stock comes in from suppliers";
el("text", {{x: xs[0] - 40, y: yo + 108, class: "lg"}}).textContent = "OUTBOUND — every customer order follows this line, left to right";
el("text", {{x: xs[2] + 10, y: (yi + yo) / 2 + 4, class: "lg"}}).textContent = "↓ racks feed picking";
function node(n, x, y, small) {{
  const g = el("g", {{class: "card" + (n.id === D.sel ? " sel" : ""), transform: `translate(${{x}},${{y}})`}});
  if (n.status !== "good" && D.motion) el("circle", {{r: small ? 40 : 52, fill: n.col, class: "halo"}}, g);
  el("rect", {{class: "box", x: -48, y: -44, width: 96, height: 88, rx: 16, fill: "{t['surface']}", stroke: n.id === D.sel ? "{t['series'][0]}" : n.col, "stroke-width": n.id === D.sel ? 3.5 : 2}}, g);
  el("text", {{y: -4, "text-anchor": "middle", "font-size": small ? 28 : 34}}, g).textContent = n.e;
  el("circle", {{cx: 36, cy: -32, r: 6, fill: n.col}}, g);
  const t1 = el("text", {{y: 62, "text-anchor": "middle", class: "nm"}}, g); t1.textContent = n.name;
  const t2 = el("text", {{y: 78, "text-anchor": "middle", class: "sb"}}, g); t2.textContent = n.sub;
  if (n.q > 3) {{ const k = Math.min(18, Math.round(Math.log2(1 + n.q) * 2)); for (let j = 0; j < k; j++) el("rect", {{x: -46 + (j % 6) * 9, y: -60 - Math.floor(j / 6) * 9, width: 7, height: 7, rx: 1.5, fill: "{t['series'][1]}"}}, g); }}
  return g;
}}
D.out.forEach((n, i) => node(n, xs[i], yo));
D.inb.forEach((n, i) => node(n, [xi[1], xi[2]][i], yi, true));
el("text", {{x: xi[0] - 22, y: yi + 10, "font-size": 34}}).textContent = "🚛";
 el("text", {{x: xi[0], y: yi + 44, "text-anchor": "middle", class: "sb"}}).textContent = "supplier trucks";
// moving parcels (speed reflects the real flow: parcels pile up before the busiest station)
const parcels = [], N = 22, reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
for (let i = 0; i < N; i++) parcels.push({{u: i / N, r: el("rect", {{width: 12, height: 9, rx: 2, fill: "{t['series'][3]}", stroke: "{t['surface']}", "stroke-width": 1.5}})}});
const slow = D.out.map(n => n.status === "critical" ? 0.18 : n.status === "warning" ? 0.5 : 1);
function pos(u) {{ const seg = Math.min(D.out.length - 2, Math.floor(u * (D.out.length - 1))), f = u * (D.out.length - 1) - seg; return [xs[seg] + (xs[seg + 1] - xs[seg]) * f, seg]; }}
let last = performance.now();
function tick(now) {{
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  for (const p of parcels) {{ const [x, seg] = pos(p.u); p.u += dt * 0.045 * slow[seg + 1 < slow.length ? seg + 1 : seg] * (0.85 + 0.3 * Math.sin(p.u * 40));
    if (p.u >= 1) p.u -= 1; p.r.setAttribute("x", x - 6); p.r.setAttribute("y", yo - 4.5); }}
  if (D.motion && !reduce) requestAnimationFrame(tick);
}}
if (D.motion && !reduce) requestAnimationFrame(tick); else tick(performance.now());
</script>"""


def render():
    ui.hero("Level 1 · How a fulfillment center works",
            "Every online order goes through the same 7 steps. Each card below shows what that step is like in this simulated FC.",
            [("Simulated data", "sim"), ("Numbers from the KPI SQL", "calc")])
    ui.plain("Think of the FC as a <b>factory line for parcels</b>. Orders flow left to right. Each step needs people; if one step "
             "is too slow, parcels pile up in front of it (the orange blocks) and trucks leave without them. "
             "Colours: <b style='color:#0ca30c'>green</b> = fine, <b style='color:#c98500'>amber</b> = busy, "
             "<b style='color:#d03b3b'>red</b> = overloaded (same rule on every page).")
    nums = station_numbers()
    order = OUT + ["receive", "stow"]
    sel = st.segmented_control("Open a station", order, format_func=lambda s: f"{PLAIN[s][0]} {PLAIN[s][1].replace(' (inbound)', '')}",
                               default="pick", key="l1_sel")
    sel = sel or "pick"
    g = ui._game(); g["visited"].add(sel)
    components.html(flow_html(nums, sel, ui.mode() == "dark", ui.motion_on()), height=420)
    e, name, what, analogy, risk = PLAIN[sel]
    n = nums[sel]
    c1, c2 = st.columns([1.1, 1], gap="large")
    with c1:
        st.markdown(f"### {e} {name} &nbsp; {ui.status_chip(n['status'])}", unsafe_allow_html=True)
        st.markdown(f"**What happens:** {what}", unsafe_allow_html=True)
        st.markdown(f"**Everyday picture:** {analogy}")
        st.markdown(f"**What can go wrong:** {risk}")
    with c2:
        with st.container(border=True):
            st.markdown("**This FC, 3 simulated weeks**")
            for a, b in numbers_text(sel, n):
                st.markdown(f"- {a}: **{b}**")
    zone = {"stow": "storage", "stage": "ship", "dispatch": "ship", "arrive": "pick", "release": "pick"}.get(sel, sel)
    from dashboard import twin3d
    if twin3d.available() and st.button(f"🧊 See {name.replace(' (inbound)', '')} live in the 3D warehouse", key="l1_3d"):
        k_ = data.kpis()["hourly_backlog"]
        col = f"{'stage' if sel in ('stage', 'dispatch') else sel}_queue"
        t_peak = float(k_.loc[k_[col].idxmax(), "hour_min"]) if col in k_ else float(k_.hour_min.iloc[0] + 9 * 60)
        view = {"receive": "inbound", "stow": "storage", "pick": "pick", "pack": "pick", "sort": "outbound", "stage": "outbound", "dispatch": "outbound",
                "arrive": "overview", "release": "pick"}[sel]
        twin3d.send(t=t_peak, select=zone, view=view, overlay="queue", play=True, speed=1)
        nav.go("control")
    left = [s for s in order if s not in g["visited"]]
    if left:
        st.caption(f"Open {len(left)} more station(s) to finish Level 1: " + ", ".join(PLAIN[s][1] for s in left))
    else:
        if ui.award("L1", "explorer", xp=20) and ui.motion_on():
            st.balloons()
        st.success("Level 1 complete! You know the 7 steps. Next: follow one real order through them.")
        nav.link("learn_order", "Level 2 · Follow one order →")
