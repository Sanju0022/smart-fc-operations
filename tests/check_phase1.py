"""Phase 1 checks: is the simulated data internally consistent and reproducible?

Run:  python tests/check_phase1.py
Each check prints PASS or FAIL with the numbers behind it.
"""
import hashlib
import sqlite3
import sys
from pathlib import Path

import heapq

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fc_sim import FCConfig, FCSimulation, build_tables  # noqa: E402

DB = Path(__file__).resolve().parents[1] / "data" / "fc_baseline.db"
EPS = 1e-9
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


def table_hash(tables):
    h = hashlib.sha256()
    for name in ["orders", "order_items", "skus", "tasks", "cartons", "inbound_trucks", "worker_shifts", "outbound_trucks"]:
        h.update(pd.util.hash_pandas_object(tables[name], index=False).values.tobytes())
    return h.hexdigest()[:16]


con = sqlite3.connect(DB)
q = lambda s: pd.read_sql(s, con)  # noqa: E731
orders, tasks = q("select * from orders"), q("select * from tasks")
cartons, shifts = q("select * from cartons"), q("select * from worker_shifts")
cfg = FCConfig(seed=int(q("select seed from run_meta")["seed"][0]))

# 1. Flow conservation — outbound
unshipped = orders["ship_min"].isna().sum()
check("Every order is shipped by end of run", unshipped == 0, f"{len(orders):,} orders, {unshipped} unshipped")
shipped_on_trucks = q("select sum(packages) n from outbound_trucks")["n"][0]
check("Packages on trucks = orders shipped", shipped_on_trucks == len(orders),
      f"{shipped_on_trucks:,} vs {len(orders):,}")

# 2. Flow conservation — inbound
stowed = cartons["stowed_min"].notna().sum()
damaged = cartons["damaged"].sum()
check("Cartons in = stowed + damaged", stowed + damaged == len(cartons),
      f"{len(cartons):,} = {stowed:,} + {damaged:,}")
check("No damaged carton was stowed", cartons.loc[cartons.damaged == 1, "stowed_min"].isna().all())

# 3. Task timestamps ordered
bad = ((tasks.queued_min > tasks.start_min + EPS) | (tasks.start_min > tasks.end_min + EPS)).sum()
check("Every task: queued <= start <= end", bad == 0, f"{bad} bad rows of {len(tasks):,}")

# 4. Stage order for each order (pick -> pack -> sort -> stage, rework allowed)
ot = tasks[tasks.entity_type == "order"].sort_values(["entity_id", "start_min"])
seqs = ot.groupby("entity_id")["stage"].agg(lambda s: ">".join(s))
allowed = {"pick>pack>sort>stage", "pick>pack>pack>sort>stage", "pick>pack>pick>pack>sort>stage",
           "pick>pack>pick>pack>pack>sort>stage"}   # stage = move into the truck lane (Phase 9); rework only before sort
odd = (~seqs.isin(allowed)).sum()
check("Order stage sequences are valid", odd == 0, f"{seqs.value_counts().to_dict()}")
overlap = (ot.groupby("entity_id")["start_min"].shift(-1) < ot["end_min"] - EPS).sum()
check("No order is in two stages at once", overlap == 0, f"{overlap} overlaps")

o = orders.set_index("order_id")
first_pick = ot[ot.stage == "pick"].groupby("entity_id")["queued_min"].min()
check("Pick queue entered at order release",
      (abs(first_pick - o.loc[first_pick.index, "released_min"]) < EPS).all())
rel = cfg.release_interval_min
exp_rel = np.ceil(o.created_min / rel - 1e-9) * rel
check(f"Release = next {rel}-minute wave, never before the order", (abs(o.released_min - exp_rel) < EPS).all()
      and (o.released_min >= o.created_min - EPS).all(), f"average release wait {(o.released_min - o.created_min).mean():.1f} min")
cut = np.array(sorted(d * 1440 + m for d in range(cfg.total_days + 1) for m in cfg.cutoffs_min))
lead = np.where(o.order_priority == "express", cfg.express_lead_time_min, cfg.min_lead_time_min)
exp_prom = cut[np.searchsorted(cut, o.created_min.to_numpy() + lead - 1e-9)]
check("Promised truck = first cut-off >= order time + lead (express 1.5 h, standard 2.5 h)",
      (abs(o.promised_cutoff_min.to_numpy() - exp_prom) < EPS).all())
check("ready <= ship for all orders", (o.ready_min <= o.ship_min + EPS).all())

