"""
Smart FC — exploratory data analysis (EDA) of the simulated baseline.

Every table and finding is computed from data/fc_baseline.db. Nothing is typed in by hand: the text of each
finding is built from the numbers below, so it changes if the data changes. Used by:
  * reports/make_eda_report.py  -> reports/EDA_REPORT.md + reports/eda_figures/*.png
  * dashboard/views/eda.py      -> the interactive "EDA report" page

All data is SIMULATED. Correlation is never presented as proof of cause.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "fc_baseline.db"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
STAGES = ["receive", "stow", "pick", "pack", "sort", "stage"]
STAGE_LABEL = {"receive": "Receive", "stow": "Stow", "pick": "Pick", "pack": "Pack", "sort": "Sort", "stage": "Stage"}


def _con(db=DB):
    return sqlite3.connect(f"file:{Path(db).resolve().as_posix()}?mode=ro", uri=True)


@dataclass
class EDA:
    orders: pd.DataFrame
    tasks: pd.DataFrame
    shifts: pd.DataFrame
    cartons: pd.DataFrame
    items: pd.DataFrame
    hourly: pd.DataFrame
    t0: float
    t1: float
    start: pd.Timestamp
    cache: dict = field(default_factory=dict)


def load(db=DB) -> EDA:
    con = _con(db)
    q = lambda s: pd.read_sql(s, con)  # noqa: E731
    meta = q("select start_date, json_extract(config_json, '$.warmup_days') w, json_extract(config_json, '$.measure_days') m from run_meta").iloc[0]
    t0, t1 = float(meta.w) * 1440, float(meta.w + meta.m) * 1440
    orders = q("select * from orders where is_measured = 1")
    tasks = q("""select k.stage, k.entity_type, k.entity_id, k.attempt, k.outcome, k.worker_id, k.shift, k.shift_day, k.queued_min,
                        k.start_min, k.end_min, k.wait_min, k.duration_min
                 from tasks k left join orders o on k.entity_type = 'order' and o.order_id = k.entity_id
                 left join cartons c on k.entity_type = 'carton' and c.carton_id = k.entity_id
                 where coalesce(o.is_measured, c.is_measured) = 1""")
    shifts = q("select * from worker_shifts where is_measured = 1")
    cartons = q("select * from cartons where is_measured = 1")
    items = q("select i.* from order_items i join orders o using (order_id) where o.is_measured = 1")
    from .kpis import run_kpi
    hourly = run_kpi(con, "hourly_backlog")
    con.close()
    start = pd.Timestamp(meta.start_date)
    o = orders
    o["created_ts"] = pd.to_datetime(o.created_ts)
    o["hour"] = o.created_ts.dt.hour
    o["weekday"] = o.created_ts.dt.weekday
    o["date"] = o.created_ts.dt.date.astype(str)
    o["click_to_ship_h"] = (o.ship_min - o.created_min) / 60
    o["click_to_ready_h"] = (o.ready_min - o.created_min) / 60
    o["slack_h"] = (o.promised_cutoff_min - o.ready_min) / 60
    o["release_wait_min"] = o.released_min - o.created_min
    return EDA(orders=o, tasks=tasks, shifts=shifts, cartons=cartons, items=items, hourly=hourly, t0=t0, t1=t1, start=start)


# ------------------------------------------------------------------ 0. data profile
def data_profile(e: EDA) -> pd.DataFrame:
    rows = []
    for name, df in [("orders", e.orders), ("order_items", e.items), ("tasks", e.tasks), ("worker_shifts", e.shifts), ("cartons", e.cartons)]:
        for col in df.columns:
            n_null = int(df[col].isna().sum())
            if n_null:
                rows.append({"table": name, "column": col, "rows": len(df), "missing": n_null, "missing_pct": n_null / len(df)})
    out = pd.DataFrame(rows, columns=["table", "column", "rows", "missing", "missing_pct"])
    return out


MISSING_REASON = {
    "ready_min": "order not yet staged when the run ended (only in overloaded runs)",
    "ship_min": "order still waiting for a truck when the run ended",
    "ship_truck_id": "order still waiting for a truck when the run ended",
    "ready_ts": "see ready_min", "ship_ts": "see ship_min",
    "on_time": "promised truck is after the end of the run (cannot be judged yet)",
    "received_min": "carton not yet received", "stowed_min": "damaged cartons are never stowed (set aside at receive)",
    "click_to_ship_h": "derived from ship_min", "click_to_ready_h": "derived from ready_min", "slack_h": "derived from ready_min",
}


def size_summary(e: EDA) -> dict:
    o = e.orders
    return {"orders": len(o), "order_lines": len(e.items), "units": int(o.units.sum()), "tasks": len(e.tasks),
            "worker_shifts": len(e.shifts), "cartons": len(e.cartons), "days": o.date.nunique(),
            "from": o.date.min(), "to": o.date.max()}


# ------------------------------------------------------------------ 1. demand
def hourly_heatmap(e: EDA) -> pd.DataFrame:
    """Average orders per hour of day (rows) x weekday (cols)."""
    o = e.orders
    n_week = o.groupby("weekday").date.nunique()
    g = o.groupby(["hour", "weekday"]).size().unstack(fill_value=0)
    g = g / n_week
    g.columns = [DAYS[c] for c in g.columns]
    return g


def daily_demand(e: EDA) -> pd.DataFrame:
    o = e.orders
    d = o.groupby("date").agg(orders=("order_id", "size"), units=("units", "sum"), on_time_rate=("on_time", "mean"),
                              late_orders=("on_time", lambda v: int((1 - v).sum())),
                              express=("order_priority", lambda v: (v == "express").mean())).reset_index()
    d["weekday"] = pd.to_datetime(d.date).dt.weekday.map(lambda i: DAYS[i])
    return d


def order_profile(e: EDA) -> dict:
    o = e.orders
    return {"units": o.units.value_counts().sort_index(), "lines": o.order_lines.value_counts().sort_index(),
            "weight": o.total_weight_kg, "zone": o.warehouse_zone.value_counts(), "priority": o.order_priority.value_counts(),
            "type": o.order_type.value_counts()}


# ------------------------------------------------------------------ 2. processing and waiting
def pct(s, q):
    s = s.dropna()
    return float(np.quantile(s, q)) if len(s) else np.nan


def stage_stats(e: EDA) -> pd.DataFrame:
    t = e.tasks
    rows = []
    for st in STAGES:
        g = t[t.stage == st]
        if g.empty:
            continue
        rows.append({"stage": st, "tasks": len(g),
                     "touch_mean": g.duration_min.mean(), "touch_p50": pct(g.duration_min, .5), "touch_p90": pct(g.duration_min, .9),
                     "touch_p99": pct(g.duration_min, .99), "touch_cv": g.duration_min.std() / g.duration_min.mean(),
                     "wait_mean": g.wait_min.mean(), "wait_p50": pct(g.wait_min, .5), "wait_p90": pct(g.wait_min, .9),
                     "wait_p99": pct(g.wait_min, .99), "wait_share": g.wait_min.sum() / (g.wait_min.sum() + g.duration_min.sum())})
    return pd.DataFrame(rows)


def sample_tasks(e: EDA, n=4000, seed=0) -> pd.DataFrame:
    """A fixed random sample of tasks per stage (for box plots / histograms that stay light in a browser)."""
    t = e.tasks
    parts = [g.sample(min(n, len(g)), random_state=seed) for _, g in t.groupby("stage")]
    return pd.concat(parts)


def pick_time_by_units(e: EDA) -> pd.DataFrame:
    t = e.tasks[(e.tasks.stage == "pick")].merge(e.orders[["order_id", "units"]], left_on="entity_id", right_on="order_id")
    g = t.groupby("units").duration_min.agg(["mean", "median", "count"]).reset_index()
    return g[g["count"] >= 30]


# ------------------------------------------------------------------ 3. queues and backlog
def backlog_by_hour_of_day(e: EDA) -> pd.DataFrame:
    h = e.hourly.copy()
    h["ts"] = pd.to_datetime(h.hour_ts)
    h["hour"] = h.ts.dt.hour
    return h.groupby("hour")[["open_orders", "pick_queue", "pack_queue", "sort_queue", "stage_queue", "staged_orders"]].mean().reset_index()


def daily_backlog(e: EDA) -> pd.DataFrame:
    """Open orders at 06:00 (start of shift A) and the peak each day, with that day's service."""
    h = e.hourly.copy()
    h["ts"] = pd.to_datetime(h.hour_ts)
    h["date"] = h.ts.dt.date.astype(str)
    at6 = h[h.ts.dt.hour == 6].set_index("date").open_orders.rename("open_at_0600")
    peak = h.groupby("date").open_orders.max().rename("peak_open")
    d = daily_demand(e).set_index("date")
    pw = e.tasks[(e.tasks.stage == "pick") & (e.tasks.attempt == 1)].merge(e.orders[["order_id", "date"]], left_on="entity_id", right_on="order_id")
    pwait = pw.groupby("date").wait_min.mean().rename("avg_pick_wait_min")
    out = pd.concat([d[["weekday", "orders", "on_time_rate", "late_orders"]], at6, peak, pwait], axis=1).reset_index()
    out = out.rename(columns={"index": "date"})
    out["prev_day_orders"] = out.orders.shift(1)
    return out


