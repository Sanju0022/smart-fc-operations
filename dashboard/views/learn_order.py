"""Level 2 — Follow one order from click to truck (a real order from the simulated task log)."""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import streamlit as st

from dashboard import data, nav, ui

STAGE_TXT = {"pick": ("🧺", "Picked"), "pack": ("📦", "Packed"), "sort": ("🔀", "Sorted"), "stage": ("🛗", "Staged in the truck lane")}
KINDS = {"express": "⚡ An express order", "typical": "🙂 A typical order", "late": "😟 An order that missed its truck"}


def dur(m: float) -> str:
    m = float(m)
    if m < 1:
        return f"{m * 60:.0f} s"
    if m < 60:
        return f"{m:.0f} min"
    return f"{int(m // 60)} h {int(round(m % 60)):02d} min"


@st.cache_data(show_spinner=False)
def candidates() -> dict:
    o = data.table("orders")
    o = o[o.ship_min.notna()]
    c2s = o.ship_min - o.created_min
    out = {}
    ex = o[(o.order_priority == "express") & (o.on_time == 1)]
    out["express"] = ex.iloc[np.argsort(np.abs((ex.ship_min - ex.created_min) - (ex.ship_min - ex.created_min).median()).to_numpy())[:25]].order_id.tolist()
    ty = o[(o.order_priority == "standard") & (o.on_time == 1) & (o.units >= 2)]
    out["typical"] = ty.iloc[np.argsort(np.abs((ty.ship_min - ty.created_min) - c2s.median()).to_numpy())[:25]].order_id.tolist()
    la = o[o.on_time == 0].sort_values("created_min")
    out["late"] = la.iloc[np.linspace(0, len(la) - 1, 25).astype(int)].order_id.tolist()
    return out


def story(oid: int) -> tuple[pd.Series, pd.DataFrame]:
    o = data.table("orders", measured_only=False).set_index("order_id").loc[oid]
    with data._ro(data.DB) as con:
        t = pd.read_sql("select stage, attempt, outcome, worker_id, queued_min, start_min, end_min from tasks "
                        "where entity_type = 'order' and entity_id = ? order by start_min", con, params=(int(oid),))
        items = pd.read_sql("select i.line_no, i.quantity, s.location, s.velocity_class from order_items i join skus s using (sku_id) "
                            "where i.order_id = ? order by i.line_no", con, params=(int(oid),))
    o = o.copy(); o["items"] = items
    return o, t