# 5. Rework counts match the drawn quality flags
repicks = ot[(ot.stage == "pick") & (ot.attempt == 2)].shape[0]
repacks = ot[(ot.stage == "pack") & (ot.outcome == "repack")].shape[0]
check("Re-picks = orders with a pick error", repicks == o.had_pick_error.sum(),
      f"{repicks} vs {int(o.had_pick_error.sum())}")
check("Repacks = orders with a pack defect", repacks == o.had_pack_defect.sum(),
      f"{repacks} vs {int(o.had_pack_defect.sum())}")

# 6. On-time flag follows its definition
calc = (o.ship_min <= o.promised_cutoff_min + EPS).astype(int)
check("on_time = ship <= promised cut-off", (calc == o.on_time).all())
check("Ship times are real truck cut-offs",
      o.ship_min.isin(q("select cutoff_min from outbound_trucks")["cutoff_min"]).all())

# 7. Workers: one task at a time, start only inside their shift
wt = tasks.sort_values(["worker_id", "start_min"])
w_overlap = (wt.groupby("worker_id")["start_min"].shift(-1) < wt["end_min"] - EPS).sum()
check("No worker does two tasks at once", w_overlap == 0, f"{w_overlap} overlaps")
m = tasks.merge(shifts[["worker_id", "shift_day", "scheduled_start_min", "scheduled_end_min"]],
                on=["worker_id", "shift_day"])
outside = ((m.start_min < m.scheduled_start_min - EPS) | (m.start_min > m.scheduled_end_min + EPS)).sum()
check("Tasks start inside the worker's shift", outside == 0, f"{outside} outside")
busy = tasks.groupby(["worker_id", "shift_day"])["duration_min"].sum()
logged = shifts.set_index(["worker_id", "shift_day"])["busy_min"]
check("Shift busy time = sum of task durations", (abs(busy - logged.loc[busy.index]) < 1e-6).all())
util = shifts.busy_min / shifts.scheduled_min
check("Busy time never exceeds shift + overtime",
      ((shifts.busy_min <= shifts.scheduled_min + shifts.overtime_min + 1e-6)).all(),
      f"max utilisation {util.max():.3f}, max overtime {shifts.overtime_min.max():.1f} min")

# 8. Headcount matches config
hc = shifts[shifts.shift_day == 0].groupby(["role", "shift"]).size().to_dict()
exp = {(r, s): n for r, d in cfg.headcount.items() for s, n in d.items()}
check("Headcount per role/shift matches config", hc == exp)

# 8b. Priority rule: a worker always takes the most urgent waiting task
#     (earliest promised truck, then express, then oldest order). Ties at the same instant are allowed.
okey = o[["promised_cutoff_min", "order_priority", "created_min"]].copy()
okey["ex"] = (okey.order_priority != "express").astype(int)
viol = 0
for st in ("pick", "pack", "sort", "stage"):
    tt = ot[ot.stage == st].join(okey, on="entity_id")
    keys = list(zip(tt.promised_cutoff_min, tt.ex, tt.created_min))
    qd, sd, ids = tt.queued_min.to_numpy(), tt.start_min.to_numpy(), np.arange(len(tt))
    by_q, by_s = ids[np.argsort(qd, kind="stable")], ids[np.argsort(sd, kind="stable")]
    # tasks that start at the same instant are one batch (several workers taking work at once, e.g. at shift start):
    # a violation = a more urgent order that was already waiting is STILL waiting after that instant
    heap, done, j, g = [], np.zeros(len(tt), bool), 0, 0
    while g < len(by_s):
        h = g
        while h + 1 < len(by_s) and sd[by_s[h + 1]] <= sd[by_s[g]] + EPS:
            h += 1
        batch = by_s[g:h + 1]
        while j < len(by_q) and qd[by_q[j]] <= sd[by_s[g]] + EPS:
            heapq.heappush(heap, (keys[by_q[j]], by_q[j])); j += 1
        done[batch] = True
        while heap and done[heap[0][1]]:
            heapq.heappop(heap)
        for i in batch:
            if heap and heap[0][0] < keys[i] and qd[heap[0][1]] < sd[i] - EPS:
                viol += 1
        g = h + 1
check("Workers always take the most urgent waiting order (earliest truck, express first, oldest)", viol == 0,
      f"{viol} violations in {len(ot):,} order tasks")
ex = o[o.order_priority == "express"]
check("Express share of orders close to the assumption", abs(len(ex) / len(o) - cfg.express_share) < 0.01,
      f"{len(ex) / len(o):.2%} vs {cfg.express_share:.0%}")

