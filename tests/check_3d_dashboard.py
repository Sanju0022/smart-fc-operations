"""Check the numbers embedded in Smart_FC_3D_Dashboard.html against the report files and the database.

Run:  python tests/check_3d_dashboard.py      (after python build_3d_dashboard.py)
"""
import base64
import json
import re
import sqlite3
import sys
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HTML = ROOT / "Smart_FC_3D_Dashboard.html"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


html = HTML.read_text(encoding="utf-8")
m = re.search(r"window\.FC_DATA = (\{.*?\});</script>", html, re.S)
D = json.loads(m.group(1).replace("<\\/", "</"))
size_mb = HTML.stat().st_size / 1e6
check("Single self-contained file, no external URLs in script/link tags",
      not re.search(r'<(script|link)[^>]+(src|href)=["\']https?:', html), f"{size_mb:.1f} MB")

# 1. every KPI table = Phase 2 CSVs
worst = 0.0
for name, rows in D["kpi"].items():
    a = pd.DataFrame(rows)
    b = pd.read_csv(ROOT / "reports" / "kpi_csv" / f"{name}.csv")[a.columns]
    num = [c for c in a.columns if pd.api.types.is_numeric_dtype(b[c])]
    txt = [c for c in a.columns if c not in num]
    assert all((a[c].astype(str) == b[c].astype(str)).all() for c in txt), name
    worst = max(worst, float(np.nanmax(np.abs(a[num].to_numpy(float) - b[num].to_numpy(float)))) if num else 0)
check(f"All {len(D['kpi'])} KPI tables = Phase 2 report CSVs", worst < 1e-9 and len(D["kpi"]) == len(list((ROOT / "sql").glob("*.sql"))),
      f"max difference {worst:.1e}")

# 2. scenarios = Phase 3 summary
sc = pd.DataFrame(D["scenarios"]); ref = pd.read_csv(ROOT / "reports" / "scenario_summary.csv").set_index("scenario").loc[sc.scenario]
d = max(abs(sc[c].to_numpy(float) - ref[c].to_numpy(float)).max() for c in sc.columns if c not in ("scenario", "name", "question", "change"))
check("Scenario values = Phase 3 scenario_summary.csv", d < 1e-9, f"max difference {d:.1e}")

# 3. hourly state used by the 3D scene = hourly_backlog KPI
hb = pd.read_csv(ROOT / "reports" / "kpi_csv" / "hourly_backlog.csv")
h = pd.DataFrame(D["hourly"])
d = max(abs(h[a] - hb[b]).max() for a, b in [("open", "open_orders"), ("pick", "pick_queue"), ("pack", "pack_queue"),
                                              ("sort", "sort_queue"), ("stage", "stage_queue"), ("staged", "staged_orders"), ("receive", "receive_queue"), ("stow", "stow_queue")])
check("3D queues per hour = sql/08_hourly_backlog.sql", d == 0 and len(h) == len(hb), f"{len(h)} hours, max difference {d}")

# 4. trucks straight from the database
con = sqlite3.connect(ROOT / "data" / "fc_baseline.db")
t0, t1 = D["meta"]["t0"], D["meta"]["t1"]
ot = pd.read_sql(f"select cutoff_min, packages from outbound_trucks where cutoff_min > {t0} and cutoff_min <= {t1}", con)
check("Carrier departures and parcels = outbound_trucks table", len(ot) == len(D["outbound"]) and
      sum(o["pkgs"] for o in D["outbound"]) == int(ot.packages.sum()), f"{len(ot)} departures, {int(ot.packages.sum()):,} parcels")
missed = sum(o["missed"] for o in D["outbound"]); ks = D["kpi"]["kpi_summary"][0]
check("Orders that missed trucks add up to the week's late orders", missed == ks["late_orders"], f"{missed} = {int(ks['late_orders'])}")