def render():
    ui.hero("Level 2 · Follow one order", "Pick a story. Each step below is read from the simulation's task log — the real times this order waited and was worked on.",
            [("Simulated data", "sim"), ("From the tasks table", "calc")])
    ui.plain("Watch where the time goes. Most of an order's life is <b>waiting</b> — for the next wave, for a free picker, for the truck. "
             "Hands-on work is only a few minutes. That is why adding people at the <i>right</i> step matters so much.")
    kind = st.segmented_control("Choose a story", list(KINDS), format_func=KINDS.get, default="typical", key="l2_kind") or "typical"
    cand = candidates()[kind]
    k = st.session_state.get(f"l2_i_{kind}", 0) % len(cand)
    if st.button("🎲 Show me another one", key="l2_next"):
        st.session_state[f"l2_i_{kind}"] = k + 1
        k = (k + 1) % len(cand)
    oid = int(cand[k])
    o, t = story(oid)
    created = pd.Timestamp(o.created_ts)
    T = lambda m: (pd.Timestamp(data.run_meta()["start_date"]) + pd.Timedelta(minutes=float(m))).strftime("%a %H:%M")  # noqa: E731
    steps = [("🛒", f"Order #{oid:,} placed", T(o.created_min),
              f"{int(o.units)} item(s) on {int(o.order_lines)} line(s), {o.total_weight_kg:.1f} kg, <b>{o.order_priority}</b>. "
              f"Promised to the <b>{pd.Timestamp(o.promised_cutoff_ts):%H:%M}</b> truck.", "info", 0, 0)]
    steps.append(("🧾", "Released to the floor", T(o.released_min), f"Waited {dur(o.released_min - o.created_min)} for the next 15-minute wave.", "info",
                  o.released_min - o.created_min, 0))
    wait_total, work_total = o.released_min - o.created_min, 0.0
    for r in t.itertuples():
        e, verb = STAGE_TXT[r.stage]
        w = r.start_min - r.queued_min; d = r.end_min - r.start_min
        wait_total += w; work_total += d
        extra = ""
        if r.stage == "pick":
            locs = ", ".join(o["items"].location.head(3)) + ("…" if len(o["items"]) > 3 else "")
            extra = f" Walked to {locs}."
        if r.outcome == "reject_pick_error":
            e, verb, extra = "⚠️", "Pack check found a wrong item", " Sent back to be picked again."
        if r.outcome == "repack":
            e, verb, extra = "⚠️", "Packed, but failed the quality check", " Will be repacked."
        if r.attempt > 1 and r.stage == "pick":
            verb = "Re-picked"
        lvl = "critical" if w > 120 else "warning" if w > 30 else "good"
        steps.append((e, verb, T(r.end_min), f"Waited <b>{dur(w)}</b>, then {r.worker_id} worked {dur(d)}.{extra}", lvl, w, d))
    lane = o.ship_min - o.ready_min
    late = o.on_time == 0
    steps.append(("🚚", "Left on the truck" if not late else "Left on a LATER truck", T(o.ship_min),
                  f"Waited {dur(lane)} in the lane. " + (f"It missed its promised {pd.Timestamp(o.promised_cutoff_ts):%a %H:%M} truck by "
                  f"{dur(o.ship_min - o.promised_cutoff_min)}." if late else "Made its promised truck ✔"), "critical" if late else "good", lane, 0))
    wait_total += lane
    total = o.ship_min - o.created_min

    t_ = ui.tok()
    items = []
    for i, (e, ttl, when, txt, lvl, w, d) in enumerate(steps):
        col = ui.STATUS.get(lvl, t_["series"][0])
        items.append(f'<li style="animation-delay:{i * 0.18 if ui.motion_on() else 0:.2f}s"><span class="dot" style="border-color:{col}">{e}</span>'
                     f'<div><div class="tt"><b>{html.escape(ttl)}</b><span>{when}</span></div><div class="tx">{txt}</div></div></li>')
    st.html(f"""<ol class="tl">{''.join(items)}</ol>
<style>.tl{{list-style:none;padding:0;margin:6px 0 10px;position:relative}}
.tl:before{{content:"";position:absolute;left:19px;top:8px;bottom:8px;width:2px;background:{t_['grid']}}}
.tl li{{display:flex;gap:14px;align-items:flex-start;margin:0 0 12px;opacity:0;animation:fcIn .45s cubic-bezier(.2,.8,.2,1) forwards}}
.tl .dot{{flex:0 0 40px;height:40px;border-radius:50%;border:2.5px solid;display:grid;place-items:center;background:{t_['surface']};font-size:1.15rem;z-index:1}}
.tl .tt{{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}} .tl .tt span{{color:{t_['muted']};font-size:.82rem}}
.tl .tx{{color:{t_['ink2']};font-size:.92rem}}
@keyframes fcIn{{from{{opacity:0;transform:translateX(-8px)}}to{{opacity:1;transform:none}}}}
@media (prefers-reduced-motion: reduce){{.tl li{{animation:none;opacity:1}}}}</style>""")

    c1, c2, c3 = st.columns(3)
    c1.metric("Click to truck", dur(total))
    c2.metric("Hands-on work", dur(work_total), f"{work_total / total:.1%} of the time", delta_color="off", delta_arrow="off")
    c3.metric("Waiting", dur(wait_total), f"{wait_total / total:.0%} of the time", delta_color="off", delta_arrow="off")
    import plotly.graph_objects as go
    fig = go.Figure()
    fig.add_bar(y=["This order"], x=[work_total / 60], orientation="h", name="Working", marker_color=t_["series"][2],
                hovertemplate="Working %{x:.2f} h<extra></extra>")
    fig.add_bar(y=["This order"], x=[(wait_total) / 60], orientation="h", name="Waiting", marker_color=t_["series"][1],
                hovertemplate="Waiting %{x:.2f} h<extra></extra>")
    fig.update_layout(barmode="stack"); fig.update_xaxes(title="hours")
    ui.show(ui.plot_layout(fig, height=150), key="l2_bar")
    if late:
        ui.note("This order was placed when the pick queue was long. Pickers always take the most urgent order first, so it waited until "
                "capacity freed up — after its truck had gone. More pick capacity at the right hours is the fix (Level 4).", title="Why it was late")
    ui.award("L2", "rider", xp=20)
    nav.link("learn_bottleneck", "Level 3 · Find the bottleneck →")
