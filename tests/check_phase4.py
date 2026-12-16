"""Phase 4 checks: do the numbers the dashboard shows match the Phase 2/3 report files?

Run:  python tests/check_phase4.py
"""
import logging
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
logging.getLogger("streamlit").setLevel(logging.ERROR)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard import data  # noqa: E402

results, worst = [], {}


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


def maxdiff(a: pd.DataFrame, b: pd.DataFrame) -> float:
    a, b = a.reset_index(drop=True), b.reset_index(drop=True)[a.columns]
    num = [c for c in a.columns if pd.api.types.is_numeric_dtype(a[c])]
    txt = [c for c in a.columns if c not in num]
    if a.shape != b.shape or any((a[c].astype(str) != b[c].astype(str)).any() for c in txt):
        return float("inf")
    return float(np.nanmax(np.abs(a[num].to_numpy(float) - b[num].to_numpy(float)))) if num else 0.0


# 1. Every KPI table on the dashboard = the Phase 2 CSV export
k = data.kpis()
for name, df in k.items():
    ref = pd.read_csv(ROOT / "reports" / "kpi_csv" / f"{name}.csv")
    worst[name] = maxdiff(df, ref)
d = max(worst.values())
check(f"Dashboard KPI tables = Phase 2 report CSVs ({len(k)} tables)", d < 1e-9, f"max difference {d:.2e}")

# 2. Scenario page = Phase 3 summary file
sc = data.scenario_summary()
ref = pd.read_csv(ROOT / "reports" / "scenario_summary.csv")
d = maxdiff(sc, ref)
check("Scenario numbers = Phase 3 scenario_summary.csv", d < 1e-9, f"max difference {d:.2e}")

# 3. 3D twin payload = KPI tables
p = data.twin_payload()
hb = k["hourly_backlog"]
d = 0.0
for i, h in enumerate(p["hours"]):
    r = hb.iloc[i]
    d = max(d, abs(h["open"] - r.open_orders), abs(h["staged"] - r.staged_orders),
            *(abs(h["q"][s] - r[f"{s}_queue"]) for s in ("pick", "pack", "sort", "stage", "receive", "stow")))
lab = k["labor_utilization"].query("shift == 'ALL'").set_index("role")
for s in p["stations"]:
    d = max(d, abs(s["utilization"] - lab.loc[s["id"], "utilization"]))
check("3D twin queues, backlog and utilisation = KPI SQL", d < 1e-12 and len(p["hours"]) == len(hb),
      f"{len(p['hours'])} hours, max difference {d:.2e}")

# 4. Workers on shift in the twin match the headcount plan
from fc_sim import FCConfig  # noqa: E402
cfg = FCConfig()
import sqlite3 as _sq  # noqa: E402
with _sq.connect(data.DB) as _c:
    absent = pd.read_sql("select role, shift, shift_day, count(*) n from worker_shifts where present = 0 group by role, shift, shift_day", _c)
absent = {(r.role, r.shift, int(r.shift_day)): int(r.n) for r in absent.itertuples()}
ok = True
for i, h in enumerate(p["hours"]):
    mod, day = int(h["t"]) % 1440, int(h["t"]) // 1440
    for role, by in cfg.headcount.items():
        # rostered headcount (config) minus that day's no-shows (database): the twin shows the people who came in
        exp = sum(n - absent.get((role, nm, day), 0) for sh in cfg.shifts for nm, n in by.items() if nm == sh.name and sh.start_min <= mod < sh.end_min)
        ok &= p["on_shift"][role][i] == exp
check("Workers on shift per hour = staffing plan minus that day's no-shows", ok)

# 5. What-if simulator with default settings reproduces the baseline exactly
res = data.run_whatif(data.WhatIf(weeks=3))   # same window as the baseline
d = maxdiff(res["kpi_summary"], k["kpi_summary"])
check("What-if with today's settings = baseline KPIs", d < 1e-9, f"max difference {d:.2e}")

# 6. What-if reproduces a Phase 3 scenario (S09: move 1 receiver on shift A to picking, seed 45)
runs = data.scenario_runs()
r = runs[(runs.scenario == "S09") & (runs.seed == 45)].iloc[0]
w = data.run_whatif(data.WhatIf(seed=45, pick_a=13, receive_a=2, weeks=3))["kpi_summary"].iloc[0]
d = max(abs(w.on_time_rate - r.on_time_rate), abs(w.labor_cost_aed - r.labor_cost_aed), abs(w.late_orders - r.late_orders))
check("What-if reproduces Phase 3 scenario S09 (seed 45)", d < 1e-6, f"max difference {d:.2e}")

# 7. Alerts are derived from the data, not typed in
al = data.alerts()
s = k["kpi_summary"].iloc[0]
check("Alerts include the on-time breach with the right number",
      any(a["title"].startswith("On-time") and f"{s.on_time_rate:.2%}" in a["detail"] for a in al), f"{len(al)} alerts")

# 8. Forecast & staffing page (Phase 6): renders, and its headline numbers come from the Phase 6 output files
import json  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402
at = AppTest.from_file(str(ROOT / "tests" / "_page_forecast.py"), default_timeout=300); at.run()
import re  # noqa: E402
html = " ".join(e.value for e in at.get("html"))
shown = [float(v) for v in re.findall(r'data-v="([^"]+)"', html)]
val = pd.read_csv(ROOT / "data" / "plan_validation.csv")
S6 = json.loads((ROOT / "data" / "forecast_optimise_summary.json").read_text())
rec = val[val.plan.str.contains("recommended")].on_time_rate.mean()
tod = val[val.plan.str.startswith("Today")].on_time_rate.mean()
wape = pd.read_csv(ROOT / "data" / "forecast_backtest.csv").groupby("model").wape.mean().min()
near = lambda x: any(abs(v - x) < 1e-12 for v in shown)  # noqa: E731
ok = not at.exception and len(at.get("plotly_chart")) == 4 and near(rec) and near(tod) and near(wape) and S6["best_model"] in html
check("Forecast & staffing page renders; KPI cards = Phase 6 files", ok,
      f"{len(at.get('plotly_chart'))} charts, optimised {rec:.2%}, today {tod:.2%}, WAPE {wape:.2%}")

print(f"\n{sum(results)}/{len(results)} checks passed")
print("Per-table max difference:", {n: f"{v:.1e}" for n, v in worst.items()})
sys.exit(0 if all(results) else 1)