# 5. the task-log replay block (what every person, forklift, tote and parcel in the 3D view follows)
pack = D["replay"]; raw = zlib.decompress(base64.b64decode(pack["z"])); A = {}
for name, dt, n, off, sh in pack["head"]["arrays"]:
    w = np.dtype(dt).itemsize; b = np.frombuffer(raw, np.uint8, n * w, off)
    A[name] = (b.reshape(w, n).T.copy().view(dt).ravel() if sh else b.view(dt)).copy()
tk = pd.read_sql("select * from tasks order by start_min, task_id", con)
od = pd.read_sql("select * from orders order by order_id", con)
ca = pd.read_sql("select * from cartons order by carton_id", con)
wid = np.array([w["id"] for w in pack["head"]["workers"]])
stage = np.array(["pick", "pack", "sort", "receive", "stow", "stage"]); outc = np.array(["ok", "reject_pick_error", "repack", "damaged"])
same = (len(tk) == len(A["t_start"]) and (stage[A["t_stage"]] == tk.stage.to_numpy()).all() and (wid[A["t_worker"]] == tk.worker_id.to_numpy()).all()
        and (A["t_entity"] + 1 == tk.entity_id.to_numpy()).all() and (outc[A["t_outcome"]] == tk.outcome.to_numpy()).all()
        and (A["t_attempt"] == tk.attempt.to_numpy()).all() and ((A["t_kind"] == 1) == (tk.entity_type == "carton").to_numpy()).all())
dt_max = max(float(np.abs(A[a].astype(float) - tk[c].to_numpy()).max()) for a, c in [("t_queued", "queued_min"), ("t_start", "start_min"), ("t_end", "end_min")])
# times are float32 minutes: rounding grows with the run length (3 weeks: ~0.12 s); 0.5 s is far below anything visible
check("Replay block = tasks table: same task, worker, entity, outcome for every row; times within 0.5 s", same and dt_max < 0.5 / 60,
      f"{len(tk):,} tasks, largest time rounding {dt_max * 60:.3f} s")
pairs = [(A["t_queued"], tk.queued_min), (A["t_start"], tk.start_min), (A["t_end"], tk.end_min), (A["o_created"], od.created_min),
         (A["o_ready"], od.ready_min), (A["c_avail"], ca.available_min)]
cross = sum(int(((q.astype(float) <= np.floor(x.to_numpy() / 60) * 60) & (x.to_numpy() > np.floor(x.to_numpy() / 60) * 60)).sum()) for q, x in pairs)
exact = (A["o_promised"] == od.promised_cutoff_min.to_numpy()).all() and (A["o_ship"] == od.ship_min.to_numpy()).all() and (A["o_units"] == od.units.to_numpy()).all()
check("Time rounding never moves an event across an hour start; promised and ship times are exact", cross == 0 and exact, f"{cross} crossings")
hours = np.arange(t0, t1, 60.0)
cnt = lambda arr, t: np.searchsorted(np.sort(arr.astype(float)), t, "right")  # noqa: E731
dq = 0
for si, col in [(0, "pick_queue"), (1, "pack_queue"), (2, "sort_queue"), (3, "receive_queue"), (4, "stow_queue")]:
    m = A["t_stage"] == si
    dq = max(dq, int(np.abs(cnt(A["t_queued"][m], hours) - cnt(A["t_start"][m], hours) - hb[col].to_numpy()).max()))
dq = max(dq, int(np.abs(cnt(A["o_created"], hours) - cnt(A["o_ready"], hours) - hb.open_orders.to_numpy()).max()),
         int(np.abs(cnt(A["o_ready"], hours) - cnt(A["o_ship"], hours) - hb.staged_orders.to_numpy()).max()))
check(f"Counts rebuilt from the replay block = sql/08_hourly_backlog.sql ({len(hours)} hours x 7 queues)", dq == 0, f"max difference {dq}")
# order lines in the replay = order_items joined to the SKU locations (where each picker walks in 3D)
li = pd.read_sql("""select i.order_id, s.aisle, s.side, s.bay, s.level from order_items i join skus s using (sku_id)
                    order by i.order_id, i.line_no""", con)