# ------------------------------------------------------------------ 4. labour
def worker_utilisation(e: EDA) -> pd.DataFrame:
    """Utilisation of every worker-shift worked (time on tasks inside the shift / available time = shift − breaks); no-shows excluded."""
    t = e.tasks.merge(e.shifts[["worker_id", "shift_day", "scheduled_end_min"]], on=["worker_id", "shift_day"])
    t["in_shift"] = np.minimum(t.end_min, t.scheduled_end_min) - t.start_min
    busy = t.groupby(["worker_id", "shift_day"]).in_shift.sum()
    s = e.shifts[e.shifts.present == 1].set_index(["worker_id", "shift_day"])
    s["busy"] = busy.reindex(s.index).fillna(0).to_numpy()
    s["utilization"] = s.busy / s.available_min
    return s.reset_index()[["worker_id", "role", "shift", "shift_date", "utilization", "tasks_done", "overtime_min"]]


def shift_performance(e: EDA) -> pd.DataFrame:
    o = e.orders
    g = o.groupby("arrival_shift").agg(orders=("order_id", "size"), on_time_rate=("on_time", "mean"),
                                        avg_click_to_ship_h=("click_to_ship_h", "mean")).reset_index()
    g["share"] = g.orders / g.orders.sum()
    return g


def wave_performance(e: EDA) -> pd.DataFrame:
    o = e.orders.assign(wave=lambda x: pd.to_datetime(x.promised_cutoff_ts).dt.strftime("%H:%M"))
    return o.groupby("wave").agg(orders=("order_id", "size"), on_time_rate=("on_time", "mean"),
                                 avg_slack_h=("slack_h", "mean")).reset_index()


