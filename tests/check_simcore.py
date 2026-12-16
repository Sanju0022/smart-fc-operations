"""Checks for the browser simulation engine (html_dashboard/src/simcore.js).

1. KPI rules: the JavaScript KPI code is fed the Python baseline log and must reproduce the SQL KPIs exactly.
2. Engine: the JavaScript simulation (30 runs of 3 weeks) must match the Python model (10 runs per scenario, Phase 3)
   statistically — same process, different random-number generator.
Needs Node.js.  Run:  python tests/check_simcore.py
"""
import json
import warnings
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
JS = ROOT / "html_dashboard" / "src" / "simcore.js"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


def node(script: str, payload=None):
    with tempfile.TemporaryDirectory() as d:
        if payload is not None:
            (Path(d) / "in.json").write_text(json.dumps(payload))
        (Path(d) / "run.js").write_text(f"const S = require({json.dumps(JS.as_posix())});\nconst fs = require('fs');\n" + script)
        out = subprocess.run(["node", "--max-old-space-size=4096", str(Path(d) / "run.js"), str(Path(d) / "in.json")],
                             capture_output=True, text=True, timeout=1800)
        if out.returncode != 0:
            raise RuntimeError(out.stderr[-2000:])
        return json.loads(out.stdout)


# ------------------------------------------------------------------ 0. same assumptions in both engines
from fc_sim.config import FCConfig as _Cfg  # noqa: E402
from fc_sim.replay import js_config  # noqa: E402


