"""Optimiser sensitivity analysis + penalty-form cost-service trade-off.

Usage:  python run_sensitivity.py            (needs run_forecast_optimise.py and run_scenarios.py outputs; ~10 min on 2 cores)
        python run_sensitivity.py --only-b   (re-run only part B, the penalty-form trade-off)

Part A — how the optimised roster (MILP, fc_sim/optimiser.py) changes when one input changes at a time:
         target utilisation, demand level, pick minutes per order, pick deadline buffer, max pickers at once,
         night-shift premium and the labour rate. Solved only (fast); the demand variants are ALSO checked in the
         discrete-event simulation (5 simulated weeks each) so the table shows whether each plan really holds 98%.
Part B — penalty form of the objective, evaluated on the simulated scenarios (simulation-based optimisation by
         enumeration):  weekly cost = labour cost + p_late x late orders + p_backlog x average open orders at 06:00.
         For every late-order penalty p the cheapest scenario is reported, and the break-even penalty at which each
         scenario starts to beat today's staffing. Constraint: dock-to-stock must stay < 3.1 h (WERC best-in-class), which
         rules out "fixes" that only move the problem inbound. Faster picking (S21) is left out: its project cost is unknown.
Outputs: data/optimiser_sensitivity.csv, data/cost_service_frontier.csv, data/sensitivity_summary.json
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from fc_sim import FCConfig
from fc_sim import forecast as F
from fc_sim import optimiser as O

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
VAL_SEEDS = tuple(range(101, 106))        # 5 simulated versions of next week per checked plan
P_BACKLOG = 0.05                           # AED per open order at 06:00 per day (small: a tie-breaker, documented)
PENALTIES = (0, 5, 10, 20, 50, 100, 140, 160, 200, 300)
TIME_LIMIT = 30                            # s per MILP solve; the result row records HiGHS's remaining optimality gap
# same demand as today; S21 (faster picking) is left out because its project cost is not modelled (it would win at zero cost)
# S25 (no breaks) is illegal and S32 (a sorter that never jams) does not exist, so both are left out too
SAME_DEMAND = ["S00", "S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S11", "S19", "S20", "S26", "S27", "S31"]
MAX_DOCK_TO_STOCK_H = 3.1                  # constraint: inbound must stay within WERC best-in-class (rules out overloading receiving)


def planned_shifts(plan) -> dict:
    return {r: int(sum(v[d] for v in plan.counts[r].values() for d in O.PLAN_DAYS)) for r in O.ROLES}


def _eval(args):
    return O.evaluate(*args)


def part_a(pool):
    S = json.loads((DATA / "forecast_optimise_summary.json").read_text())
    minutes = S["minutes_per_order"]
    rho0 = S["final_target_utilisation"]
    fut = pd.read_csv(DATA / "forecast_next_week.csv")
    sunday = F.actual_week0()[6 * 24:]
    col = "upper" if S["recommended_basis"] == "p90" else "forecast"
    demand0 = np.concatenate([sunday, fut[col].to_numpy()])
    cfg = FCConfig()
    day_mult = F.next_week_day_multipliers(S["true_next_week_level"])

    cases = [("Base (recommended plan)", "base", "-", {})]
    for r in (0.85, 0.88, 0.91, 0.94, 0.97):
        if abs(r - rho0) > 1e-9:
            cases.append((f"Target utilisation {r:.0%}", "target_utilisation", r, {"rho": r}))
    for k in (0.9, 1.1, 1.2, 1.3):
        cases.append((f"Demand {k - 1:+.0%}", "demand", k, {"scale": k}))
    for k in (0.9, 1.1):
        cases.append((f"Pick time {k - 1:+.0%}", "pick_minutes", k, {"minutes": {**minutes, "pick": minutes["pick"] * k}}))
    for b in (15, 60):
        cases.append((f"Pick buffer {b} min before truck", "pick_buffer_min", b, {"buffer": {"pick": b}}))
    for m in (16, 24):
        cases.append((f"Max {m} pickers at once", "max_pickers", m, {"max_concurrent": {"pick": m}}))
    for p in (0.0, 0.5):
        cases.append((f"Night premium {p:.0%}", "night_premium", p, {"premium": {"N": p}}))

    rows, plans = [], {}
    for label, param, value, kw in cases:
        d = demand0 * kw.get("scale", 1.0)
        t = time.time()
        plan = O.optimise(d, kw.get("minutes", minutes), kw.get("rho", rho0), cfg, buffer=kw.get("buffer"),
                          max_concurrent=kw.get("max_concurrent"), premium=kw.get("premium"), time_limit=TIME_LIMIT)
        row = {"case": label, "parameter": param, "value": value, "solve_s": time.time() - t,
               "feasible": plan.counts is not None, "status": str(plan.status), "mip_gap": plan.gap}
        if plan.counts is not None:
            sh = planned_shifts(plan)
            row.update({f"{r}_shifts": sh[r] for r in O.ROLES})
            row["model_cost_week_aed"] = float(plan.cost_model)
            night = sum(plan.counts[r]["N"][dd] for r in O.ROLES for dd in O.PLAN_DAYS)
            early = sum(plan.counts[r]["E"][dd] for r in O.ROLES for dd in O.PLAN_DAYS)
            row.update({"night_shifts": int(night), "early_shifts": int(early)})
            plans[label] = (plan, kw.get("scale", 1.0))
        rows.append(row)
        print(f"{label:38s} {row.get('model_cost_week_aed', float('nan')):>10,.0f}  {row['status'][:40]}")
    df = pd.DataFrame(rows)
    base_cost = df.loc[df.parameter == "base", "model_cost_week_aed"].iloc[0]
    df["delta_cost_vs_base_aed"] = df.model_cost_week_aed - base_cost
    # labour rate: the plan does not change (every shift costs rate x 8 h), so cost scales linearly
    for rate in (25.0, 35.0):
        r = df[df.parameter == "base"].iloc[0].to_dict()
        r.update({"case": f"Labour rate AED {rate:.0f}/h", "parameter": "labour_rate", "value": rate,
                  "model_cost_week_aed": base_cost * rate / cfg.hourly_rate_aed, "solve_s": 0.0})
        r["delta_cost_vs_base_aed"] = r["model_cost_week_aed"] - base_cost
        df = pd.concat([df, pd.DataFrame([r])], ignore_index=True)

    # check the demand variants (and the base) in the simulation
    checks = [c for c in plans if c.startswith("Demand") or c.startswith("Base")]
    jobs = []
    for c in checks:
        plan, k = plans[c]
        dm = tuple(x * k for x in day_mult)
        jobs += [(s, dm, plan.counts, c) for s in VAL_SEEDS]
    res = pd.DataFrame(list(pool.map(_eval, jobs)))
    agg = res.groupby("plan").agg(sim_on_time=("on_time_rate", "mean"), sim_on_time_min=("on_time_rate", "min"),
                                  sim_weeks_ge_98=("on_time_rate", lambda x: int((x >= 0.98).sum())),
                                  sim_cost_aed=("labour_cost_aed", "mean")).reset_index().rename(columns={"plan": "case"})
    df = df.merge(agg, on="case", how="left")
    df["sim_weeks"] = np.where(df.sim_on_time.notna(), len(VAL_SEEDS), np.nan)
    return df


def part_b():
    sc = pd.read_csv(ROOT / "reports" / "scenario_summary.csv").set_index("scenario")
    runs = pd.read_csv(DATA / "scenario_runs.csv")
    bl = runs.groupby("scenario").avg_open_orders_0600.mean()
    sc = sc.loc[[s for s in SAME_DEMAND if s in sc.index]].copy()
    sc["backlog_0600"] = bl.reindex(sc.index)
    sc["feasible"] = sc.avg_dock_to_stock_h < MAX_DOCK_TO_STOCK_H
    if "total_cost_week_aed" in sc:          # labour + other costs (sorter maintenance)
        sc["labor_cost_aed"] = sc["total_cost_week_aed"]
    excluded = sc[~sc.feasible].index.tolist()
    sc = sc[sc.feasible]
    rows = []
    for p in PENALTIES:
        tot = sc.labor_cost_aed + p * sc.late_orders + P_BACKLOG * 7 * sc.backlog_0600
        best = tot.idxmin()
        rows.append({"penalty_per_late_order_aed": p, "best_scenario": best, "best_name": sc.loc[best, "name"],
                     "best_total_cost_week_aed": float(tot.min()), "baseline_total_cost_week_aed": float(tot.loc["S00"]),
                     "best_on_time": float(sc.loc[best, "on_time_rate"]), "best_labour_cost_week_aed": float(sc.loc[best, "labor_cost_aed"]),
                     "best_late_orders_week": float(sc.loc[best, "late_orders"])})
    frontier = pd.DataFrame(rows)
    # break-even late-order penalty vs baseline for each scenario (extra labour cost / late orders avoided)
    be = []
    for sid, r in sc.iterrows():
        dc = r.labor_cost_aed - sc.loc["S00", "labor_cost_aed"]; dl = sc.loc["S00", "late_orders"] - r.late_orders
        be.append({"scenario": sid, "name": r["name"], "extra_labour_week_aed": dc, "late_avoided_week": dl,
                   "on_time_rate": r.on_time_rate,
                   "break_even_penalty_aed": (0.0 if dc <= 0 and dl > 0 else (dc / dl if dl > 0 else np.nan))})
    return frontier, pd.DataFrame(be), excluded


def main():
    import sys
    t0 = time.time()
    if "--only-b" not in sys.argv:
        with ProcessPoolExecutor(os.cpu_count()) as pool:
            a = part_a(pool)
        a.to_csv(DATA / "optimiser_sensitivity.csv", index=False)
    else:
        a = pd.read_csv(DATA / "optimiser_sensitivity.csv")
    frontier, be, excluded = part_b()
    frontier.to_csv(DATA / "cost_service_frontier.csv", index=False)
    be.to_csv(DATA / "break_even_penalty.csv", index=False)
    json.dump({"p_backlog_aed": P_BACKLOG, "penalties": list(PENALTIES), "val_seeds": list(VAL_SEEDS), "time_limit_s": TIME_LIMIT,
               "same_demand_scenarios": SAME_DEMAND, "max_dock_to_stock_h": MAX_DOCK_TO_STOCK_H, "excluded_inbound_overload": excluded},
              open(DATA / "sensitivity_summary.json", "w"), indent=2)
    print(a[[c for c in ["case", "pick_shifts", "pack_shifts", "sort_shifts", "stage_shifts", "model_cost_week_aed", "sim_on_time", "sim_weeks_ge_98"] if c in a]].to_string(index=False))
    print(frontier.to_string(index=False))
    print(f"Done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