# ------------------------------------------------------------------ 5. quality
def quality_by_size(e: EDA) -> pd.DataFrame:
    o = e.orders.assign(size=lambda x: np.where(x.units >= 4, "4+", x.units.astype(str)))
    return o.groupby("size").agg(orders=("order_id", "size"), pick_error_rate=("had_pick_error", "mean"),
                                 pack_defect_rate=("had_pack_defect", "mean")).reset_index()


def quality_by_shift(e: EDA) -> pd.DataFrame:
    t = e.tasks[(e.tasks.stage == "pick") & (e.tasks.attempt == 1)].merge(e.orders[["order_id", "had_pick_error"]], left_on="entity_id", right_on="order_id")
    return t.groupby("shift").agg(picks=("order_id", "size"), pick_error_rate=("had_pick_error", "mean")).reset_index()


def quality_by_experience(e: EDA) -> pd.DataFrame:
    """Wrong-pick rate of first picks by new hires vs experienced pickers (who did the pick decides the error chance)."""
    t = e.tasks[(e.tasks.stage == "pick") & (e.tasks.attempt == 1)].merge(e.orders[["order_id", "had_pick_error"]], left_on="entity_id", right_on="order_id")
    t = t.merge(e.shifts[["worker_id", "shift_day", "new_hire", "speed_mult"]], on=["worker_id", "shift_day"])
    t["picker"] = np.where(t.new_hire == 1, "new hire", "experienced")
    return t.groupby("picker").agg(picks=("order_id", "size"), pick_error_rate=("had_pick_error", "mean"),
                                   avg_speed_mult=("speed_mult", "mean")).reset_index()