def _same(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return set(map(str, a)) == set(map(str, b)) and all(_same(a[k], b[str(k)] if str(k) in b else b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-9
    return a == b


pyc, jsd = js_config(_Cfg()), node("console.log(JSON.stringify(S.DEFAULT));")
skip = {"seed", "start_weekday", "shifts", "headcount_by_day", "day_multiplier", "night_premium", "start_date", "zone_of_aisle",
        "sku_weight_kg_mean", "sku_weight_cv"}
shared = sorted(k for k in pyc if k in jsd and k not in skip)
diff = [k for k in shared if not _same(pyc[k], jsd[k])]
missing = [k for k in ("break_plan", "absence_rate", "new_hire_share", "sorter_mtbf_h", "hourly_weights", "weekday_multiplier") if k not in jsd]
check(f"JS engine uses the same assumptions as fc_sim/config.py ({len(shared)} settings incl. Olist demand shape, breaks, absence, jams)",
      not diff and not missing, f"different: {diff} missing: {missing}" if diff or missing else "")

# ------------------------------------------------------------------ 1. KPI rules on the Python log
con = sqlite3.connect(ROOT / "data" / "fc_baseline.db")
o = pd.read_sql("select order_id, created_min, promised_cutoff_min, ready_min, ship_min, units, order_priority from orders order by order_id", con)
cfgdb = json.loads(pd.read_sql("select config_json from run_meta", con).config_json[0])
t = pd.read_sql("select stage, entity_type, entity_id, attempt, worker_id, shift_day, queued_min, start_min, end_min from tasks", con)
ws = pd.read_sql("select worker_id, role, shift, shift_day, scheduled_start_min, scheduled_end_min, overtime_min, present, break_min, "
                 "max_stretch_min, new_hire, blocked_min from worker_shifts", con)
workers = ws[["worker_id", "role", "shift"]].drop_duplicates("worker_id").reset_index(drop=True)
widx = {w: i for i, w in enumerate(workers.worker_id)}
send = ws.set_index(["worker_id", "shift_day"]).scheduled_end_min
oidx = {oid: i for i, oid in enumerate(o.order_id)}
stage = {"pick": 0, "pack": 1, "sort": 2, "receive": 3, "stow": 4, "stage": 5}
payload = {
    "orders": {k: o[c].astype(float).fillna(np.nan).tolist() for k, c in
               [("created", "created_min"), ("promised", "promised_cutoff_min"), ("ready", "ready_min"), ("ship", "ship_min"), ("units", "units")]}
              | {"express": (o.order_priority == "express").astype(int).tolist()},
    "window": {"t0": cfgdb["warmup_days"] * 1440.0, "t1": (cfgdb["warmup_days"] + cfgdb["measure_days"]) * 1440.0},
    "tasks": {"stage": t.stage.map(stage).tolist(), "queued": t.queued_min.tolist(), "start": t.start_min.tolist(), "end": t.end_min.tolist(),
              "worker": t.worker_id.map(widx).tolist(), "shiftDay": t.shift_day.tolist(),
              "shiftEnd": [float(send[(w, d)]) for w, d in zip(t.worker_id, t.shift_day)]},
    "shifts": [{"worker": widx[r.worker_id], "role": r.role, "shift": r.shift, "day": int(r.shift_day), "s": r.scheduled_start_min,
                "e": r.scheduled_end_min, "overtime": r.overtime_min, "present": int(r.present), "brk": r.break_min, "maxStretch": r.max_stretch_min,
                "nh": int(r.new_hire), "blocked": r.blocked_min} for r in ws.itertuples()],
    "workers": [{"role": r.role, "shift": r.shift} for r in workers.itertuples()],
    "jams": {"s": pd.read_sql("select start_min from equipment_events order by start_min", con).start_min.tolist(),
             "e": pd.read_sql("select end_min from equipment_events order by start_min", con).end_min.tolist()},
}
js = node("""
const P = JSON.parse(fs.readFileSync(process.argv[2]));
const f = a => Float64Array.from(a.map(x => x === null ? NaN : x));
const R = { cfg: Object.assign({}, S.DEFAULT), nOrders: P.orders.created.length, window: P.window,
  orders: { created: f(P.orders.created), promised: f(P.orders.promised), ready: f(P.orders.ready), ship: f(P.orders.ship), units: Uint8Array.from(P.orders.units),
            express: Uint8Array.from(P.orders.express) },
  tasks: P.tasks, shifts: P.shifts, workers: P.workers, jams: P.jams };
console.log(JSON.stringify(S.kpis(R)));
""", payload)
kcsv = lambda n: pd.read_csv(ROOT / "reports" / "kpi_csv" / f"{n}.csv")  # noqa: E731
ks = kcsv("kpi_summary").iloc[0]
d1 = max(abs(js["summary"][k] - ks[k]) for k in ["orders", "units", "on_time_rate", "late_orders", "avg_click_to_ship_h", "p90_click_to_ship_h",
                                                 "avg_click_to_ready_h", "paid_labor_hours", "labor_cost_aed", "labor_cost_per_order_aed"])
check("JS KPI summary = SQL kpi_summary (10 KPIs)", d1 < 1e-9, f"max difference {d1:.1e}")
dd = kcsv("daily_service"); jd = sorted(js["daily"], key=lambda r: r["day"])
d2 = max(abs(a["on_time_rate"] - b) for a, b in zip(jd, dd.on_time_rate)) + max(abs(a["late_orders"] - b) for a, b in zip(jd, dd.late_orders))
check("JS daily on-time = sql/02_daily_service.sql", d2 < 1e-9 and len(jd) == len(dd), f"{len(jd)} days, max difference {d2:.1e}")
cw = kcsv("cutoff_performance"); jw = sorted(js["waves"], key=lambda r: r["wave"])
d3 = max(abs(a["on_time_rate"] - b) for a, b in zip(jw, cw.on_time_rate))
check("JS on-time by truck wave = sql/03_cutoff_performance.sql", d3 < 1e-9, f"max difference {d3:.1e}")
lu = kcsv("labor_utilization").query("shift == 'ALL'").set_index("role")
d4 = max(abs(js["utilisation"][r]["utilization"] - lu.loc[r, "utilization"]) for r in lu.index)
check("JS utilisation by role = sql/07_labor_utilization.sql", d4 < 1e-9, f"max difference {d4:.1e}")
hb = kcsv("hourly_backlog")
d5 = max(int(np.abs(np.array([h[k] for h in js["hourly"]]) - hb[c].to_numpy()).max()) for k, c in [("open", "open_orders"), ("pick", "pick_queue"), ("staged", "staged_orders")])
check(f"JS hourly backlog = sql/08_hourly_backlog.sql ({len(hb)} hours)", d5 == 0, f"max difference {d5}")
sp = kcsv("safety_people"); eq = kcsv("equipment").iloc[0]
d7 = max(abs(js["safety"]["absence_rate"] - sp.absent_shifts.sum() / sp.rostered_shifts.sum()),
         abs(js["safety"]["break_compliance"] - (sp.break_compliance * sp.worked_shifts).sum() / sp.worked_shifts.sum()),
         abs(js["equipment"]["jams"] - eq.jams), abs(js["equipment"]["availability"] - eq.availability),
         abs(js["equipment"]["sort_hours_blocked"] - eq.sort_associate_hours_blocked))
check("JS safety and equipment KPIs = sql/13_safety_people.sql and sql/14_equipment.sql", d7 < 1e-9,
      f"absence {js['safety']['absence_rate']:.2%}, break compliance {js['safety']['break_compliance']:.0%}, {js['equipment']['jams']} jams, max difference {d7:.1e}")
ps = kcsv("priority_service").set_index("order_priority")
d6 = max(abs(js["priority"][k]["on_time_rate"] - ps.loc[k, "on_time_rate"]) + abs(js["priority"][k]["late_orders"] - ps.loc[k, "late_orders"]) for k in ps.index)
check("JS on-time by priority = sql/12_priority_service.sql", d6 < 1e-9, f"express {js['priority']['express']['on_time_rate']:.2%}, max difference {d6:.1e}")

# ------------------------------------------------------------------ 2. engine vs Python model, statistically
from fc_sim.config import FCConfig  # noqa: E402
scen = {"S00": {}, "S01": {"headcount": {"pick": {"A": 12, "B": 12}}}, "S12": {"base_orders_per_day": FCConfig().base_orders_per_day * 1.15},
        "S28": {"absence_rate": 0.08}, "S32": {"sorter_mtbf_h": 0}}
res = node("""
const sc = JSON.parse(fs.readFileSync(process.argv[2])); const out = {};
for (const [k, ov] of Object.entries(sc)) { out[k] = [];
  for (let seed = 1; seed <= 30; seed++) {
    const cfg = Object.assign({}, ov, { seed }); if (ov.headcount) cfg.headcount = Object.assign({}, S.DEFAULT.headcount, ov.headcount);
    const R = S.simulate(cfg), K = S.kpis(R);
    out[k].push({ orders: K.summary.orders, on_time: K.summary.on_time_rate, express: K.priority.express.on_time_rate, ctr: K.summary.avg_click_to_ready_h, pick: K.utilisation.pick.utilization,
      pack: K.utilisation.pack.utilization, stow: K.utilisation.stow.utilization, receive: K.utilisation.receive.utilization, tasks: R.tasks.start.length }); } }
console.log(JSON.stringify(out));
""", scen)
runs = pd.read_csv(ROOT / "data" / "scenario_runs.csv")
cols = {"orders": "orders", "on_time": "on_time_rate", "express": "on_time_express", "ctr": "avg_click_to_ready_h", "pick": "util_pick",
        "pack": "util_pack", "stow": "util_stow", "receive": "util_receive"}
tol = {"orders": 0.01, "on_time": 0.015, "express": 0.01, "ctr": 0.15, "pick": 0.01, "pack": 0.01, "stow": 0.015, "receive": 0.015}   # relative for orders/ctr, absolute otherwise
for sid, rows in res.items():
    j = pd.DataFrame(rows); p = runs[runs.scenario == sid]
    worst = []
    for jk, pk in cols.items():
        a, b = j[jk].to_numpy(), p[pk].to_numpy()
        diff = abs(a.mean() - b.mean()) / (abs(b.mean()) if jk in ("orders", "ctr") else 1)
        pval = stats.ttest_ind(a, b, equal_var=False).pvalue if a.std() + b.std() > 0 else 1.0
        worst.append((jk, diff, pval, diff <= tol[jk] or pval > 0.01))
    ok = all(w[3] for w in worst)
    detail = ", ".join(f"{k} Δ{d:.3f}" for k, d, pv, _ in worst)
    check(f"JS engine vs Python model, scenario {sid} (30 vs 10 runs of 3 weeks)", ok, detail)
    if sid == "S00":
        print(f"      on-time JS {j.on_time.mean():.4f} ± {j.on_time.std():.4f} | Python {p.on_time_rate.mean():.4f} ± {p.on_time_rate.std():.4f}")

# ------------------------------------------------------------------ 3. next week (11.11): rosters, extra shifts, daily demand factors
S6 = json.load(open(ROOT / "data" / "forecast_optimise_summary.json"))
from fc_sim import forecast as F  # noqa: E402
from fc_sim import optimiser as O  # noqa: E402
dm = list(F.next_week_day_multipliers(S6["true_next_week_level"]))
shifts = [{"name": n, "start": a, "end": b} for n, (a, b, _) in O.TEMPLATES.items()]
plan = S6["plans"][S6["recommended_basis"]]["counts"]
nw_win = {"measure_days": 7, "start_weekday": 6}      # next week: Sun 8 Nov warm-up, Mon 9 - Sun 15 Nov measured
cases = {"today": {"day_multiplier": dm, "shifts": shifts, **nw_win}, "plan": {"day_multiplier": dm, "shifts": shifts, "headcount_by_day": plan, **nw_win}}
nw = node("""
const sc = JSON.parse(fs.readFileSync(process.argv[2])); const out = {};
for (const [k, ov] of Object.entries(sc)) { out[k] = [];
  for (let seed = 1; seed <= 20; seed++) { const K = S.kpis(S.simulate(Object.assign({}, ov, { seed })));
    out[k].push({ on_time: K.summary.on_time_rate, cost: K.summary.labor_cost_with_premium_aed }); } }
console.log(JSON.stringify(out));
""", cases)
val = pd.read_csv(ROOT / "data" / "plan_validation.csv")
for k, lab in [("today", "Today's staffing"), ("plan", "recommended")]:
    p = val[val.plan.str.contains(lab, regex=False)]
    j = pd.DataFrame(nw[k])
    d_ot, d_c = abs(j.on_time.mean() - p.on_time_rate.mean()), abs(j.cost.mean() / p.labour_cost_aed.mean() - 1)
    pv = stats.ttest_ind(j.on_time, p.on_time_rate, equal_var=False).pvalue        # same rule as the scenario checks above
    check(f"Next week ({'optimised plan' if k == 'plan' else 'today' + chr(39) + 's staffing'}): JS vs Python on-time and cost", (d_ot < 0.02 or pv > 0.01) and d_c < 0.01,
          f"on-time JS {j.on_time.mean():.2%} vs Python {p.on_time_rate.mean():.2%} (Welch p = {pv:.2f}); cost Δ {d_c:.2%}")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
