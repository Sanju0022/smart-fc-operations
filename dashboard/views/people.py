"""Safety, people & equipment: breaks and the 5-hour rule, no-shows, new hires' learning curve, sorter jams —
what real life does to the plan, and what it costs to cover it."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui

LIMIT_H = 5.0      # UAE Federal Decree-Law No. 33 of 2021, Art. 18


def render():
    k = data.kpis()
    t = ui.tok()
    sp = k["safety_people"].set_index("role")
    eq = k["equipment"].iloc[0]
    ws = data.table("worker_shifts")
    br = data.table("breaks")
    ev = data.table("equipment_events")
    cfg = json.loads(data.run_meta()["config_json"])
    ui.hero("Safety, people & equipment",
            "Real life gets in the way of every plan: people need breaks, some call in sick, new hires are slower, machines jam. "
            "All four are in the simulation — here is what they did to the 3 weeks.",
            [("Simulated data", "sim"), ("sql/13, 14", "calc"), ("UAE labour law: max 5 h without a break", "")])
    comp = (sp.break_compliance * sp.worked_shifts).sum() / sp.worked_shifts.sum()
    absn = sp.absent_shifts.sum() / sp.rostered_shifts.sum()
    nh = ws[(ws.present == 1) & (ws.new_hire == 1)]
    ui.kpi_cards([
        {"label": "Break compliance", "value": comp, "fmt": "pct", "sub": "shifts with ≥ 1 h of breaks and no stretch over 5 h",
         "status": "good" if comp >= 0.9999 else "critical"},
        {"label": "Longest stretch", "value": sp.max_longest_stretch_min.max() / 60, "fmt": "dec1",
         "sub": f"hours without a break (legal limit {LIMIT_H:.0f} h)", "status": "good" if sp.max_longest_stretch_min.max() / 60 <= LIMIT_H else "critical"},
        {"label": "No-shows", "value": absn, "fmt": "pct", "sub": f"{int(sp.absent_shifts.sum())} of {int(sp.rostered_shifts.sum()):,} rostered shifts"},
        {"label": "New-hire shifts", "value": len(nh), "fmt": "int", "sub": f"avg speed ×{nh.speed_mult.mean():.2f} of an experienced worker's time" if len(nh) else "none"},
        {"label": "Sorter availability", "value": float(eq.availability), "fmt": "pct", "sub": f"{int(eq.jams)} jams · {eq.downtime_hours:.1f} h stopped"},
        {"label": "Sorters waiting", "value": float(eq.sort_associate_hours_blocked), "fmt": "dec1", "sub": "hours stood at a jammed sorter"},
    ], key="pp")
    ui.plain("A plan that assumes everyone works every minute will fail. Breaks take 1 hour out of every 8-hour shift, "
             "a few people do not show up each day, new people need weeks to reach full speed, and equipment stops. A good manager plans for all four.",
             "Why this matters")

    # ---------------- breaks
    st.subheader("☕ Breaks: who steps away, and when")
    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        days = max(1, ws.shift_day.nunique())
        grid = np.arange(0, 1440, 10)
        fig = go.Figure()
        for i, role in enumerate(["pick", "pack", "sort", "stage", "receive", "stow"]):
            b = br[br.role == role]
            s0, s1 = b.start_min.to_numpy() % 1440, (b.start_min.to_numpy() % 1440) + b.duration_min.to_numpy()
            y = [((s0 <= g) & (s1 > g)).sum() / days for g in grid]
            fig.add_scatter(x=[f"{g // 60:02d}:{g % 60:02d}" for g in grid], y=y, name=data.ROLE_LABEL[role], stackgroup="b", mode="lines",
                            line=dict(width=0.5, color=t["series"][i % len(t["series"])]),
                            hovertemplate="%{x}: %{y:.1f} " + data.ROLE_LABEL[role].lower() + " on a break (average day)<extra></extra>")
        for c in cfg["cutoffs_min"]:
            fig.add_vline(x=f"{int(c) // 60:02d}:{int(c) % 60:02d}", line_dash="dot", line_color=t["ink2"])
        fig.update_yaxes(title="People on a break (average day)")
        fig.update_xaxes(title="Time of day (dotted = carrier trucks)", nticks=13)
        ui.show(ui.plot_layout(fig, height=330, title="People on a break by time of day"), key="pp_brk")
    with c2:
        stretch = ws[ws.present == 1].max_stretch_min / 60
        fig = go.Figure()
        fig.add_histogram(x=stretch, nbinsx=24, marker_color=t["series"][0], marker_line_width=0,
                          hovertemplate="%{x:.1f} h: %{y} shifts<extra></extra>")
        fig.add_vline(x=LIMIT_H, line_color=ui.STATUS["critical"], line_dash="dash", annotation_text="legal limit 5 h", annotation_position="top left")
        fig.update_xaxes(title="Longest stretch without a break (h)", range=[0, 6])
        fig.update_yaxes(title="Worker-shifts")
        ui.show(ui.plot_layout(fig, height=330, title="Every shift stays under the 5-hour rule"), key="pp_stretch")
    plan = cfg.get("break_plan", [])
    ui.note(f"Break plan: {len(plan)} breaks of {plan[0][1] if plan else 0} min per shift, at {', '.join(f'+{o / 60:g} h' for o, _ in plan)} after the shift starts, "
            f"in {cfg.get('break_waves', 1)} waves {cfg.get('break_wave_offset_min', 0)} min apart, so a station never empties. "
            f"A worker finishes the task in hand first (average delay {br.delay_min.mean():.1f} min). "
            "Legal basis: UAE Federal Decree-Law No. 33 of 2021, Art. 17–18 (max 8 working hours a day; no more than 5 consecutive hours "
            "without breaks totalling at least 1 hour, not counted as working time).")

    # ---------------- people
    st.subheader("🤧 No-shows and 🧑‍🎓 new hires")
    c1, c2 = st.columns(2, gap="large")
    with c1:
        a = ws.groupby("shift_date").agg(rostered=("present", "size"), absent=("present", lambda x: int((x == 0).sum()))).reset_index()
        fig = go.Figure()
        fig.add_bar(x=[data.day_label(d)[:6] for d in a.shift_date], y=a.absent, marker_color=t["series"][1], marker_cornerradius=4,
                    hovertemplate="%{x}: %{y} people absent<extra></extra>")
        fig.add_hline(y=a.absent.mean(), line_dash="dot", line_color=t["ink2"], annotation_text=f"average {a.absent.mean():.1f} a day")
        fig.update_yaxes(title="People absent")
        ui.show(ui.plot_layout(fig, height=310, title="No-shows per day (all roles)"), key="pp_abs")
        st.caption(f"Each rostered worker-day is a no-show with probability {cfg.get('absence_rate', 0):.1%} — the 2025 BLS absence rate for "
                   "full-time transportation & material moving workers (CPS table 47). Absent days are paid (sick leave), so they cost capacity, not money.")
    with c2:
        fig = go.Figure()
        for i, (w, g) in enumerate(ws[(ws.new_hire == 1) & (ws.present == 1)].groupby("worker_id")):
            fig.add_scatter(x=[data.day_label(d)[:6] for d in g.shift_date], y=g.speed_mult, mode="lines", line=dict(width=1.5, color=t["series"][i % len(t["series"])]),
                            name=w, showlegend=False, hovertemplate=w + " · %{x}: tasks take ×%{y:.2f} as long<extra></extra>")
        fig.add_hline(y=1.0, line_dash="dot", line_color=t["ink2"], annotation_text="experienced worker")
        fig.update_yaxes(title="Task time multiplier", range=[0.95, cfg.get("new_hire_start_mult", 1.5) + 0.05])
        ui.show(ui.plot_layout(fig, height=310, title="New hires' learning curve (one line per new hire)"), key="pp_nh")
        st.caption(f"{cfg.get('new_hire_share', 0):.0%} of positions are filled by new hires (illustrative). Task time × "
                   f"(1 + {cfg.get('new_hire_start_mult', 1.5) - 1:.1f} × e^(−hours on the floor / {cfg.get('learning_tau_h', 30):g} h)); "
                   f"their wrong-pick rate starts at ×{cfg.get('new_hire_error_mult', 2):g}. Hiring is continuous, so new hires start the run with 0–{cfg.get('new_hire_start_hours_max', 70):g} hours done.")

    # ---------------- equipment
    st.subheader("🛠️ Sorter jams")
    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        d = ev.groupby("sim_day").agg(jams=("event_id", "size"), down=("duration_min", "sum")).reindex(sorted(ws.shift_day.unique()), fill_value=0).reset_index()
        d["date"] = [ws[ws.shift_day == x].shift_date.iloc[0] for x in d.sim_day]
        fig = go.Figure()
        fig.add_bar(x=[data.day_label(x)[:6] for x in d.date], y=d.down, marker_color=t["series"][3], marker_cornerradius=4, customdata=d.jams,
                    hovertemplate="%{x}: %{customdata} jams, %{y:.0f} min stopped<extra></extra>")
        fig.update_yaxes(title="Minutes the sorter was stopped")
        ui.show(ui.plot_layout(fig, height=300, title="Sorter downtime per day"), key="pp_jam")
    with c2:
        st.markdown(f"- **{int(eq.jams)} jams** in 3 weeks ({eq.jams_per_day:.1f} a day), **{eq.mean_time_to_clear_min:.0f} min** to clear on average.\n"
                    f"- Sorter available **{eq.availability:.1%}** of its running hours (06:00–22:00).\n"
                    f"- Sort associates stood waiting for **{eq.sort_associate_hours_blocked:.0f} h** in total.\n"
                    f"- During a jam no parcel can be sorted; packed orders queue in front of the sorter and catch up afterwards — "
                    "unless a truck leaves first.")
        st.caption(f"Assumption: exponential time between jams (mean {cfg.get('sorter_mtbf_h', 8):g} running hours), lognormal time to clear "
                   f"(mean {cfg.get('sorter_mttr_min', 12):g} min). Illustrative, not measured on a real sorter.")

    # ---------------- scenarios
    st.subheader("What do they cost? Tested in 10 simulated runs × 3 weeks")
    sc = data.scenario_summary().set_index("scenario")
    ids = [x for x in ["S00", "S25", "S26", "S27", "S28", "S29", "S30", "S31", "S32"] if x in sc.index]
    if len(ids) > 1:
        tb = sc.loc[ids, ["name", "on_time_rate", "late_orders", "delta_on_time_pts", "delta_total_cost_aed" if "delta_total_cost_aed" in sc else "delta_cost_aed"]].copy()
        tb.columns = ["Scenario", "On time", "Late orders / week", "Δ on-time (pts)", "Δ cost / week (AED)"]
        tb["On time"] = tb["On time"].map(lambda v: f"{v:.2%}")
        tb["Late orders / week"] = tb["Late orders / week"].map(lambda v: f"{v:,.0f}")
        tb["Δ on-time (pts)"] = tb["Δ on-time (pts)"].map(lambda v: f"{v:+.2f}")
        tb["Δ cost / week (AED)"] = tb["Δ cost / week (AED)"].map(lambda v: f"{v:+,.0f}")
        st.dataframe(tb, width="stretch")
        b = sc.loc["S00"]
        lines = []
        if "S25" in sc.index:
            lines.append(f"**Breaks cost capacity:** with no breaks at all (illegal) on-time would be {sc.loc['S25', 'on_time_rate']:.1%} instead of "
                         f"{b.on_time_rate:.1%} — breaks are 1 hour in 8, so they have to be planned into the roster, not ignored.")
        if "S26" in sc.index and "S27" in sc.index:
            lines.append(f"**Timing matters:** everyone breaking at once gives {sc.loc['S26', 'on_time_rate']:.1%}; breaks right after a truck leaves give "
                         f"{sc.loc['S27', 'on_time_rate']:.1%} — same hours off, different service, zero extra cost.")
        if "S28" in sc.index and "S29" in sc.index:
            lines.append(f"**Flu season (8% no-shows):** on-time falls to {sc.loc['S28', 'on_time_rate']:.1%}; one float picker per shift brings it to "
                         f"{sc.loc['S29', 'on_time_rate']:.1%} for AED {sc.loc['S29', 'delta_cost_aed']:,.0f} a week.")
        if "S30" in sc.index:
            lines.append(f"**Peak hiring (30% brand-new):** {sc.loc['S30', 'on_time_rate']:.1%} on time — the learning curve hits the first week hardest.")
        if "S31" in sc.index and "S32" in sc.index:
            lines.append(f"**Sorter:** preventive maintenance gives {sc.loc['S31', 'on_time_rate']:.2%} (vs {b.on_time_rate:.2%}); a sorter that never jams "
                         f"{sc.loc['S32', 'on_time_rate']:.2%}. Jams matter less than people here, because sorting is not the bottleneck.")
        for ln in lines:
            st.markdown("- " + ln)

    # ---------------- people needed
    p6 = data.phase6()
    pn = (p6.get("summary") or {}).get("people_needed") if isinstance(p6, dict) else None
    if pn:
        st.subheader("People on payroll for next week's optimised roster")
        df = pd.DataFrame(pn["recommended"]).rename(columns={"role": "Team", "shifts_per_week": "Shifts / week", "busiest_day_people": "Busiest day",
                                                             "people_for_rest_days": "People (1 rest day / week)", "extra_for_absence": "+ absence cover",
                                                             "people_on_payroll": "People on payroll"})
        st.dataframe(df, width="stretch", hide_index=True)
        st.caption("Each person works at most 6 shifts a week (UAE law: at least one rest day; 6 × 7 working hours = 42 h ≤ 48 h). Absence cover = extra people "
                   "so that the busiest day is fully staffed with 95% probability when each person is absent with the no-show rate (binomial).")