code = ((li.aisle - 1) * 96 + (li.side == "R") * 48 + (li.bay - 1) * 4 + (li.level - 1)).to_numpy()
starts = np.concatenate([[0], np.cumsum(od.order_lines.to_numpy())])
check("Pick locations in the replay = order_items x skus (aisle, side, bay, level of every line)",
      (A["o_line_bin"] == code).all() and (A["o_line_start"] == starts).all() and (A["o_express"] == (od.order_priority == "express")).all(),
      f"{len(li):,} lines, {int(A['o_express'].sum()):,} express orders")
ws = pd.read_sql("select * from worker_shifts", con)
sh = pd.DataFrame(pack["head"]["shifts"])
check("Shifts in the replay = worker_shifts table", len(sh) == len(ws) and abs(sh.busy.sum() - ws.busy_min.sum()) < 1 and int(sh.tasks.sum()) == len(tk),
      f"{len(sh)} shifts, {int(sh.tasks.sum()):,} tasks")
it = pd.read_sql("select truck_id, dock_start_min, dock_end_min from inbound_trucks", con)
ok = len(it) == len(pack["head"]["inbound"])
for door in range(D["meta"]["dock_doors"]):   # no two trucks at one door at the same time
    tr = sorted((x["ds"], x["de"]) for x in pack["head"]["inbound"] if x["door"] == door)
    ok &= all(tr[i][1] <= tr[i + 1][0] + 1e-6 for i in range(len(tr) - 1))
check("Inbound trucks: all present, never two at one door", ok, f"{len(pack['head']['inbound'])} trucks on {D['meta']['dock_doors']} doors")

# 6. what-if lab presets = the Python scenario configs; forecast and plan = Phase 6 outputs
from fc_sim import FCConfig  # noqa: E402
from fc_sim import forecast as F  # noqa: E402
from fc_sim import optimiser as O  # noqa: E402
from fc_sim import scenarios as SC  # noqa: E402
from fc_sim.replay import js_config  # noqa: E402
norm = lambda d: json.loads(json.dumps(d))  # noqa: E731
W = {w["id"]: w for w in D["lab"]["worlds"]}
def lab_week(sid):
    c = SC.make_config(sid, 42); c.start_date, c.measure_days = "2026-11-01", 7; return c
ok = all({**W["this"]["base"], **p["cfg"]} == norm(js_config(lab_week(p["id"]))) for p in W["this"]["presets"])
check(f"Lab presets (normal week) = the {len(SC.SCENARIOS)} Phase 3 scenario configs", ok and len(W["this"]["presets"]) == len(SC.SCENARIOS))
S6 = json.load(open(ROOT / "data" / "forecast_optimise_summary.json"))
dm = F.next_week_day_multipliers(S6["true_next_week_level"])
rec = S6["plans"][S6["recommended_basis"]]["counts"]
n2 = next(p for p in W["next"]["presets"] if p["id"] == "N2")
check("Lab presets (next week) = Phase 6 demand and the recommended roster",
      W["next"]["base"] == norm(js_config(O.next_week_config(42, dm, None))) and {**W["next"]["base"], **n2["cfg"]} == norm(js_config(O.next_week_config(42, dm, rec))))
fut = pd.read_csv(ROOT / "data" / "forecast_next_week.csv").groupby("date")[["forecast", "upper", "actual"]].sum()
fd = pd.DataFrame(D["forecast"]["daily"]).set_index("date")
d = float(np.abs(fd[["forecast", "upper", "actual"]].to_numpy() - fut.loc[fd.index].to_numpy()).max())
check("Forecast chart = data/forecast_next_week.csv; staffing chart = recommended plan", d < 0.01 and D["plan"]["counts"] == rec
      and D["forecast"]["best_model"] == S6["best_model"] and D["plan"]["comparison"] == S6["comparison"], f"max difference {d:.3f} orders/day")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
