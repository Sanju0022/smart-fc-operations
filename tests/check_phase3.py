"""Phase 3 checks: are the scenario results trustworthy?

Run after run_scenarios.py:  python tests/check_phase3.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fc_sim import FCSimulation, build_tables  # noqa: E402
from fc_sim.scenarios import SCENARIOS, SEEDS, make_config, run_one  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


runs = pd.read_csv(ROOT / "data" / "scenario_runs.csv")
summ = pd.read_csv(ROOT / "reports" / "scenario_summary.csv")

# 1. Complete grid
check("Every scenario ran with every seed",
      len(runs) == len(SCENARIOS) * len(SEEDS) and runs.groupby("scenario").seed.nunique().eq(len(SEEDS)).all(),
      f"{len(runs)} runs")

# 2. Baseline (seed 42) equals the Phase 2 KPI report
p2 = pd.read_csv(ROOT / "reports" / "kpi_csv" / "kpi_summary.csv").iloc[0]
b = runs[(runs.scenario == "S00") & (runs.seed == 42)].iloc[0]
cols = ["orders", "on_time_rate", "late_orders", "avg_click_to_ready_h", "p90_click_to_ship_h",
        "labor_cost_aed", "avg_dock_to_stock_h"]
diff = max(abs(float(b[c]) - float(p2[c])) for c in cols)
check("Baseline seed 42 = Phase 2 KPI report", diff < 1e-6, f"max difference {diff:.2e}")


# 3. Same demand across staffing / process scenarios (common random numbers)
def demand(sid, seed):
    sim = FCSimulation(make_config(sid, seed))
    sim._cutoff_list = sim._all_cutoffs()
    sim._generate_orders()
    return np.array([(o["created_min"], o["units"]) for o in sim.orders.values()])


demand_changers = {"S12", "S13", "S14", "S15", "S16", "S17", "S18", "S22", "S23", "S24"}
same = all(np.array_equal(demand("S00", 42), demand(s.sid, 42))
           for s in SCENARIOS if s.sid not in demand_changers)
check("Staffing/process scenarios see identical orders to baseline", same)
check("Demand +15% scenarios have ~15% more orders",
      abs(runs[runs.scenario == "S12"].orders.mean() / runs[runs.scenario == "S00"].orders.mean() - 1.15) < 0.01,
      f"ratio {runs[runs.scenario == 'S12'].orders.mean() / runs[runs.scenario == 'S00'].orders.mean():.3f}")

for sid, pct in (("S16", 10), ("S17", 20), ("S18", 30)):
    r_ = runs[runs.scenario == sid].orders.mean() / runs[runs.scenario == "S00"].orders.mean()
    check(f"Demand +{pct}% scenario has ~{pct}% more orders", abs(r_ - (1 + pct / 100)) < 0.01, f"ratio {r_:.3f}")
# faster picking really shortens pick tasks by 10% (same orders, same random draws)
def _drawn_pick_times(sid):
    m = FCSimulation(make_config(sid, 42)); m._cutoff_list = m._all_cutoffs(); m._generate_orders()
    return np.array([o["_pick_t"][0] for o in m.orders.values()])
ratio = _drawn_pick_times("S21").mean() / _drawn_pick_times("S00").mean()
fp = build_tables(FCSimulation(make_config("S21", 42)).run())["tasks"]
bp = build_tables(FCSimulation(make_config("S00", 42)).run())["tasks"]
real = fp[fp.stage == "pick"].duration_min.mean() / bp[bp.stage == "pick"].duration_min.mean()
check("S21: pick task time is 10% shorter", abs(ratio - 0.9) < 1e-9 and abs(real - 0.9) < 0.02,
      f"drawn ratio {ratio:.4f}; done ratio {real:.4f} (who picks — new hire or not — differs a little between runs)")

# 4. Headcount actually applied
ok = True
for s in SCENARIOS:
    cfg = make_config(s.sid, 42)
    expected = sum(sum(v.values()) for v in cfg.headcount.values())
    got = runs[runs.scenario == s.sid].headcount_week.unique()
    ok &= len(got) == 1 and got[0] == expected
check("Workers per week match each scenario's headcount", ok)

# 5. Extra shifts (early, night across midnight) behave correctly
for sid in ("S05", "S06"):
    t = build_tables(FCSimulation(make_config(sid, 42)).run())
    tk, sh = t["tasks"], t["worker_shifts"]
    extra = sh[sh["shift"].isin(["E", "N"])]
    m = tk.merge(sh[["worker_id", "shift_day", "scheduled_start_min", "scheduled_end_min"]],
                 on=["worker_id", "shift_day"])
    inside = ((m.start_min >= m.scheduled_start_min - 1e-9) & (m.start_min <= m.scheduled_end_min + 1e-9)).all()
    wt = tk.sort_values(["worker_id", "start_min"])
    overlap = (wt.groupby("worker_id").start_min.shift(-1) < wt.end_min - 1e-9).sum()
    check(f"{sid}: extra-shift workers only pick, start tasks inside shift, never overlap",
          inside and overlap == 0 and (extra.role == "pick").all() and len(extra) > 0,
          f"{len(extra)} extra shifts, {int(tk[tk.worker_id.isin(extra.worker_id)].shape[0])} tasks")

# 6. Reproducible: re-running one scenario/seed gives the stored row
r = run_one("S03", 45)
stored = runs[(runs.scenario == "S03") & (runs.seed == 45)].iloc[0]
d = max(abs(float(r[k]) - float(stored[k])) for k in r if k not in ("scenario",))
check("Re-run of S03 seed 45 reproduces stored results", d < 1e-9, f"max difference {d:.2e}")

# 7. Summary maths re-done independently
ok, worst = True, 0.0
base = runs[runs.scenario == "S00"].set_index("seed").sort_index()
for sid, g in runs.groupby("scenario"):
    g = g.set_index("seed").sort_index()
    row = summ[summ.scenario == sid].iloc[0]
    d_ot = (g.on_time_rate - base.on_time_rate).values
    d_cost = (g.labor_cost_week_aed - base.labor_cost_week_aed).values      # cost is reported per week
    n = len(d_ot)
    hw = stats.t.ppf(0.975, n - 1) * d_ot.std(ddof=1) / np.sqrt(n) if d_ot.std() > 0 else 0
    pairs = [(row.on_time_rate, g.on_time_rate.mean()), (row.delta_on_time_pts, 100 * d_ot.mean()),
             (row.delta_cost_aed, d_cost.mean()), (np.nan_to_num(row.delta_on_time_ci95_pts), 100 * hw),
             (row.share_runs_meeting_target, (g.on_time_rate >= 0.98).mean()),
             (row.share_weeks_meeting_target, g.weeks_meeting_target.sum() / g.weeks.sum()),
             (row.late_orders, (g.late_orders / g.weeks).mean())]
    worst = max(worst, max(abs(a - b) for a, b in pairs))
check("Summary means, paired differences, CIs and weekly figures recomputed", worst < 1e-9, f"max difference {worst:.2e}")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