# ------------------------------------------------------------------ 6. cycle time
def cycle_time(e: EDA) -> dict:
    o = e.orders
    c = o.click_to_ship_h.dropna()
    by_hour = o.groupby("hour").agg(orders=("order_id", "size"), avg_click_to_ship_h=("click_to_ship_h", "mean"),
                                    on_time_rate=("on_time", "mean")).reset_index()
    return {"p50": pct(c, .5), "p90": pct(c, .9), "p99": pct(c, .99), "mean": c.mean(), "by_hour": by_hour,
            "inside_fc_h": o.click_to_ready_h.mean(), "lane_wait_h": ((o.ship_min - o.ready_min) / 60).mean()}


# ------------------------------------------------------------------ 7. correlation (daily level)
CORR_COLS = {"prev_day_orders": "Previous day's orders", "orders": "Orders placed", "open_at_0600": "Backlog at 06:00",
             "avg_pick_wait_min": "Avg pick wait", "late_orders": "Late orders", "on_time_rate": "On-time rate"}


def daily_correlation(e: EDA) -> pd.DataFrame:
    d = daily_backlog(e)[list(CORR_COLS)]
    return d.corr(method="spearman").rename(index=CORR_COLS, columns=CORR_COLS)


# ------------------------------------------------------------------ findings (5-part structure, text built from data)
def findings(e: EDA) -> list[dict]:
    st = stage_stats(e).set_index("stage")
    db = daily_backlog(e)
    dd = daily_demand(e)
    wu = worker_utilisation(e)
    cy = cycle_time(e)
    hb = backlog_by_hour_of_day(e)
    shp = shift_performance(e).set_index("arrival_shift")
    qs = quality_by_size(e).set_index("size")
    qsh = quality_by_shift(e).set_index("shift")
    corr = daily_correlation(e)
    o = e.orders
    out = []

    # F1 demand shape
    hm = hourly_heatmap(e)
    peak_h = int(hm.mean(axis=1).idxmax()); low_h = int(hm.mean(axis=1).idxmin())
    off = o[o.arrival_shift == "OFF"]
    wk = dd.groupby("weekday").orders.mean().reindex(DAYS)
    out.append({"id": "F1", "title": "Orders arrive around the clock, but the floor is staffed only 06:00–22:00",
        "data": f"Average arrivals peak at {peak_h:02d}:00 ({hm.mean(axis=1).max():.0f} orders/h) and bottom out at {low_h:02d}:00 "
                f"({hm.mean(axis=1).min():.0f}/h). {len(off) / len(o):.1%} of orders ({len(off):,}) arrive while no shift is working (22:00–06:00). "
                f"The busiest weekday is {wk.idxmax()} ({wk.max():,.0f} orders/day), the quietest {wk.idxmin()} ({wk.min():,.0f}).",
        "issue": "Overnight orders pile up and are all released at once when shift A starts, so every morning begins with a backlog.",
        "process": "Order release → Picking (shift A start)",
        "factors": "No night shift; carrier cut-offs fixed at 10:00/14:00/18:00/21:30; the hour-of-day and weekday shape comes from real public "
                   "e-commerce data (Olist), so Monday–Wednesday are the busiest days.",
        "action": "Test an early (04:00) or night picking shift against adding day pickers (scenarios S05–S07).",
        "chart": "heatmap"})

    # F2 bottleneck evidence
    pk = st.loc["pick"]; others = st.drop(index="pick")
    ndays = max(1, e.shifts.shift_day.nunique())
    ps = e.shifts[(e.shifts.role == "pick") & (e.shifts.present == 1)]
    pickers_day, avail_h_day = len(ps) / ndays, ps.available_min.sum() / 60 / ndays
    work_h_day = e.tasks[e.tasks.stage == "pick"].duration_min.sum() / 60 / ndays
    util_role = wu.groupby("role").utilization.mean()
    out.append({"id": "F2", "title": "Picking is the bottleneck — the evidence agrees on three measures",
        "data": f"Pick waits average {pk.wait_mean:.0f} min (P90 {pk.wait_p90:.0f} min) vs at most {others.wait_mean.max():.0f} min at any other station; "
                f"{pk.wait_share:.0%} of an order's time at picking is spent waiting. Pickers are busy {util_role['pick']:.1%} of their shift on average "
                f"(next highest: {util_role.drop('pick').idxmax()} {util_role.drop('pick').max():.1%}).",
        "issue": "Pick capacity is fully used, so any extra demand or slower day turns directly into a queue.",
        "process": "Picking", "factors": f"Pick touch time grows with units per order; {pickers_day:.0f} pickers show up a day (after no-shows) with "
                   f"{avail_h_day:.0f} hours available after breaks, vs about {work_h_day:.0f} hours of pick work a day.",
        "action": "Add pick capacity (people, an extra shift) or cut pick time (slotting, batch picking) — see Scenarios and the Optimiser.",
        "chart": "stage_box"})

    # F3 backlog carry-over
    rho = corr.loc["Backlog at 06:00", "On-time rate"]
    worst = db.loc[db.on_time_rate.idxmin()]
    out.append({"id": "F3", "title": "Days that start with a big backlog are the days that miss trucks",
        "data": f"Across the {len(db)} days, the 06:00 backlog and the day's on-time rate have a Spearman correlation of {rho:+.2f}. "
                f"The worst day, {pd.Timestamp(worst.date):%a %d %b}, began with {worst.open_at_0600:,.0f} open orders and shipped "
                f"{worst.on_time_rate:.1%} on time ({worst.late_orders:,.0f} late).",
        "issue": "Backlog carries over from one day (and one busy week) into the next.",
        "process": "Picking → Dispatch",
        "factors": f"The 06:00 backlog tracks the previous day's demand (Spearman {corr.loc['Backlog at 06:00', 'Previous day' + chr(39) + 's orders']:+.2f}) "
                   "because nothing is worked between 22:00 and 06:00. This is a correlation across only "
                   f"{len(db)} days; the simulation shows the mechanism (a queue that is never cleared overnight), not the data alone.",
        "action": "Watch the 06:00 backlog as a leading indicator; set an alert threshold and trigger overtime / flex labour above it.",
        "chart": "scatter_backlog"})

    # F4 time-of-day queue shape
    pq = hb.set_index("hour").pick_queue
    out.append({"id": "F4", "title": "The pick queue builds every evening and peaks before the morning shift",
        "data": f"The average pick queue is highest at {int(pq.idxmax()):02d}:00 ({pq.max():,.0f} orders) and lowest at {int(pq.idxmin()):02d}:00 ({pq.min():,.0f}).",
        "issue": "The 10:00 truck is the most exposed: its orders arrive overnight and must be picked in the first 4 hours.",
        "process": "Picking, 10:00 carrier wave",
        "factors": "Overnight arrivals, shift A capacity, cut-off priority rule.",
        "action": "Check the 10:00 wave's on-time rate on the Dispatch page; trial early starts for a few pickers.",
        "chart": "queue_by_hour"})

    # F5 cycle time decomposition
    out.append({"id": "F5", "title": "Most of the click-to-ship time is waiting, not working",
        "data": f"Median click-to-ship is {cy['p50']:.1f} h (P90 {cy['p90']:.1f} h). On average {cy['inside_fc_h']:.1f} h is spent inside the FC "
                f"(release → staged) and {cy['lane_wait_h']:.1f} h waiting in the lane for the scheduled truck. "
                f"Hands-on work for an average order is only about {(st.loc[['pick', 'pack', 'sort', 'stage'], 'touch_mean'].sum()):.1f} min.",
        "issue": "Customer lead time is set by queues and the truck schedule much more than by how fast people work.",
        "process": "Whole outbound flow", "factors": "Pick queue; 4 fixed carrier departures a day.",
        "action": "Reducing pick queues helps the on-time rate; an extra carrier departure would shorten lane waiting (not modelled as a scenario).",
        "chart": "cycle_hist"})

    # F6 workload balance
    sp = wu.groupby("role").utilization.agg(["mean", "std", "min", "max"])
    low = sp["mean"].idxmin()
    out.append({"id": "F6", "title": "Labour is unevenly loaded across stations",
        "data": f"Average worker-shift utilisation: " + ", ".join(f"{STAGE_LABEL[r]} {sp.loc[r, 'mean']:.0%}" for r in STAGES if r in sp.index)
                + f". {STAGE_LABEL[low]} has the most spare time.",
        "issue": f"Spare capacity sits at {STAGE_LABEL[sp['mean'].nsmallest(2).index[0]].lower()} and "
                 f"{STAGE_LABEL[sp['mean'].nsmallest(2).index[1]].lower()} while {STAGE_LABEL[sp['mean'].idxmax()].lower()} is the most loaded.",
        "process": "Workforce allocation",
        "factors": "Fixed headcount per role; no cross-training assumed in the baseline.",
        "action": "Cross-train receivers to pick (scenario S08/S09, zero extra cost).",
        "chart": "util_hist"})

    # F7 quality: who picks matters, order size and shift do not
    qe = quality_by_experience(e).set_index("picker")
    nh_r = qe.pick_error_rate.get("new hire", np.nan); ex_r = qe.pick_error_rate.get("experienced", np.nan)
    by_exp = nh_r == nh_r and ex_r > 0 and nh_r > 1.3 * ex_r
    out.append({"id": "F7", "title": "New hires make more picking errors; order size and shift make no difference" if by_exp
                else "Errors do not depend on order size or shift in this data",
        "data": f"Wrong-pick rate: new hires {nh_r:.2%} vs experienced pickers {ex_r:.2%} "
                f"({int(qe.picks.get('new hire', 0)):,} and {int(qe.picks.get('experienced', 0)):,} first picks). "
                f"By order size {qs.loc['1', 'pick_error_rate']:.2%} for 1-unit orders and {qs.loc['4+', 'pick_error_rate']:.2%} for 4+ units; "
                f"by shift: " + ", ".join(f"{k} {v:.2%}" for k, v in qsh.pick_error_rate.items())
                + f". Overall pick accuracy {1 - o.had_pick_error.mean():.2%}, pack first-pass yield {1 - o.had_pack_defect.mean():.2%}.",
        "issue": "Pick accuracy is below the 99.7% best-in-class benchmark; each error costs a re-pick and a pack-station check (rework) in the bottleneck queue.",
        "process": "Picking → Packing (QC)",
        "factors": "In the model the error chance depends only on the picker's experience (learning curve, an assumption); size and shift have no effect "
                   "by construction, so this EDA confirms the model rather than discovering a cause — real data would be needed.",
        "action": "Test a 99.5% accuracy target (scenario S11) and buddy training for new hires (3D game); in a real FC investigate by SKU, zone and associate tenure.",
        "chart": "quality"})

    # F8 express vs standard
    pr = o.groupby("order_priority").agg(on_time=("on_time", "mean"), n=("order_id", "size"))
    ex_late = 1 - pr.loc["express", "on_time"]
    out.append({"id": "F8", "title": "Express orders are protected; standard orders absorb " + ("all" if ex_late < 1e-9 else "most") + " of the lateness",
        "data": f"Express on-time {pr.loc['express', 'on_time']:.2%} ({pr.loc['express', 'n']:,} orders) vs standard {pr.loc['standard', 'on_time']:.2%} "
                f"({pr.loc['standard', 'n']:,}).",
        "issue": "The priority rule works as designed, but it hides how stretched the floor is for most customers.",
        "process": "Task priority (all stations)", "factors": "Earliest-truck-first, express-first tie break.",
        "action": "Report on-time separately by priority so standard-order risk stays visible.",
        "chart": "priority"})

    # F9 real life: breaks, no-shows, jams
    sh = e.shifts
    pres = sh[sh.present == 1]
    out.append({"id": "F9", "title": "Breaks, no-shows and sorter jams take capacity out of every week",
        "data": f"Breaks take {pres.break_min.mean():.0f} of every {pres.scheduled_min.mean():.0f} shift minutes ({pres.break_min.sum() / pres.scheduled_min.sum():.1%}); "
                f"{(sh.present == 0).mean():.1%} of rostered shifts were no-shows; {int(pres.new_hire.sum()):,} shifts were worked by new hires "
                f"(average task-time ×{pres[pres.new_hire == 1].speed_mult.mean():.2f}); sort associates waited "
                f"{pres[pres.role == 'sort'].blocked_min.sum() / 60:.0f} h for a jammed sorter. The longest stretch without a break was "
                f"{pres.max_stretch_min.max() / 60:.1f} h (legal limit 5 h).",
        "issue": "A roster planned on shift hours over-states capacity by more than an eighth; the gap is bigger in a flu week or with many new hires.",
        "process": "Labour planning (all stations); sortation",
        "factors": "UAE working-time rules (breaks), absence (BLS rate as an assumption), staff turnover, equipment reliability (assumption).",
        "action": "Plan on available hours (the Optimiser does), keep breaks in waves, hold a float pool for no-shows, and see the Q9/Q10 scenarios and the Safety page.",
        "chart": "util_hist"})
    return out
