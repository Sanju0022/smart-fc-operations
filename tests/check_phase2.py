"""Phase 2 check: recompute every SQL KPI with independent pandas code and compare.

Run:  python tests/check_phase2.py
For each KPI table it prints the largest absolute difference between SQL and pandas.
PASS means every value matches within 1e-6.
"""
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fc_sim.kpis import run_all_kpis  # noqa: E402

DB = ROOT / "data" / "fc_baseline.db"
TOL = 1e-6

con = sqlite3.connect(DB)
rd = lambda t: pd.read_sql(f"select * from {t}", con)  # noqa: E731
orders, tasks, cartons = rd("orders"), rd("tasks"), rd("cartons")
shifts, trucks, out_trucks, meta = rd("worker_shifts"), rd("inbound_trucks"), rd("outbound_trucks"), rd("run_meta")
cfg = json.loads(meta.config_json[0])
t0 = cfg["warmup_days"] * 1440.0
t1 = (cfg["warmup_days"] + cfg["measure_days"]) * 1440.0
start = pd.Timestamp(meta.start_date[0])


def p_nearest(x, q=0.9):
    x = np.sort(np.asarray(x, float))
    return x[int(np.ceil(q * len(x))) - 1]


o = orders[orders.is_measured == 1]
c = cartons[cartons.is_measured == 1]
s = shifts[shifts.is_measured == 1]
mt = pd.concat([
    tasks[(tasks.entity_type == "order") & tasks.entity_id.isin(o.order_id)],
    tasks[(tasks.entity_type == "carton") & tasks.entity_id.isin(c.carton_id)],
])
pd_ = {}

# 1 summary
paid_h = (s.scheduled_min + s.overtime_min).sum() / 60
cts = ((o.ship_min - o.created_min) / 60).dropna()
pd_["kpi_summary"] = pd.DataFrame([{
    "orders": len(o), "units": o.units.sum(), "on_time_rate": o.on_time.mean(),
    "late_orders": (1 - o.on_time).sum(), "avg_click_to_ship_h": cts.mean(),
    "p90_click_to_ship_h": p_nearest(cts), "avg_click_to_ready_h": ((o.ready_min - o.created_min) / 60).mean(),
    "pick_accuracy": 1 - o.had_pick_error.mean(), "pack_first_pass_yield": 1 - o.had_pack_defect.mean(),
    "carton_damage_rate": c.damaged.mean(),
    "avg_dock_to_stock_h": ((c.stowed_min - c.arrival_min) / 60)[c.damaged == 0].mean(),
    "paid_labor_hours": paid_h, "labor_cost_aed": paid_h * cfg["hourly_rate_aed"],
    "labor_cost_per_order_aed": paid_h * cfg["hourly_rate_aed"] / len(o),
    "units_per_paid_hour": o.units.sum() / paid_h,
}])

# 2 daily service
pd_["daily_service"] = o.assign(cs=(o.ship_min - o.created_min) / 60, cr=(o.ready_min - o.created_min) / 60) \
    .groupby("order_date").agg(orders=("order_id", "size"), units=("units", "sum"), on_time_rate=("on_time", "mean"),
                               late_orders=("on_time", lambda v: (1 - v).sum()),
                               avg_click_to_ship_h=("cs", "mean"), avg_click_to_ready_h=("cr", "mean")).reset_index()

# 3 cut-off performance
wave = pd.to_datetime(o.promised_cutoff_ts).dt.strftime("%H:%M")
pd_["cutoff_performance"] = o.assign(promised_wave=wave, sl=(o.promised_cutoff_min - o.ready_min) / 60) \
    .groupby("promised_wave").agg(orders=("order_id", "size"), on_time_rate=("on_time", "mean"),
                                  late_orders=("on_time", lambda v: (1 - v).sum()), avg_slack_h=("sl", "mean")).reset_index()

# 4 lateness
cut = np.sort(out_trucks.cutoff_min.values)
late = o[o.on_time == 0]
tl = np.searchsorted(cut, late.ship_min.values, "right") - np.searchsorted(cut, late.promised_cutoff_min.values, "right")
pd_["lateness"] = late.assign(trucks_late=tl, hl=(late.ship_min - late.promised_cutoff_min) / 60) \
    .groupby("trucks_late").agg(orders=("order_id", "size"), avg_hours_late=("hl", "mean")).reset_index()

