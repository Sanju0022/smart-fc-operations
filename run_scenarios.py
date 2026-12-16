"""Run every Phase 3 scenario with 10 seeds and summarise against the baseline.

Usage:  python run_scenarios.py              (all scenarios, all seeds; ~50 min on 2 cores)
        python run_scenarios.py --only S00 S03 --seeds 3
Outputs:
  data/scenario_runs.csv         one row per scenario x seed (raw KPI values)
  reports/scenario_summary.csv   one row per scenario: means, 95% CIs, paired differences vs baseline
                                 (each run = 3 measured weeks; cost, hours and late orders are per week)
"""
import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import stats

from fc_sim.scenarios import BY_ID, SCENARIOS, SEEDS, TARGET_ON_TIME, run_one


def _run(args):
    return run_one(*args)


def ci95(x):
    """Half-width of a 95% t-interval for the mean."""
    x = np.asarray(x, float)
    n = len(x)
    if n < 2:
        return float("nan")
    return float(stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n))


def summarise(runs: pd.DataFrame) -> pd.DataFrame:
    base = runs[runs.scenario == "S00"].set_index("seed")
    rows = []
    for sid, g in runs.groupby("scenario", sort=False):
        g = g.set_index("seed")
        g = g.loc[base.index.intersection(g.index)]                     # same seeds as baseline
        d_ot = g.on_time_rate - base.on_time_rate.loc[g.index]          # paired by seed
        # cost and late orders are reported PER WEEK (each run covers several measured weeks)
        d_cost = g.labor_cost_week_aed - base.labor_cost_week_aed.loc[g.index]
        d_late = g.late_orders_week - base.late_orders_week.loc[g.index]
        sc = BY_ID[sid]
        rows.append({
            "scenario": sid, "name": sc.name, "question": sc.question, "change": sc.change,
            "replications": len(g),
            "on_time_rate": g.on_time_rate.mean(), "on_time_ci95": ci95(g.on_time_rate),
            "on_time_min": g.on_time_rate.min(),
            "share_runs_meeting_target": (g.on_time_rate >= TARGET_ON_TIME).mean(),
            "share_weeks_meeting_target": g.weeks_meeting_target.sum() / g.weeks.sum(),
            "worst_week_on_time": g.worst_week_on_time.min(),
            "on_time_express": g.on_time_express.mean(), "on_time_standard": g.on_time_standard.mean(),
            "late_orders": g.late_orders_week.mean(),
            "on_time_10am_wave": g.on_time_10am_wave.mean(),
            "worst_day_on_time": g.worst_day_on_time.mean(),
            "avg_click_to_ready_h": g.avg_click_to_ready_h.mean(),
            "p90_click_to_ship_h": g.p90_click_to_ship_h.mean(),
            "peak_open_orders": g.peak_open_orders.mean(),
            "avg_dock_to_stock_h": g.avg_dock_to_stock_h.mean(),
            "util_pick": g.util_pick.mean(), "util_pack": g.util_pack.mean(),
            "util_sort": g.util_sort.mean(), "util_stage": g.util_stage.mean(), "util_receive": g.util_receive.mean(), "util_stow": g.util_stow.mean(),
            "headcount_week": g.headcount_week.mean(),
            "paid_labor_hours": (g.paid_labor_hours / g.weeks).mean(),
            "labor_cost_aed": g.labor_cost_week_aed.mean(),
            "labor_cost_per_order_aed": g.labor_cost_per_order_aed.mean(),
            "delta_on_time_pts": 100 * d_ot.mean(), "delta_on_time_ci95_pts": 100 * ci95(d_ot),
            "delta_late_orders": d_late.mean(),
            "delta_cost_aed": d_cost.mean(), "delta_cost_ci95_aed": ci95(d_cost),
            # only meaningful when demand is the same as the baseline
            "cost_per_late_order_avoided_aed": (d_cost.mean() / -d_late.mean())
            if d_late.mean() < 0 and abs(g.orders.mean() - base.orders.mean()) < 0.5 else np.nan,
            "orders_week": (g.orders / g.weeks).mean(),
            "other_cost_week_aed": g.other_cost_week_aed.mean(), "total_cost_week_aed": g.total_cost_week_aed.mean(),
            "delta_total_cost_aed": (g.total_cost_week_aed - base.total_cost_week_aed.loc[g.index]).mean(),
            "break_compliance": g.break_compliance.mean(), "absence_rate": g.absence_rate.mean(), "longest_stretch_h": g.longest_stretch_h.max(),
            "sorter_jams_week": g.sorter_jams_week.mean(), "sorter_availability": g.sorter_availability.mean(), "rework_share": g.rework_share.mean(),
        })
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--seeds", type=int, default=len(SEEDS))
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    args = ap.parse_args()

    ids = args.only or [s.sid for s in SCENARIOS]
    if "S00" not in ids:
        ids = ["S00"] + ids          # baseline is always needed for comparisons
    jobs = [(sid, seed) for sid in ids for seed in SEEDS[: args.seeds]]
    print(f"Running {len(jobs)} simulations ({len(ids)} scenarios x {args.seeds} seeds) on {args.workers} cores")
    t0 = time.time()
    with ProcessPoolExecutor(args.workers) as ex:
        runs = list(ex.map(_run, jobs))
    runs = pd.DataFrame(runs)
    os.makedirs("data", exist_ok=True)
    os.makedirs("reports", exist_ok=True)
    runs.to_csv("data/scenario_runs.csv", index=False)
    summ = summarise(runs)
    summ.to_csv("reports/scenario_summary.csv", index=False)
    print(f"Done in {time.time() - t0:.0f}s")
    cols = ["scenario", "name", "on_time_rate", "on_time_ci95", "share_runs_meeting_target",
            "util_pick", "delta_cost_aed"]
    print(summ[cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"))


if __name__ == "__main__":
    main()
