"""Phase 6: forecast next week's demand, optimise the pick/pack roster, prove it in simulation.

Usage:  python run_forecast_optimise.py        (~6-10 min on 2 cores)
Outputs (data/ and reports/):
  forecast_history.csv, forecast_backtest.csv, forecast_backtest_preds.csv, forecast_next_week.csv,
  staffing_plan.csv, plan_iterations.csv, plan_validation.csv, forecast_optimise_summary.json
"""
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
DATA, REP = ROOT / "data", ROOT / "reports"
SEEDS = tuple(range(101, 111))          # 10 simulated versions of next week
ACTUAL_SEED = 2026                       # the "real" next week used to score the forecast


def _eval(args):
    return O.evaluate(*args)


def run_many(pool, day_mult, counts, label):
    return list(pool.map(_eval, [(s, day_mult, counts, label) for s in SEEDS]))


PASS_WEEKS = 9      # of 10 simulated weeks must reach 98% (and the mean too). Until Phase 10 this was 10 of 10; with random
                    # no-shows a 2-3 person sort or stage team now and then loses two people on one day, and covering that in
                    # every week would mean a spare sorter on every shift - so the rule is a 90% reliability standard (Phase 11)


def passes(rows):
    ot = np.array([r["on_time_rate"] for r in rows])
    return bool((ot >= 0.98).sum() >= PASS_WEEKS and ot.mean() >= 0.98), ot