# 5 stage times
order_st = ["receive", "stow", "pick", "pack", "sort", "stage"]
pd_["stage_times"] = pd.DataFrame([{
    "stage": st, "tasks": len(g), "avg_wait_min": g.wait_min.mean(), "p90_wait_min": p_nearest(g.wait_min),
    "max_wait_min": g.wait_min.max(), "avg_touch_min": g.duration_min.mean()}
    for st in order_st for g in [mt[mt.stage == st]]])

# 6 throughput
days = range(cfg["warmup_days"], cfg["warmup_days"] + cfg["measure_days"])
shp = orders.assign(d=(orders.ship_min // 1440).astype(int)).groupby("d").agg(n=("order_id", "size"), u=("units", "sum"))
stw = cartons.dropna(subset=["stowed_min"]).assign(d=lambda x: (x.stowed_min // 1440).astype(int)).groupby("d").size()
pd_["throughput_daily"] = pd.DataFrame([{
    "work_date": (start + pd.Timedelta(days=d)).strftime("%Y-%m-%d"),
    "orders_shipped": shp.n.get(d, 0), "units_shipped": shp.u.get(d, 0), "cartons_stowed": stw.get(d, 0)} for d in days])

# 7 labour
tj = tasks.drop(columns=["shift"]).merge(s[["worker_id", "shift_day", "role", "shift", "scheduled_end_min"]], on=["worker_id", "shift_day"])
tj["in_shift"] = np.minimum(tj.end_min, tj.scheduled_end_min) - tj.start_min
tj = tj.merge(orders[["order_id", "units"]], left_on="entity_id", right_on="order_id", how="left")
tj["items"] = np.where(tj.entity_type == "order", tj.units, 1)
rows = []
for role in order_st:
    for sh in sorted(list(s.loc[s.role == role, "shift"].unique()) + ["ALL"]):  # same order as SQL
        ss = s[(s.role == role) & ((s["shift"] == sh) | (sh == "ALL"))]
        tt = tj[(tj.role == role) & ((tj["shift"] == sh) | (sh == "ALL"))]
        rows.append({"role": role, "shift": sh, "headcount": ss.worker_id.nunique(),
                     "scheduled_hours": ss.scheduled_min.sum() / 60, "overtime_hours": ss.overtime_min.sum() / 60,
                     "available_hours": ss.available_min.sum() / 60, "break_hours": ss.break_min.sum() / 60,
                     "absent_shifts": int((ss.present == 0).sum()), "rostered_shifts": len(ss),
                     "busy_hours": tt.in_shift.sum() / 60, "utilization": tt.in_shift.sum() / ss.available_min.sum(),
                     "tasks": len(tt), "items": tt["items"].sum(),
                     "item_type": "cartons" if role in ("receive", "stow") else "units",
                     "items_per_paid_hour": tt["items"].sum() / ((ss.scheduled_min.sum() + ss.overtime_min.sum()) / 60)})
pd_["labor_utilization"] = pd.DataFrame(rows)


# 8 hourly backlog (vectorised interval counting)
def count_open(lo, hi, t):  # number of intervals with lo <= t < hi (no end yet = still open)
    lo, hi = lo.to_numpy(float), hi.fillna(np.inf).to_numpy(float)
    keep = ~np.isnan(lo)
    return ((lo[keep][None, :] <= t[:, None]) & (hi[keep][None, :] > t[:, None])).sum(1)


hrs = np.arange(t0, t1, 60.0)
hb = pd.DataFrame({"hour_min": hrs,
                   "hour_ts": [(start + pd.Timedelta(minutes=int(h))).strftime("%Y-%m-%d %H:%M:%S") for h in hrs]})
hb["open_orders"] = count_open(orders.created_min, orders.ready_min, hrs)
for st in ["pick", "pack", "sort", "stage"]:
    k = tasks[tasks.stage == st]
    hb[f"{st}_queue"] = count_open(k.queued_min, k.start_min, hrs)
hb["staged_orders"] = count_open(orders.ready_min, orders.ship_min, hrs)
for st in ["receive", "stow"]:
    k = tasks[tasks.stage == st]
    hb[f"{st}_queue"] = count_open(k.queued_min, k.start_min, hrs)
pd_["hourly_backlog"] = hb

# 9 quality
ot = tasks[tasks.entity_type == "order"].merge(o[["order_id", "had_pick_error"]], left_on="entity_id", right_on="order_id")
rw = ot.outcome.isin(["reject_pick_error", "repack"]) | ((ot.stage == "pick") & (ot.attempt == 1) & (ot.had_pick_error == 1))
pd_["quality"] = pd.DataFrame([{
    "orders": len(o), "pick_errors": o.had_pick_error.sum(), "pick_accuracy": 1 - o.had_pick_error.mean(),
    "pack_defects": o.had_pack_defect.sum(), "pack_first_pass_yield": 1 - o.had_pack_defect.mean(),
    "perfect_order_rate": ((o.had_pick_error == 0) & (o.had_pack_defect == 0)).mean(),
    "cartons": len(c), "damaged_cartons": c.damaged.sum(), "carton_damage_rate": c.damaged.mean(),
    "rework_minutes": ot.duration_min[rw].sum(), "outbound_task_minutes": ot.duration_min.sum(),
    "rework_share": ot.duration_min[rw].sum() / ot.duration_min.sum()}])

# 10 inbound
tr = trucks[trucks.is_measured == 1]
good = c[c.damaged == 0].assign(h=lambda x: (x.stowed_min - x.arrival_min) / 60)
pd_["inbound_daily"] = pd.DataFrame([{
    "arrival_date": (start + pd.Timedelta(days=int(d))).strftime("%Y-%m-%d"), "trucks": len(g),
    "cartons": g.cartons.sum(), "damaged_cartons": c[c.sim_day == d].damaged.sum(),
    "avg_dock_wait_min": (g.dock_start_min - g.arrival_min).mean(),
    "max_dock_wait_min": (g.dock_start_min - g.arrival_min).max(), "avg_unload_min": g.unload_min.mean(),
    "avg_dock_to_stock_h": good[good.sim_day == d].h.mean(),
    "p90_dock_to_stock_h": p_nearest(good[good.sim_day == d].h)} for d, g in tr.groupby("sim_day")])

# 11 bottleneck
lab = pd_["labor_utilization"].query("shift == 'ALL'").set_index("role")
bn = []
for st in order_st:
    k = tasks[tasks.stage == st]
    q = count_open(k.queued_min, k.start_min, hrs)
    bn.append({"stage": st, "utilization": lab.utilization[st], "avg_wait_min": mt[mt.stage == st].wait_min.mean(),
               "avg_hourly_queue": q.mean(), "peak_hourly_queue": q.max()})
bn = pd.DataFrame(bn).sort_values("utilization", ascending=False).reset_index(drop=True)
bn["utilization_rank"] = np.arange(1, len(bn) + 1)
pd_["bottleneck"] = bn

# 13 safety and people (breaks, 5-hour rule, overtime, absence, new hires)
lim = cfg["max_continuous_work_min"]
brk = rd("breaks"); brk = brk[brk.is_measured == 1]
sp = []
for role in order_st:
    ss = s[s.role == role]; pp = ss[ss.present == 1]
    nh = pp[pp.new_hire == 1]
    sp.append({"role": role, "rostered_shifts": len(ss), "absent_shifts": int((ss.present == 0).sum()),
               "absence_rate": (ss.present == 0).mean(), "worked_shifts": len(pp), "new_hire_shifts": int(pp.new_hire.sum()),
               "avg_new_hire_speed_mult": nh.speed_mult.mean() if len(nh) else np.nan,
               "avg_break_min": pp.break_min.mean(), "avg_break_delay_min": brk[brk.role == role].delay_min.mean(),
               "avg_longest_stretch_min": pp.max_stretch_min.mean(), "max_longest_stretch_min": pp.max_stretch_min.max(),
               "break_compliance": ((pp.max_stretch_min <= lim + 1e-9) & (pp.break_min >= 60)).mean(),
               "avg_overtime_min": pp.overtime_min.mean(), "shifts_over_2h_overtime": int((pp.overtime_min > 120).sum())})
pd_["safety_people"] = pd.DataFrame(sp)

# 14 equipment (sorter jams)
ev = rd("equipment_events"); ev = ev[(ev.equipment == "sorter") & (ev.is_measured == 1)]
run_h = (cfg["sorter_hours"][1] - cfg["sorter_hours"][0]) / 60 * cfg["measure_days"]
down_h = ev.duration_min.sum() / 60
pd_["equipment"] = pd.DataFrame([{"equipment": "sorter", "jams": len(ev), "jams_per_day": len(ev) / cfg["measure_days"],
                                   "downtime_hours": down_h, "mean_time_to_clear_min": ev.duration_min.mean(),
                                   "running_hours_planned": run_h, "availability": 1 - down_h / run_h,
                                   "mean_running_hours_between_jams": (run_h - down_h) / len(ev) if len(ev) else np.nan,
                                   "sort_associate_hours_blocked": s[s.role == "sort"].blocked_min.sum() / 60}])

# 12 service by order priority
fp = tasks[(tasks.stage == "pick") & (tasks.attempt == 1)].set_index("entity_id")
pr = []
for k, g in o.sort_values("order_priority").groupby("order_priority"):
    pr.append({"order_priority": k, "orders": len(g), "units": g.units.sum(), "on_time_rate": g.on_time.mean(),
               "late_orders": (1 - g.on_time).sum(), "avg_click_to_ready_h": ((g.ready_min - g.created_min) / 60).mean(),
               "avg_click_to_ship_h": ((g.ship_min - g.created_min) / 60).mean(),
               "avg_promised_lead_h": ((g.promised_cutoff_min - g.created_min) / 60).mean(),
               "avg_pick_wait_min": fp.wait_min.reindex(g.order_id).mean()})
pd_["priority_service"] = pd.DataFrame(pr)

# ---- extra: an overloaded run (demand +30%): orders never shipped count as late, hourly counts still exact
from fc_sim import FCSimulation, build_tables  # noqa: E402
from fc_sim.kpis import run_kpi  # noqa: E402
from fc_sim.scenarios import make_config  # noqa: E402
from fc_sim.storage import load_into  # noqa: E402
tb = build_tables(FCSimulation(make_config("S18", 42)).run())
with sqlite3.connect(":memory:") as c2:
    load_into(c2, tb)
    k2, h2 = run_kpi(c2, "kpi_summary").iloc[0], run_kpi(c2, "hourly_backlog")
o2 = tb["orders"]; m2 = o2[o2.is_measured == 1]; tk2 = tb["tasks"]
late_true = int(((m2.ship_min.isna()) | (m2.ship_min > m2.promised_cutoff_min)).sum())
hrs2 = h2.hour_min.to_numpy()
dh = max(int(np.abs(count_open(o2.created_min, o2.ready_min, hrs2) - h2.open_orders).max()),
         int(np.abs(count_open(o2.ready_min, o2.ship_min, hrs2) - h2.staged_orders).max()),
         int(np.abs(count_open(tk2[tk2.stage == "pick"].queued_min, tk2[tk2.stage == "pick"].start_min, hrs2) - h2.pick_queue).max()))
extra_ok = m2.on_time.notna().all() and int(k2.late_orders) == late_true and dh == 0
print(f"Overloaded run (S18, seed 42): {int(m2.ship_min.isna().sum()):,} orders never shipped -> counted late; "
      f"late {int(k2.late_orders):,} = {late_true:,}; hourly max difference {dh}  {'PASS' if extra_ok else 'FAIL'}")

# ---- compare ----------------------------------------------------------------
sql = run_all_kpis(DB)
ok_all = True
print(f"{'KPI table':22s} {'rows':>5s} {'max |SQL - pandas|':>20s}  result")
for name, a in sql.items():
    b = pd_[name]
    a, b = a.reset_index(drop=True), b.reset_index(drop=True)[a.columns]
    same_shape = a.shape == b.shape
    num = [col for col in a.columns if pd.api.types.is_numeric_dtype(a[col])]
    txt = [col for col in a.columns if col not in num]
    diff = float(np.nanmax(np.abs(a[num].to_numpy(float) - b[num].to_numpy(float)))) if num and same_shape else np.inf
    txt_ok = same_shape and all((a[col].astype(str) == b[col].astype(str)).all() for col in txt)
    ok = same_shape and txt_ok and diff <= TOL
    ok_all &= ok
    print(f"{name:22s} {len(a):5d} {diff:20.2e}  {'PASS' if ok else 'FAIL'}")

ok_all &= bool(extra_ok)
print("\nAll KPI tables match." if ok_all else "\nSome KPI tables differ — see above.")
sys.exit(0 if ok_all else 1)
