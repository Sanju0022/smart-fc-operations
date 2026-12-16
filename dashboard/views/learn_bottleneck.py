"""Level 3 — Find the bottleneck (a two-question challenge; the right answers are computed from the data)."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard import data, nav, ui

FIX_OPTIONS = ["S19", "S20", "S09", "S01", "S03"]


def render():
    ui.hero("Level 3 · Find the bottleneck", "Read the clues, make your call, then see what the simulation says.",
            [("Simulated data", "sim"), ("Answers computed from KPIs + 250 simulated runs", "calc")])
    ui.plain("A <b>bottleneck</b> is the step with the least spare capacity — like the one-lane section of a highway. "
             "Cars (orders) queue in front of it, and adding lanes anywhere else does nothing. Two signs give it away: "
             "the people there are busy almost <b>all</b> the time, and work <b>waits longest</b> in front of it.")
    k = data.kpis()
    bn = k["bottleneck"].set_index("stage")
    truth = bn.utilization.idxmax()
    roles = [r for r in data.ROLE_ORDER if r in bn.index]

    st.subheader("Question 1 · Which step is the bottleneck?")
    cols = st.columns(len(roles))
    show_util = st.session_state.get("l3_hint", 0)
    for c, r in zip(cols, roles):
        with c, st.container(border=True):
            st.markdown(f"**{data.ROLE_LABEL[r]}**")
            st.caption(f"Avg wait before it: **{bn.loc[r, 'avg_wait_min']:.0f} min**")
            st.caption(f"Peak queue: **{int(bn.loc[r, 'peak_hourly_queue']):,}**")
            if show_util:
                st.caption(f"Busy: **{bn.loc[r, 'utilization']:.0%}**")
    if not show_util and st.button("💡 Give me another clue (utilisation)", key="l3_hintb"):
        st.session_state.l3_hint = 1; st.rerun()
    ans = st.radio("Your answer", roles, format_func=lambda r: data.ROLE_LABEL[r], horizontal=True, index=None, key="l3_q1")
    if ans:
        if ans == truth:
            st.success(f"Correct — **{data.ROLE_LABEL[truth]}**. Busy {bn.loc[truth, 'utilization']:.1%} of every shift and orders wait "
                       f"{bn.loc[truth, 'avg_wait_min']:.0f} min on average before it starts. Every other step has spare time.")
            ui.award(badge="detective", xp=30)
        else:
            st.error(f"Not quite. {data.ROLE_LABEL[ans]} is busy {bn.loc[ans, 'utilization']:.0%} with an average wait of "
                     f"{bn.loc[ans, 'avg_wait_min']:.0f} min. Look for the step where *both* numbers are the highest.")
        t = ui.tok()
        b = bn.reindex(roles)
        fig = go.Figure(go.Scatter(x=b.utilization * 100, y=b.avg_wait_min, mode="markers+text", text=[data.ROLE_LABEL[r] for r in roles],
                                   textposition="top center", marker=dict(size=16, color=[ui.STATUS[data.station_status(u)] for u in b.utilization],
                                                                         line=dict(width=2, color=t["surface"])),
                                   hovertemplate="%{text}: %{x:.1f}% busy, %{y:.0f} min wait<extra></extra>"))
        fig.add_vrect(x0=75, x1=90, fillcolor=ui.STATUS["good"], opacity=0.08, line_width=0, annotation_text="healthy",
                      annotation_font_color=t["ink2"])
        fig.update_xaxes(title="Busy % of shift (utilisation)", range=[50, 103]); fig.update_yaxes(title="Avg wait before the step (min)")
        ui.show(ui.plot_layout(fig, height=330, legend=False), key="l3_sc")
        ui.note("Queues don't grow evenly: going from 80% to 95% busy can multiply waiting time many times over (queueing theory). "
                "That is why the top-right dot is so far from the rest.", title="Why waits explode")

    if not ans:
        return
    st.subheader("Question 2 · Which change gets the most on-time improvement per dirham?")
    sc = data.scenario_summary().set_index("scenario")
    opts = [s for s in FIX_OPTIONS if s in sc.index]
    base = sc.loc["S00"]
    def gain(s):   # on-time points gained per AED 1,000 extra a week (zero-cost fixes rank first)
        r = sc.loc[s]; d = r.delta_on_time_pts; c = max(r.delta_cost_aed, 0)
        return (d / (c / 1000)) if c > 1 else (1e9 * d)
    best = max(opts, key=gain)
    a2 = st.radio("Pick one", opts, format_func=lambda s: sc.loc[s, "name"], index=None, key="l3_q2")
    if a2:
        r = sc.loc[a2]
        msg = (f"**{r['name']}** → {r.on_time_rate:.2%} on time on average over {int(r.replications)} simulated 3-week runs "
               f"({r.delta_on_time_pts:+.2f} pts vs today's {base.on_time_rate:.2%}), extra labour {r.delta_cost_aed:+,.0f} AED/week.")
        if a2 == best:
            st.success("Best answer! " + msg)
            ui.award(badge="strategist", xp=40)
            ui.award("L3")
        else:
            st.warning(msg + f"  \nBetter: **{sc.loc[best, 'name']}** ({sc.loc[best, 'on_time_rate']:.2%}, "
                       f"{sc.loc[best, 'delta_cost_aed']:+,.0f} AED/week).")
            ui.award("L3")
        tbl = sc.loc[opts, ["name", "on_time_rate", "delta_on_time_pts", "delta_cost_aed", "share_weeks_meeting_target"]].reset_index()
        st.dataframe(tbl, hide_index=True, width="stretch", column_config={
            "scenario": "ID", "name": "Change", "on_time_rate": st.column_config.NumberColumn("On-time (avg)", format="percent"),
            "delta_on_time_pts": st.column_config.NumberColumn("Δ pts", format="%+.2f"),
            "delta_cost_aed": st.column_config.NumberColumn("Extra AED / week", format="%+,.0f"),
            "share_weeks_meeting_target": st.column_config.ProgressColumn("Weeks ≥ 98%", format="percent", min_value=0, max_value=1)})
        st.caption("Adding sorters or stagers barely moves on-time: they are not the bottleneck. Capacity only helps where the queue is.")
        ui.plain("A real plan also has to survive four things the textbook leaves out: <b>breaks</b> (by law nobody works more than 5 hours "
                 "without one, so 1 hour in every 8 is not working time), <b>no-shows</b> (about 3 in 100 people a day), <b>new hires</b> "
                 "(slower for their first weeks) and <b>machines that jam</b>. All four are in every simulated run on these pages.",
                 "Real life on the floor")
        nav.link("people", "See breaks, no-shows, new hires and sorter jams →")
        nav.link("mission", "Level 4 · Mission: fix the FC yourself →")