def main():
    t0 = time.time()
    cfg = FCConfig()
    # ---------------- 1. forecasting
    hist, truth = F.make_history()
    bt, bt_preds = F.backtest(hist)
    summary = bt.groupby("model")[["wape", "mae", "bias", "daily_wape"]].mean().sort_values("wape")
    best = summary.index[0]
    fut = F.forecast_next_week(hist, best, bt_preds)
    day_mult = F.next_week_day_multipliers(truth[1])
    print(f"Best model: {best} (backtest WAPE {summary.wape.iloc[0]:.2%}); true next-week level {truth[1]:.4f}")

    # actual next week (one simulated realisation) to score the forecast
    from fc_sim import FCSimulation
    actual_sim = FCSimulation(O.next_week_config(ACTUAL_SEED, day_mult, None))
    actual_sim._cutoff_list = actual_sim._all_cutoffs(); actual_sim._generate_orders()
    created = np.array([o["created_min"] for o in actual_sim.orders.values()])
    actual = np.bincount(((created[(created >= 1440) & (created < 1440 * 8)] - 1440) // 60).astype(int), minlength=168)[:168]
    fut["actual"] = actual
    acc = {m.name: F.metrics(actual, np.clip(m().fit(hist).predict(hist, F.future_frame(1)), 0, None)) for m in F.MODELS}
    inside = float(((actual.reshape(7, 24).sum(1) <= fut.upper.to_numpy().reshape(7, 24).sum(1))).mean())

    # ---------------- 2. optimise + validate in simulation
    minutes = O.work_minutes_per_order((DATA / "fc_baseline.db").as_posix())
    sunday = F.actual_week0()[6 * 24:]                       # Sun 8 Nov (already observed)
    demand_upper = np.concatenate([sunday, fut.upper.to_numpy()])
    demand_point = np.concatenate([sunday, fut.forecast.to_numpy()])
    iters, plans, results = [], {}, {}
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        # simulation-optimisation loop: for each demand basis, start optimistic (high target utilisation) and
        # lower it until the plan meets 98% on-time in at least PASS_WEEKS of the 10 simulated weeks
        for basis, demand in [("point", demand_point), ("p90", demand_upper)]:
            for rho in (0.97, 0.94, 0.91, 0.88, 0.85, 0.82, 0.79, 0.76):
                plan = O.optimise(demand, minutes, rho)
                if plan.counts is None:
                    iters.append({"basis": basis, "target_utilisation": rho, "status": plan.status, "passed": False}); continue
                rows = run_many(pool, day_mult, plan.counts, f"{basis}@{rho}")
                ok, ot = passes(rows)
                iters.append({"basis": basis, "target_utilisation": rho, "model_cost_aed": plan.cost_model, "mean_on_time": float(ot.mean()),
                              "min_on_time": float(ot.min()), "weeks_ge_98": int((ot >= 0.98).sum()),
                              "mean_cost_aed": float(np.mean([r["labour_cost_aed"] for r in rows])), "passed": ok, "status": "optimal"})
                print(f"{basis:5s} rho={rho:.2f}: model cost AED {plan.cost_model:,.0f} -> on-time mean {ot.mean():.4f}, min {ot.min():.4f}, pass={ok}")
                if ok:
                    plans[basis], results[basis] = plan, rows; break
        # recommended plan = the cheapest one that passed (measured cost in simulation)
        cost = {b: np.mean([r["labour_cost_aed"] for r in results[b]]) for b in results}
        if not cost:
            raise SystemExit("No roster passed the simulation check - see data/plan_iterations.csv")
        rec = min(cost, key=cost.get)
        plan = plans[rec]
        label = {"point": "Optimised plan (point forecast)", "p90": "Optimised plan (P90 forecast, safer)"}
        val = []
        for b in results:
            for r in results[b]:
                r["plan"] = label[b] + (" — recommended" if b == rec else ""); val.append(r)
        comps = [("Today's staffing (pick 12/11, pack 6/6)", None),
                 ("Phase 3 fix: +1 picker on shift B", {**O.default_counts(cfg), "pick": {**O.default_counts(cfg)["pick"], "B": [12] * O.N_DAYS}})]
        for lab, counts in comps:
            val += run_many(pool, day_mult, counts, lab)
    val = pd.DataFrame(val)

    # ---------------- 3. save
    DATA.mkdir(exist_ok=True); REP.mkdir(exist_ok=True)
    hist.to_csv(DATA / "forecast_history.csv", index=False)
    bt.to_csv(DATA / "forecast_backtest.csv", index=False)
    bt_preds.to_csv(DATA / "forecast_backtest_preds.csv", index=False)
    fut.to_csv(DATA / "forecast_next_week.csv", index=False)
    rows = []
    for r in O.ROLES:
        for s, v in plan.counts[r].items():
            for d in range(O.N_DAYS):
                rows.append({"role": r, "shift": s, "sim_day": d, "workers": v[d],
                             "today": O.default_counts(cfg)[r][s][d], "planned": d in O.PLAN_DAYS})
    pd.DataFrame(rows).to_csv(DATA / "staffing_plan.csv", index=False)
    pd.DataFrame(iters).to_csv(DATA / "plan_iterations.csv", index=False)
    val.to_csv(DATA / "plan_validation.csv", index=False)
    agg = val.groupby("plan").agg(on_time=("on_time_rate", "mean"), on_time_min=("on_time_rate", "min"),
                                  weeks_ge_98=("on_time_rate", lambda x: int((x >= 0.98).sum())), late=("late_orders", "mean"),
                                  worst_day=("worst_day_on_time", "mean"), cost=("labour_cost_aed", "mean"),
                                  cost_per_order=("cost_per_order_aed", "mean"), util_pick=("util_pick", "mean"),
                                  util_pack=("util_pack", "mean"), util_stage=("util_stage", "mean"), pick_shifts=("pick_shifts", "mean"),
                                  pack_shifts=("pack_shifts", "mean"), stage_shifts=("stage_shifts", "mean"),
                                  night_shifts=("night_shifts", "mean")).reset_index()
    json.dump({"best_model": best, "backtest": summary.reset_index().to_dict("records"),
               "accuracy_on_actual": acc, "upper_ratio": fut.attrs["upper_ratio"], "days_inside_upper_band": inside,
               "true_next_week_level": truth[1], "minutes_per_order": minutes, "recommended_basis": rec,
               "final_target_utilisation": plan.rho, "plans": {b: {"rho": p.rho, "counts": p.counts, "model_cost": p.cost_model, "mip_gap": p.gap} for b, p in plans.items()},
               "iterations": iters, "comparison": agg.to_dict("records"), "seeds": list(SEEDS), "actual_seed": ACTUAL_SEED, "pass_weeks": PASS_WEEKS,
               # people on payroll: one rest day a week per person + cover so the busiest day is staffed 95% of the time
               "people_needed": {"recommended": O.people_needed(plan.counts, cfg).to_dict("records"),
                                 "today": O.people_needed(O.default_counts(cfg), cfg).to_dict("records")},
               "absence_buffer": [{"needed": n, "absence_rate": p, "roster_for_95pct": O.absence_buffer(n, p)}
                                  for n in (2, 6, 12, 15) for p in (cfg.absence_rate, 0.05, 0.08)],
               "realism": {"break_plan": [list(b) for b in cfg.break_plan], "break_waves": cfg.break_waves, "absence_rate": cfg.absence_rate,
                           "new_hire_share": cfg.new_hire_share, "sorter_mtbf_h": cfg.sorter_mtbf_h}},
              open(DATA / "forecast_optimise_summary.json", "w"), indent=2, default=float)
    print(agg.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    print(f"Done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
