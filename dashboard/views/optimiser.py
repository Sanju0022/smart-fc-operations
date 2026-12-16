"""Optimiser: how the staffing optimiser works, what it recommends, how sensitive that is, and the cost-service trade-off."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import data, ui

DAYN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SHIFT_LABEL = {"E": "Early 04–12", "A": "A 06–14", "M": "Mid 10–18", "B": "B 14–22", "N": "Night 22–06"}


@st.cache_data(show_spinner=False)
def _files():
    D = data.ROOT / "data"
    out = {}
    for n in ("optimiser_sensitivity", "cost_service_frontier", "break_even_penalty"):
        p = D / f"{n}.csv"
        out[n] = pd.read_csv(p) if p.exists() else None
    return out


@st.cache_data(show_spinner=False, max_entries=20)
def solve_live(scale: float, rho: float):
    from fc_sim import forecast as F
    from fc_sim import optimiser as O
    P = data.phase6(); S = P["summary"]
    minutes = S["minutes_per_order"]
    sunday = F.actual_week0()[6 * 24:]
    col = "upper" if S["recommended_basis"] == "p90" else "forecast"
    demand = np.concatenate([sunday, P["next_week"][col].to_numpy()]) * scale
    plan = O.optimise(demand, minutes, rho, time_limit=10)
    if plan.counts is None:
        return None
    rows = [{"role": r, "shift": s, "day": DAYN[d - 1], "workers": plan.counts[r][s][d]} for r in O.ROLES for s in O.TEMPLATES for d in O.PLAN_DAYS]
    return {"cost": plan.cost_model, "rows": pd.DataFrame(rows), "counts": plan.counts, "gap": plan.gap}


def roster_heat(df: pd.DataFrame, role: str, key: str):
    t = ui.tok()
    g = df[df.role == role].pivot(index="shift", columns="day", values="workers").reindex(index=[s for s in SHIFT_LABEL], columns=DAYN)
    g = g.loc[g.sum(axis=1) > 0]
    seq = [[i / (len(t["seq"]) - 1), c] for i, c in enumerate(t["seq"] if ui.mode() == "light" else t["seq"][::-1])]
    fig = go.Figure(go.Heatmap(z=g.values, x=g.columns, y=[SHIFT_LABEL[s] for s in g.index], colorscale=seq, text=g.values, texttemplate="%{text}",
                               hovertemplate="%{y} · %{x}: %{z} people<extra></extra>", showscale=False))
    fig.update_layout(title=f"{data.ROLE_LABEL[role]}ers per shift" if role != "stage" else "Stagers per shift")
    fig.update_yaxes(autorange="reversed")
    ui.show(ui.plot_layout(fig, height=60 + 42 * len(g), legend=False), key=key)


def render():
    t = ui.tok()
    P = data.phase6(); S = P["summary"]
    F = _files()
    ui.hero("Optimiser — the cheapest roster that still meets every truck",
            "A mixed-integer program chooses how many pickers, packers, sorters and stagers start on each shift each day, then every plan is "
            "re-tested in the discrete-event simulation. Below: the method, the answer, how robust it is, and the cost-service trade-off.",
            [("Optimised · MILP (HiGHS via SciPy)", "calc"), ("Validated in simulation", "sim")])
    ui.plain("Think of it as a <b>very fast puzzle solver</b>. The pieces are shifts (each costs 8 paid hours). The rule: for every truck, "
             "enough people must be working before it leaves to finish all the orders promised to it. The solver tries every combination "
             "and returns the <b>cheapest</b> one that obeys the rule. Because real days are random, each answer is then <b>played out in the "
             "simulation</b>; if it misses 98% on time, the solver is asked again with more safety margin.")

    tabs = st.tabs(["Recommendation", "How it works (maths)", "Try it yourself", "Sensitivity analysis", "Cost vs service (penalties)"])
    with tabs[0]:
        val = P["validation"]
        agg = val.groupby("plan").agg(on_time=("on_time_rate", "mean"), worst=("on_time_rate", "min"), weeks=("on_time_rate", lambda x: int((x >= 0.98).sum())),
                                      cost=("labour_cost_aed", "mean"), late=("late_orders", "mean")).sort_values("cost")
        today = agg.loc[[i for i in agg.index if i.startswith("Today")][0]]
        rec = agg[agg.index.str.contains("recommended")].iloc[0]
        c = st.columns(4)
        c[0].metric("On-time with today's roster", f"{today.on_time:.1%}", f"{int(today.weeks)} of 10 weeks ≥ 98%", delta_color="off", delta_arrow="off")
        c[1].metric("On-time with the optimised roster", f"{rec.on_time:.2%}", f"{int(rec.weeks)} of 10 weeks ≥ 98%", delta_color="off", delta_arrow="off")
        c[2].metric("Extra labour", f"AED {rec.cost - today.cost:,.0f}/week", f"{rec.cost / today.cost - 1:+.1%}", delta_color="off", delta_arrow="off")
        c[3].metric("Target utilisation that passed", f"{S['final_target_utilisation']:.0%}", f"built on the {S['recommended_basis']} forecast", delta_color="off", delta_arrow="off")
        st.caption("Next week (9–15 Nov, includes the 11.11 sale). On-time and cost are averages over 10 simulated versions of that week.")
        plan = P["plan"]
        df = plan[plan.planned].assign(day=lambda x: x.sim_day.map(lambda d: DAYN[d - 1]))
        roles_ = [r for r in ("pick", "pack", "sort", "stage") if r in set(df.role)]
        cc = st.columns(len(roles_))
        for col, r in zip(cc, roles_):
            with col:
                roster_heat(df, r, f"op_heat_{r}")
        st.dataframe(agg.reset_index(), hide_index=True, width="stretch", column_config={
            "plan": "Plan", "on_time": st.column_config.NumberColumn("On-time (avg)", format="percent"),
            "worst": st.column_config.NumberColumn("Worst week", format="percent"), "weeks": "Weeks ≥ 98% (of 10)",
            "cost": st.column_config.NumberColumn("Labour AED/week", format="%,.0f"), "late": st.column_config.NumberColumn("Late orders/week", format="%,.0f")})
        pn = S.get("people_needed")
        if pn:
            st.markdown("**People on payroll for the recommended roster** — positions are filled every day, but people need a rest day a week "
                        "and some do not show up:")
            pdf = pd.DataFrame(pn["recommended"]).merge(pd.DataFrame(pn["today"])[["role", "people_on_payroll"]].rename(columns={"people_on_payroll": "today"}), on="role")
            st.dataframe(pdf, hide_index=True, width="stretch", column_config={
                "role": "Team", "shifts_per_week": "Shifts / week", "busiest_day_people": "Busiest day", "people_for_rest_days": "People (1 rest day/week)",
                "extra_for_absence": "+ absence cover", "people_on_payroll": "People on payroll", "today": "Today's payroll"})
            st.caption(f"6 shifts × 7 working hours = 42 h ≤ 48 h legal weekly limit. Absence cover: enough extra people that the busiest day is fully staffed "
                       f"with 95% probability at a {S['realism']['absence_rate']:.1%} no-show rate (binomial).")

    with tabs[1]:
        st.markdown("**Decision variables** — $x_{r,s,d} \\in \\mathbb{Z}_{\\ge 0}$: people of role $r$ (pick, pack, sort, stage) starting shift template "
                    "$s$ (early 04–12, A 06–14, mid 10–18, B 14–22, night 22–06) on day $d$.")
        st.markdown("**Objective (min cost form, used for the recommendation)**")
        st.latex(r"\min \sum_{r,s,d} 8\,h \cdot w \cdot (1+\pi_s)\; x_{r,s,d}")
        st.markdown("with $w$ = AED 30 per hour (illustrative) and $\\pi_s$ = 25% night premium.")
        st.markdown("**Deadline constraints** — for every role $r$, start hour $a$ and truck cut-off $c$: capacity between $a$ and $c-\\beta_r$ must "
                    "cover all orders that arrive at or after $a$ and are promised to trucks up to $c$ (earliest-deadline-first is optimal for one queue):")
        st.latex(r"\sum_{h=a}^{c-\beta_r} \sum_{s,d} \mathbb{1}[s,d \text{ covers } h]\,\frac{60\,\rho}{m_r}\,x_{r,s,d} \;\ge\; \sum_{h \ge a}\sum_{c' \le c} D_{h,c'}")
        st.markdown("$m_r$ = measured minutes of work per order (incl. rework), $\\rho$ = target utilisation (safety margin), $\\beta_r$ = buffer before the truck, "
                    "$D_{h,c}$ = forecast orders arriving in hour $h$ promised to truck $c$. **Physical limit:** at most 20 pickers / 8 packers / 4 sorters / 6 stagers at once.")
        st.markdown("**Real-life capacity (Phase 11)** — each worker-hour is multiplied by $a_s(h)$, the share of hour $h$ a worker on template $s$ is *not* on "
                    "a break (2 × 30 min, two waves), and by the expected show-up rate $1-q$ ($q$ = no-show rate 3.4%):")
        st.latex(r"\text{capacity}_{r}(h) = \sum_{s,d} \frac{60\,\rho}{m_r}\,(1-q)\,a_s(h)\,x_{r,s,d}")
        st.markdown("**Flow balance (line balancing)** — in every hour, packers and stagers on duty must keep up with the pickers on duty, "
                    "otherwise a roster that is fine on paper starves a downstream step just before a truck:")
        st.latex(r"N_{r}(h) \;\ge\; N_{pick}(h)\cdot \frac{m_r}{m_{pick}} \quad r \in \{pack, sort, stage\}")
        st.caption("This constraint was added after simulation showed that without it, optimised rosters left a single stager on duty while "
                   "15 pickers finished orders for the next truck — the MILP alone missed it, the simulation caught it.")
        st.markdown("**Absence cover for small teams (N − 1 rule, Phase 11)** — sorters and stagers work in teams of 2–4, so one sick call can halve "
                    "the team. Between 06:00 and 22:00 the flow balance must still hold with one of them missing:")
        st.latex(r"N_{r}(h) - 1 \;\ge\; N_{pick}(h)\cdot \frac{m_r}{m_{pick}} \quad r \in \{sort, stage\}")
        st.caption("Added after simulated sale weeks with one sorter or stager absent missed 98% even though picking was fully staffed — the simulation "
                   "found the gap, the MILP now covers it.")
        st.markdown("**Penalty form (used for the cost-service trade-off tab)** — evaluated on the simulated scenarios, because lateness is only known after simulating:")
        st.latex(r"\min_{\text{scenario}}\; \text{labour cost} + p_{late}\cdot \text{late orders} + p_{backlog}\cdot \text{open orders at 06:00}")
        st.markdown("**Why MILP + simulation?** The MILP is exact for its simplified, average-rate world and solves in ~2 s. The simulation adds randomness, "
                    "rework and shift details. The loop (solve → simulate 10 weeks → lower $\\rho$ if any week misses 98%) is *simulation-based optimisation*.")
        it = P["iterations"]
        st.dataframe(it, hide_index=True, width="stretch", column_config={
            "target_utilisation": st.column_config.NumberColumn("ρ", format="%.2f"), "mean_on_time": st.column_config.NumberColumn("Mean on-time", format="percent"),
            "min_on_time": st.column_config.NumberColumn("Worst week", format="percent"), "model_cost_aed": st.column_config.NumberColumn("Model cost", format="%,.0f"),
            "mean_cost_aed": st.column_config.NumberColumn("Simulated cost", format="%,.0f")})
        st.caption("Each row = one solve + 10 simulated weeks. The first plan per forecast basis that passes every week is kept.")

    with tabs[2]:
        st.markdown("Change the demand or the safety margin and re-solve the MILP instantly (model result — not yet simulated).")
        c1, c2 = st.columns(2)
        scale = c1.slider("Demand vs forecast", 0.8, 1.4, 1.0, 0.05, format="%.2f×")
        rho = c2.slider("Target utilisation ρ (lower = more safety)", 0.80, 0.97, float(S["final_target_utilisation"]), 0.01)
        res = solve_live(round(scale, 2), round(rho, 2))
        if res is None:
            st.error("No feasible roster: demand is above what the physical limits (max people at once) allow. Lower demand or raise ρ.")
        else:
            base = solve_live(1.0, round(float(S["final_target_utilisation"]), 2))
            st.metric("Model labour cost for the week", f"AED {res['cost']:,.0f}", f"{res['cost'] - base['cost']:+,.0f} vs recommended", delta_color="inverse")
            cc = st.columns(4)
            for col, r in zip(cc, ("pick", "pack", "sort", "stage")):
                with col:
                    roster_heat(res["rows"], r, f"op_live_{r}")
            st.caption(f"Solved in ≤ 10 s; HiGHS proves it is within {res['gap']:.1%} of the cheapest possible roster. "
                       "To check a roster like this in simulation, the Scenarios and Mission pages run the full model.")

    with tabs[3]:
        sens = F["optimiser_sensitivity"]
        if sens is None:
            st.info("Run `python run_sensitivity.py` to create the sensitivity table.")
        else:
            st.markdown("**One-at-a-time sensitivity of the recommended roster** — each row changes one input and re-solves.")
            sv = sens[sens.parameter != "base"].copy()
            sv = sv[sv.model_cost_week_aed.notna()].sort_values("delta_cost_vs_base_aed")
            fig = go.Figure(go.Bar(y=sv.case, x=sv.delta_cost_vs_base_aed, orientation="h", marker_cornerradius=3,
                                   marker_color=[t["series"][1] if v > 0 else t["series"][0] for v in sv.delta_cost_vs_base_aed],
                                   hovertemplate="%{y}: %{x:+,.0f} AED/week<extra></extra>"))
            fig.add_vline(x=0, line_color=t["ink2"])
            st.markdown("**Change in weekly labour cost vs the recommended plan (tornado)**")
            fig.update_xaxes(title="AED per week")
            ui.show(ui.plot_layout(fig, height=40 + 26 * len(sv), legend=False), key="op_tornado")
            cols = ["case", "pick_shifts", "pack_shifts", "sort_shifts", "stage_shifts", "early_shifts", "night_shifts", "model_cost_week_aed", "delta_cost_vs_base_aed",
                    "sim_on_time", "sim_on_time_min", "sim_weeks_ge_98", "feasible"]
            st.dataframe(sens[[c for c in cols if c in sens]], hide_index=True, width="stretch", column_config={
                "case": "Change", "model_cost_week_aed": st.column_config.NumberColumn("Model cost AED/wk", format="%,.0f"),
                "delta_cost_vs_base_aed": st.column_config.NumberColumn("Δ cost", format="%+,.0f"),
                "sim_on_time": st.column_config.NumberColumn("Simulated on-time", format="percent"),
                "sim_on_time_min": st.column_config.NumberColumn("Worst simulated week", format="percent"),
                "sim_weeks_ge_98": "Sim weeks ≥ 98% (of 5)"})
            ui.note("Shifts are per week (Mon–Sun). Demand rows were also simulated (5 weeks each) to check the plan still holds when demand moves; "
                    "the others are model results only. The biggest cost drivers are demand and the safety margin ρ; "
                    "the labour rate changes cost but not the roster.", title="How to read this")

    with tabs[4]:
        fr, be = F["cost_service_frontier"], F["break_even_penalty"]
        if fr is None:
            st.info("Run `python run_sensitivity.py` to create the cost-service analysis.")
        else:
            st.markdown("How much is a late order worth to the business? Choose a penalty and see which tested staffing scenario minimises "
                        "**labour + lateness cost** (same demand as today, 10 × 3 simulated weeks each).")
            sc = data.scenario_summary().set_index("scenario")
            ids = be.scenario.tolist()
            p = st.slider("Penalty per late order (AED)", 0, 300, 20, 5, help="What one late order costs the business: refunds, lost customers, carrier re-delivery. A business assumption to explore.")
            runs = data.scenario_runs().groupby("scenario").avg_open_orders_0600.mean()
            pb = json.loads((data.ROOT / "data" / "sensitivity_summary.json").read_text())["p_backlog_aed"]
            tot = pd.DataFrame({"scenario": ids, "name": sc.loc[ids, "name"].values, "labour": sc.loc[ids, "labor_cost_aed"].values,
                                "late": sc.loc[ids, "late_orders"].values, "on_time": sc.loc[ids, "on_time_rate"].values})
            tot["penalty"] = p * tot.late + pb * 7 * runs.reindex(ids).values
            tot["total"] = tot.labour + tot.penalty
            tot = tot.sort_values("total")
            best = tot.iloc[0]
            st.success(f"At AED {p} per late order the cheapest option is **{best['name']}** — {best.on_time:.2%} on time, "
                       f"total AED {best.total:,.0f}/week (labour {best.labour:,.0f} + penalties {best.penalty:,.0f}).")
            top = tot.head(10).iloc[::-1]
            base_lab = float(sc.loc["S00", "labor_cost_aed"])
            st.markdown("**Weekly cost above today's labour bill — 10 cheapest options** (shorter bar = better)")
            fig = go.Figure()
            fig.add_bar(y=top.name, x=(top.labour - base_lab).clip(lower=0), orientation="h", name="Extra labour", marker_color=t["series"][0],
                        hovertemplate="%{y}: +AED %{x:,.0f} labour<extra></extra>")
            fig.add_bar(y=top.name, x=top.penalty, orientation="h", name="Late-order + backlog penalty", marker_color=t["series"][1],
                        hovertemplate="%{y}: AED %{x:,.0f} penalties<extra></extra>")
            fig.update_layout(barmode="stack"); fig.update_xaxes(title="AED per week (above today's labour cost)")
            ui.show(ui.plot_layout(fig, height=380), key="op_frontier")
            fig = go.Figure(go.Scatter(x=fr.penalty_per_late_order_aed, y=fr.best_on_time * 100, mode="lines+markers", line_shape="hv",
                                       text=fr.best_name, line=dict(color=t["series"][0], width=2),
                                       hovertemplate="penalty %{x} AED → %{text}<br>%{y:.2f}% on time<extra></extra>"))
            st.markdown("**Higher late-order penalty → the best plan buys more service**")
            fig.update_xaxes(title="AED per late order")
            fig.update_yaxes(title="on-time % of the best plan")
            ui.show(ui.plot_layout(fig, height=280, legend=False), key="op_front2")
            st.dataframe(be.sort_values("break_even_penalty_aed"), hide_index=True, width="stretch", column_config={
                "scenario": "ID", "name": "Change", "extra_labour_week_aed": st.column_config.NumberColumn("Extra labour AED/wk", format="%+,.0f"),
                "late_avoided_week": st.column_config.NumberColumn("Late orders avoided/wk", format="%,.0f"),
                "on_time_rate": st.column_config.NumberColumn("On-time", format="percent"),
                "break_even_penalty_aed": st.column_config.NumberColumn("Worth it if a late order costs more than (AED)", format="%.2f")})
            st.caption(f"Backlog penalty fixed at AED {pb} per open order at 06:00 per day (a small tie-breaker). Penalty values are business assumptions to explore, not facts.")
