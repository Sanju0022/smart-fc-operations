"""Phase 6 checks: forecasting and staffing optimiser.

Run after run_forecast_optimise.py:   python tests/check_phase6.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fc_sim import FCSimulation, build_tables  # noqa: E402
from fc_sim import forecast as F  # noqa: E402
from fc_sim import optimiser as O  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


S = json.load(open(ROOT / "data" / "forecast_optimise_summary.json"))
hist = pd.read_csv(ROOT / "data" / "forecast_history.csv")
bt = pd.read_csv(ROOT / "data" / "forecast_backtest.csv")
fut = pd.read_csv(ROOT / "data" / "forecast_next_week.csv")
val = pd.read_csv(ROOT / "data" / "plan_validation.csv")

# 1. week 0 of the history is the real baseline data
real = F.actual_weeks()
n_real = len(real) // 168
wr = hist[hist.week > -n_real].sort_values("t").orders.to_numpy()
import sqlite3  # noqa: E402
n_db = sqlite3.connect(ROOT / "data" / "fc_baseline.db").execute("select count(*) from orders where is_measured=1").fetchone()[0]
check(f"History weeks {1 - n_real}..0 = orders placed in the baseline database", (wr == real).all() and wr.sum() == n_db,
      f"{n_real} weeks, {wr.sum():,} orders")

# 2. no look-ahead: changing the target week's actual values does not change any model's prediction
h2, _ = F.make_history()
for M in F.MODELS:
    hist_part = h2[h2.week < 0]; fut0 = h2[h2.week == 0].drop(columns="orders").reset_index(drop=True)
    p1 = M().fit(hist_part).predict(hist_part, fut0)
    h3 = h2.copy(); h3.loc[h3.week == 0, "orders"] = 0
    p2 = M().fit(h3[h3.week < 0]).predict(h3[h3.week < 0], fut0)
    if not np.allclose(p1, p2):
        check(f"No look-ahead in {M.name}", False); break
else:
    check("No look-ahead: predictions ignore the week being predicted (4 models)", True)

# 3. best model chosen by lowest backtest WAPE
mean = bt.groupby("model").wape.mean()
check("Best model = lowest average backtest WAPE", S["best_model"] == mean.idxmin(), f"{mean.idxmin()} {mean.min():.2%}")

# 4. forecast sanity + accuracy on the simulated actual week
check("Upper band >= point forecast >= 0", (fut.upper >= fut.forecast - 1e-9).all() and (fut.forecast >= 0).all())
acc = S["accuracy_on_actual"][S["best_model"]]
check("Best model's accuracy on next week reported", 0 < acc["wape"] < 0.15, f"WAPE {acc['wape']:.2%}, bias {acc['bias']:+.2%}")
check("11.11 forecast is the highest day (promotion learned)",
      fut.groupby("date").forecast.sum().idxmax() == "2026-11-11", fut.groupby("date").forecast.sum().round().to_dict())

# 5. the recommended plan satisfies its own MILP constraints and physical limits
plan = S["plans"][S["recommended_basis"]]
counts = plan["counts"]
minutes = S["minutes_per_order"]
sunday = F.actual_week0()[144:]
demand = np.concatenate([sunday, fut.upper.to_numpy() if S["recommended_basis"] == "p90" else fut.forecast.to_numpy()])
cfg0 = O.FCConfig()
D, cut = O.demand_matrix(demand, cfg0)
H = len(demand) + 48
show = 1 - cfg0.absence_rate
avail = {s: O.break_availability(cfg0, st, en) for s, (st, en, _) in O.TEMPLATES.items()}
viol, conc = 0, 0
for r in O.ROLES:
    cap = np.zeros(H); on = np.zeros(H)
    for s, (st, en, _) in O.TEMPLATES.items():
        for d in range(O.N_DAYS):
            for h in range(H):
                if d * 1440 + st <= h * 60 < d * 1440 + en:
                    cap[h] += counts[r][s][d] * 60 * plan["rho"] / minutes[r] * show * avail[s][h - d * 24]
                    on[h] += counts[r][s][d] if d in O.PLAN_DAYS else 0
    conc = max(conc, int((on > O.MAX_CONCURRENT[r]).sum()))
    cumD = D[::-1].cumsum(0)[::-1]
    for j, c in enumerate(cut):
        dl = int((c - O.BUFFER[r]) // 60)
        if dl <= 0 or dl > H: continue
        need = cumD[:, :j + 1].sum(1)
        for a in range(min(dl, len(demand))):
            if need[a] >= 0.5 and cap[a:dl].sum() < need[a] - 1e-6: viol += 1
check("Recommended roster meets every deadline-capacity constraint", viol == 0, f"{viol} violations")
check("Never more than 20 pickers / 8 packers / 4 sorters / 6 stagers at once (planned days)", conc == 0)

# 6. roster really applied in the simulation, and results reproducible
cfg = O.next_week_config(101, F.next_week_day_multipliers(S["true_next_week_level"]), counts)
t = build_tables(FCSimulation(cfg).run())
ws = t["worker_shifts"]
ok = all(int(((ws.role == r) & (ws["shift"] == s) & (ws.shift_day == d)).sum()) == counts[r][s][d]
         for r in O.ROLES for s in O.TEMPLATES for d in range(O.N_DAYS))
check("Simulated shifts per role/shift/day = optimised roster", ok)
row = O.evaluate(101, F.next_week_day_multipliers(S["true_next_week_level"]), counts, "x")
ref = val[(val.seed == 101) & val.plan.str.contains("recommended")].iloc[0]
d = max(abs(row[k] - ref[k]) for k in ["on_time_rate", "labour_cost_aed", "late_orders", "util_pick"])
check("Re-running seed 101 reproduces the stored validation result", d < 1e-9, f"max difference {d:.1e}")

# 7. headline comparison is internally consistent
agg = val.groupby("plan").on_time_rate.agg(["mean", "min"])
rec = agg[agg.index.str.contains("recommended")].iloc[0]
today = agg.loc["Today's staffing (pick 12/11, pack 6/6)"]
npass = int((val[val.plan.str.contains("recommended")].on_time_rate >= 0.98).sum())
check(f"Recommended plan meets 98% on average and in at least {S.get('pass_weeks', 10)} of 10 simulated weeks",
      rec["mean"] >= 0.98 and npass >= S.get("pass_weeks", 10), f"mean {rec['mean']:.2%}, {npass}/10 weeks, worst {rec['min']:.2%}")
check("Today's staffing fails next week (11.11)", today["mean"] < 0.98, f"mean {today['mean']:.2%}")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