# 8c. Order lines, SKUs and storage locations
items, skus = q("select * from order_items"), q("select * from skus")
agg = items.merge(skus, on="sku_id").assign(w=lambda d: d.quantity * d.weight_kg).groupby("order_id").agg(
    u=("quantity", "sum"), n=("line_no", "count"), w=("w", "sum"), z=("zone", lambda x: x.iloc[0] if x.nunique() == 1 else "MULTI"))
agg = agg.loc[o.index]
check("Order lines add up: units, line count, weight and zone", (agg.u == o.units).all() and (agg.n == o.order_lines).all()
      and (abs(agg.w - o.total_weight_kg) < 1e-2).all() and (agg.z == o.warehouse_zone).all(), f"{len(items):,} lines")
check("Each SKU in one location; no duplicate SKU within an order",
      skus.sku_id.is_unique and not items.duplicated(["order_id", "sku_id"]).any())
avg_bay = skus.groupby("velocity_class").bay.mean()
check("ABC slotting: fast movers (A) sit nearer the pick induction than slow movers (C)", avg_bay["A"] > avg_bay["C"],
      f"average bay A {avg_bay['A']:.1f} vs C {avg_bay['C']:.1f} (bay {cfg.n_bays} = next to induction)")

# 8d. Schema: keys and constraints are enforced by the database
fk = con.execute("PRAGMA foreign_key_check").fetchall()
pk_ok = all(con.execute(f"SELECT COUNT(*) = COUNT(DISTINCT {k}) FROM {t}").fetchone()[0]
            for t, k in [("orders", "order_id"), ("tasks", "task_id"), ("cartons", "carton_id"), ("skus", "sku_id"),
                         ("outbound_trucks", "truck_id"), ("inbound_trucks", "truck_id"), ("workers", "worker_id"),
                         ("order_items", "order_id || '-' || line_no"), ("worker_shifts", "worker_id || '-' || shift_day")])
orphans = int(q("""select (select count(*) from tasks t where entity_type='order' and not exists (select 1 from orders o where o.order_id=t.entity_id))
                 + (select count(*) from tasks t where entity_type='carton' and not exists (select 1 from cartons c where c.carton_id=t.entity_id)) n""").n[0])
check("Primary keys unique, foreign keys valid, every task points to a real order/carton", pk_ok and not fk and orphans == 0,
      f"{len(fk)} FK errors, {orphans} orphan tasks")
mem = sqlite3.connect(":memory:"); mem.executescript((Path(__file__).resolve().parents[1] / "database" / "schema.sql").read_text())
rejected = 0
for bad_sql in ["INSERT INTO tasks VALUES (1,'order',1,'pick',1,'ok','X','A',0,5,4,6,0,1,'','','')",       # start before queued
                "INSERT INTO orders (order_id, created_min, units) VALUES (1, 10, 0)",                         # zero units
                "INSERT INTO order_items VALUES (99, 1, 1, 1)"]:                                                # unknown order (FK)
    try:
        mem.execute(bad_sql)
    except sqlite3.IntegrityError:
        rejected += 1
check("Database rejects impossible rows (start before queue, zero units, unknown order)", rejected == 3, f"{rejected}/3 rejected")
n_meas = int(o.is_measured.sum())
check("Dataset size in the 50,000-100,000 order target (measured window)", 50000 <= n_meas <= 100000,
      f"{n_meas:,} orders, {q('select measured_from, measured_to from run_meta').values.tolist()[0]}")

# 9. Reproducibility
t1 = table_hash(build_tables(FCSimulation(FCConfig(seed=cfg.seed)).run()))
t2 = table_hash(build_tables(FCSimulation(FCConfig(seed=cfg.seed)).run()))
t3 = table_hash(build_tables(FCSimulation(FCConfig(seed=cfg.seed + 1)).run()))
check("Same seed -> identical data", t1 == t2, f"{t1} vs {t2}")
check("Different seed -> different data", t1 != t3)

# 10. Common random numbers: staffing change keeps demand identical
alt = FCConfig(seed=cfg.seed)
alt.headcount["pick"]["B"] += 2
s_alt = FCSimulation(alt).run()
same_demand = all(s_alt.orders[i]["created_min"] == o.loc[i, "created_min"] and s_alt.orders[i]["units"] == o.loc[i, "units"]
                  and s_alt.orders[i]["order_priority"] == o.loc[i, "order_priority"] for i in o.index)
check("Changing staffing does not change demand (fair scenario comparison)", same_demand)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
