"""
Dashboard data layer.

Every number on the dashboard comes from here, and every KPI here comes from the
same SQL files used in Phase 2 (sql/*.sql via fc_sim.kpis) or the Phase 3
scenario outputs. Nothing is typed in by hand. tests/check_phase4.py compares
these values with the Phase 2/3 report files.
"""
from __future__ import annotations

import copy
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fc_sim import FCConfig, FCSimulation, build_tables  # noqa: E402
from fc_sim.kpis import run_all_kpis, run_kpi  # noqa: E402
from fc_sim.storage import load_into  # noqa: E402

DB = ROOT / "data" / "fc_baseline.db"
SCEN_SUMMARY = ROOT / "reports" / "scenario_summary.csv"
SCEN_RUNS = ROOT / "data" / "scenario_runs.csv"

# Illustrative targets (documented in docs/KPI_DEFINITIONS.md)
TARGETS = {
    "on_time_rate": 0.98,
    "pick_accuracy": 0.995,
    "pack_first_pass_yield": 0.995,
    "carton_damage_rate": 0.01,
    "util_low": 0.75,
    "util_high": 0.90,
}
ROLE_ORDER = ["receive", "stow", "pick", "pack", "sort", "stage"]
ROLE_LABEL = {"receive": "Receive", "stow": "Stow", "pick": "Pick", "pack": "Pack", "sort": "Sort", "stage": "Stage"}


def ensure_db() -> None:
    """First start on a fresh clone / Streamlit Cloud: unpack data/fc_baseline.db.gz, or rebuild the baseline by simulation."""
    if DB.exists():
        return
    gz = DB.with_suffix(".db.gz")
    if gz.exists():
        import gzip
        import shutil
        tmp = DB.with_suffix(".db.part")
        with gzip.open(gz, "rb") as fi, open(tmp, "wb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20)
        tmp.replace(DB)
        return
    import subprocess
    subprocess.run([sys.executable, str(ROOT / "run_simulation.py"), "--no-csv"], cwd=ROOT, check=True)


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)


# --------------------------------------------------------------------- baseline
@st.cache_data(show_spinner=False)
def kpis() -> dict[str, pd.DataFrame]:
    """All Phase 2 KPI tables for the baseline database."""
    return run_all_kpis(DB)


@st.cache_data(show_spinner=False)
def run_meta() -> dict:
    with _ro(DB) as con:
        m = pd.read_sql("select * from run_meta", con).iloc[0].to_dict()
    return m


# tables and views (database/schema.sql) that can be browsed on the Data & methods page
EXPLORE_TABLES = ["orders", "order_items", "skus", "release_operations", "picking_operations", "packing_operations", "sorting_operations",
                  "staging_operations", "dispatch_operations", "receiving_operations", "stowing_operations", "workforce",
                  "shift_schedule", "attendance", "breaks", "equipment_events", "station_capacity", "simulation_scenarios", "tasks",
                  "worker_shifts", "cartons", "inbound_trucks", "outbound_trucks"]


@st.cache_data(show_spinner=False)
def table(name: str, measured_only: bool = True) -> pd.DataFrame:
    allowed = set(EXPLORE_TABLES)
    if name not in allowed:
        raise ValueError(name)
    with _ro(DB) as con:
        df = pd.read_sql(f"select * from {name}", con)
    if measured_only and "is_measured" in df.columns:
        df = df[df.is_measured == 1]
    return df.reset_index(drop=True)


@st.cache_data(show_spinner=False)
def hourly_service() -> pd.DataFrame:
    """Orders placed per hour of the measured week and their on-time rate (from the orders table)."""
    o = table("orders")
    o = o.assign(hour_min=(o.created_min // 60) * 60)
    g = o.groupby("hour_min").agg(orders=("order_id", "size"), on_time_rate=("on_time", "mean")).reset_index()
    return g


@st.cache_data(show_spinner=False)
def twin_payload() -> dict:
    """Hour-by-hour state of the FC for the 3D digital twin (all from the database)."""
    k = kpis()
    hb = k["hourly_backlog"].copy()
    hours = hb.hour_min.to_numpy()
    sh = table("worker_shifts", measured_only=False)
    cartons = table("cartons", measured_only=False)
    trucks = table("outbound_trucks", measured_only=False)
    inbound = table("inbound_trucks", measured_only=False)

    # workers on shift at each hour snapshot, by role
    on_shift = {}
    for role in ROLE_ORDER:
        s = sh[(sh.role == role) & (sh.present == 1)]           # no-shows are not on the floor
        lo, hi = s.scheduled_start_min.to_numpy(), s.scheduled_end_min.to_numpy()
        on_shift[role] = [int(((lo <= t) & (hi > t)).sum()) for t in hours]

    stowed = np.sort(cartons.stowed_min.dropna().to_numpy())
    t0 = hours[0]
    stowed_week = [int(np.searchsorted(stowed, t, "right") - np.searchsorted(stowed, t0, "right")) for t in hours]

    # trucks at the dock: inbound trucks being unloaded at that hour
    ds, de = inbound.dock_start_min.to_numpy(), inbound.dock_end_min.to_numpy()
    docked = [int(((ds <= t) & (de > t)).sum()) for t in hours]

    tr = trucks[["cutoff_min", "cutoff_ts", "packages"]].to_dict("records")

    lab = k["labor_utilization"]
    lab = lab[lab["shift"] == "ALL"].set_index("role")
    st_ = k["stage_times"].set_index("stage")
    bn = k["bottleneck"].set_index("stage")
    stations = []
    for role in ROLE_ORDER:
        stations.append({
            "id": role, "label": ROLE_LABEL[role],
            "utilization": float(lab.loc[role, "utilization"]),
            "avg_wait_min": float(st_.loc[role, "avg_wait_min"]),
            "p90_wait_min": float(st_.loc[role, "p90_wait_min"]),
            "avg_touch_min": float(st_.loc[role, "avg_touch_min"]),
            "headcount_week": int(lab.loc[role, "headcount"]),
            "items_per_paid_hour": float(lab.loc[role, "items_per_paid_hour"]),
            "item_type": str(lab.loc[role, "item_type"]),
            "peak_queue": int(bn.loc[role, "peak_hourly_queue"]),
            "rank": int(bn.loc[role, "utilization_rank"]),
        })

    return {
        "hours": [{"t": float(r.hour_min), "ts": r.hour_ts, "open": int(r.open_orders),
                   "q": {"pick": int(r.pick_queue), "pack": int(r.pack_queue), "sort": int(r.sort_queue), "stage": int(r.stage_queue),
                         "receive": int(r.receive_queue), "stow": int(r.stow_queue)},
                   "staged": int(r.staged_orders)} for r in hb.itertuples()],
        "on_shift": on_shift,
        "stowed_week": stowed_week,
        "docked": docked,
        "trucks": tr,
        "stations": stations,
        "util_band": [TARGETS["util_low"], TARGETS["util_high"]],
    }


def alerts() -> list[dict]:
    """KPI checks against the illustrative targets. Each alert names its source."""
    k = kpis()
    s = k["kpi_summary"].iloc[0]
    out = []
    if s.on_time_rate < TARGETS["on_time_rate"]:
        out.append({"level": "critical", "title": "On-time dispatch below target",
                    "detail": f"{s.on_time_rate:.2%} vs {TARGETS['on_time_rate']:.0%} target ({int(s.late_orders):,} late orders)",
                    "page": "Service & dispatch"})
    d = k["daily_service"]
    bad = d[d.on_time_rate < TARGETS["on_time_rate"]]
    for r in bad.itertuples():
        out.append({"level": "serious", "title": f"{_day_label(r.order_date)} missed the target",
                    "detail": f"{r.on_time_rate:.2%} on time, {int(r.late_orders):,} late", "page": "Service & dispatch"})
    lab = k["labor_utilization"]
    lab = lab[lab["shift"] == "ALL"]
    for r in lab.itertuples():
        if r.utilization > TARGETS["util_high"]:
            out.append({"level": "critical" if r.utilization > 0.97 else "warning",
                        "title": f"{ROLE_LABEL[r.role]} running at {r.utilization:.1%}",
                        "detail": f"Above the {TARGETS['util_high']:.0%} comfort ceiling; queues build fast",
                        "page": "Labour & bottleneck"})
    if s.pick_accuracy < TARGETS["pick_accuracy"]:
        out.append({"level": "warning", "title": "Pick accuracy below target",
                    "detail": f"{s.pick_accuracy:.2%} vs {TARGETS['pick_accuracy']:.1%}", "page": "Quality & inbound"})
    if s.carton_damage_rate > TARGETS["carton_damage_rate"]:
        out.append({"level": "warning", "title": "Inbound damage above target",
                    "detail": f"{s.carton_damage_rate:.2%} vs ≤{TARGETS['carton_damage_rate']:.0%}", "page": "Quality & inbound"})
    hb = k["hourly_backlog"]
    pk = hb.loc[hb.open_orders.idxmax()]
    out.append({"level": "warning", "title": "Peak backlog",
                "detail": f"{int(pk.open_orders):,} open orders at {_ts_label(pk.hour_ts)}", "page": "Service & dispatch"})
    return out


def _day_label(date_str: str) -> str:
    return pd.Timestamp(date_str).strftime("%a %d %b")


def _ts_label(ts: str) -> str:
    return pd.Timestamp(ts).strftime("%a %d %b %H:%M")


day_label = _day_label
ts_label = _ts_label


# --------------------------------------------------------------------- scenarios
@st.cache_data(show_spinner=False)
def scenario_summary() -> pd.DataFrame:
    return pd.read_csv(SCEN_SUMMARY)


@st.cache_data(show_spinner=False)
def scenario_runs() -> pd.DataFrame:
    return pd.read_csv(SCEN_RUNS)


# --------------------------------------------------------------------- Phase 6: forecast and staffing optimiser
@st.cache_data(show_spinner=False)
def phase6() -> dict:
    """Outputs of run_forecast_optimise.py (no numbers typed in here)."""
    import json
    D = ROOT / "data"
    return {"summary": json.loads((D / "forecast_optimise_summary.json").read_text()),
            "history": pd.read_csv(D / "forecast_history.csv"), "backtest": pd.read_csv(D / "forecast_backtest.csv"),
            "next_week": pd.read_csv(D / "forecast_next_week.csv"), "plan": pd.read_csv(D / "staffing_plan.csv"),
            "iterations": pd.read_csv(D / "plan_iterations.csv"), "validation": pd.read_csv(D / "plan_validation.csv")}


# --------------------------------------------------------------------- what-if
@dataclass(frozen=True)
class WhatIf:
    seed: int = 42
    demand_pct: int = 0
    pick_a: int = 12
    pick_b: int = 11
    pick_night: int = 0
    pack_a: int = 6
    pack_b: int = 6
    receive_a: int = 3
    receive_b: int = 3
    pick_error_pct: float = 1.0
    priority: str = "cutoff"
    weeks: int = 1                      # 1 = the last baseline week (fast); 3 = the full baseline window
    sort_a: int = 2
    sort_b: int = 2
    stage_a: int = 2
    stage_b: int = 2
    pick_early: int = 0                 # extra pickers on an early shift 04:00-12:00
    pick_speed_pct: int = 0             # % faster picking (slotting / pick-path improvement)
    absence_pct: float = 3.4            # daily no-show probability (%)
    breaks: str = "waves"               # waves / truck / once / none (see BREAK_OPTIONS)
    new_hire_pct: int = 10              # share of positions filled by new hires (%)
    sorter_maint: bool = False          # preventive maintenance: half as many sorter jams


BREAK_OPTIONS = {   # same four options as the 3D game (html_dashboard/src/gamecore.js)
    "waves": ("Two waves (standard)", ((150, 30), (300, 30)), 2),
    "truck": ("After the trucks leave", ((240, 30), (360, 30)), 2),
    "once": ("Everyone at the same time", ((150, 30), (300, 30)), 1),
    "none": ("No breaks (illegal - comparison only)", (), 1),
}


def whatif_config(p: WhatIf) -> FCConfig:
    from fc_sim.scenarios import NIGHT
    import datetime as _dt
    end = _dt.date(2026, 11, 8)                         # every what-if window ends on Sun 8 Nov, like the baseline
    cfg = FCConfig(seed=p.seed, measure_days=7 * p.weeks,
                   start_date=(end - _dt.timedelta(days=7 * p.weeks)).isoformat())
    cfg.headcount = copy.deepcopy(cfg.headcount)
    cfg.base_orders_per_day = FCConfig().base_orders_per_day * (1 + p.demand_pct / 100)
    cfg.absence_rate = p.absence_pct / 100
    _, cfg.break_plan, cfg.break_waves = BREAK_OPTIONS[p.breaks]
    cfg.new_hire_share = p.new_hire_pct / 100
    if p.sorter_maint:
        cfg.sorter_mtbf_h *= 2
        cfg.extra_cost_aed_per_day = 150.0
    cfg.headcount["pick"] = {"A": p.pick_a, "B": p.pick_b}
    cfg.headcount["pack"] = {"A": p.pack_a, "B": p.pack_b}
    cfg.headcount["receive"] = {"A": p.receive_a, "B": p.receive_b}
    cfg.headcount["sort"] = {"A": p.sort_a, "B": p.sort_b}
    cfg.headcount["stage"] = {"A": p.stage_a, "B": p.stage_b}
    if p.pick_night > 0:
        cfg.shifts = tuple(cfg.shifts) + (NIGHT,)
        cfg.headcount["pick"]["N"] = p.pick_night
    if p.pick_early > 0:
        from fc_sim.scenarios import EARLY
        cfg.shifts = tuple(cfg.shifts) + (EARLY,)
        cfg.headcount["pick"]["E"] = p.pick_early
    if p.pick_speed_pct:
        cfg.pick_base_min *= 1 - p.pick_speed_pct / 100
        cfg.pick_per_unit_min *= 1 - p.pick_speed_pct / 100
    cfg.pick_error_rate = p.pick_error_pct / 100
    cfg.task_priority = p.priority
    return cfg


@st.cache_data(show_spinner=False, max_entries=40)
def run_whatif(p: WhatIf) -> dict:
    """Simulate 1 or 3 weeks with the chosen settings; KPIs via the Phase 2 SQL."""
    cfg = whatif_config(p)
    tables = build_tables(FCSimulation(cfg).run())
    with sqlite3.connect(":memory:") as con:
        load_into(con, tables)
        res = {name: run_kpi(con, name) for name in
               ("kpi_summary", "daily_service", "cutoff_performance", "labor_utilization", "hourly_backlog", "priority_service",
                "safety_people", "equipment")}
    return res


# --------------------------------------------------------------------- one RAG rule for every station status
STATION_RAG = {"amber": TARGETS["util_high"], "red": 0.97}      # utilisation thresholds (same in the 3D HTML and Streamlit twin)
QUEUE_RAG = {"amber_wait_min": 30.0, "red_wait_min": 120.0}      # average wait thresholds


def station_status(util: float, avg_wait_min: float | None = None) -> str:
    """good / warning / critical from utilisation (and average wait, if given). Used on every page and in both twins."""
    lvl = 0
    if util > STATION_RAG["red"]:
        lvl = 2
    elif util > STATION_RAG["amber"]:
        lvl = 1
    if avg_wait_min is not None:
        if avg_wait_min > QUEUE_RAG["red_wait_min"]:
            lvl = max(lvl, 2)
        elif avg_wait_min > QUEUE_RAG["amber_wait_min"]:
            lvl = max(lvl, 1)
    return ["good", "warning", "critical"][lvl]


# --------------------------------------------------------------------- benchmarks vs industry
@st.cache_data(show_spinner=False)
def benchmark_table() -> pd.DataFrame:
    from fc_sim import benchmarks as B
    s = kpis()["kpi_summary"].iloc[0]
    with _ro(DB) as con:
        lines = pd.read_sql("select count(*) n from order_items i join orders o using (order_id) where o.is_measured = 1 and o.ship_min is not null", con).n[0]
        hrs = pd.read_sql("select sum(scheduled_min + overtime_min) / 60.0 h from worker_shifts where is_measured = 1 and role in ('pick','pack','sort','stage')", con).h[0]
    ours = B.ours_values(s, {"lines_per_outbound_hour": float(lines / hrs)})
    rows = []
    for b in B.BENCHMARKS:
        x = ours[b["ours"]]
        rows.append({**b, "our_value": x, "status": B.status(b, x), "source_title": B.SOURCES[b["source"]]["title"],
                     "source_url": B.SOURCES[b["source"]]["url"]})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------- order progress, backlog aging, dispatch risk
@st.cache_data(show_spinner=False)
def order_progress() -> pd.DataFrame:
    """One row per order (whole run): when each step started/finished (from the task log)."""
    with _ro(DB) as con:
        o = pd.read_sql("select order_id, created_min, released_min, promised_cutoff_min, ready_min, ship_min, order_priority, units, "
                        "is_measured, on_time from orders", con)
        t = pd.read_sql("select entity_id order_id, stage, min(start_min) s, max(end_min) e from tasks where entity_type = 'order' "
                        "group by entity_id, stage", con)
    w = t.pivot(index="order_id", columns="stage", values=["s", "e"])
    w.columns = [f"{st_}_{k}" for k, st_ in w.columns]
    return o.join(w, on="order_id")


STEP_ORDER = ["Waiting for release", "Waiting to pick", "Picking", "Waiting to pack / packing", "Sort", "Waiting to stage / staging", "In truck lane"]


@st.cache_data(show_spinner=False)
def pick_capacity_curve() -> tuple[np.ndarray, float]:
    """Cumulative pick capacity (orders) from minute 0, from the real roster: pickers on shift / minutes per pick."""
    with _ro(DB) as con:
        ws = pd.read_sql("select scheduled_start_min s, scheduled_end_min e from worker_shifts where role = 'pick' and present = 1", con)
        br = pd.read_sql("select start_min s, end_min e from breaks where role = 'pick'", con)
        mpo = pd.read_sql("select avg(duration_min) m from tasks where stage = 'pick'", con).m[0]
    n = int(ws.e.max()) + 2
    d = np.zeros(n + 1)
    np.add.at(d, ws.s.astype(int).to_numpy(), 1); np.add.at(d, ws.e.astype(int).to_numpy(), -1)
    np.add.at(d, br.s.astype(int).to_numpy(), -1); np.add.at(d, np.minimum(br.e.astype(int).to_numpy(), n), 1)   # pickers on a break
    on = np.clip(np.cumsum(d)[:n], 0, None)
    return np.concatenate([[0.0], np.cumsum(on / mpo)]), float(mpo)


POST_PICK_MIN = 15.0      # typical minutes from pick done to staged (pack + sort + stage incl. short waits; see EDA stage times)


def backlog_snapshot(t: float) -> pd.DataFrame:
    """Every order that is in the FC at minute t (placed, not yet on a truck): where it is, how old, and its dispatch risk.
    Risk = projected time the order will be staged vs its promised truck. Projection (what a WMS could know at time t):
      orders waiting to pick are worked in priority order (earliest truck, express, oldest), so an order's place in the
      pick queue / planned pick capacity of the roster (pickers on shift / average pick minutes) gives its pick time;
      + 15 min to pack, sort and stage. Already-picked orders: t + 15 min.
      critical = projected after its truck · warning = projected within 60 min of its truck · ok = otherwise.
    The rule is checked against what really happened on the Backlog page (precision / recall)."""
    p = order_progress()
    a = p[(p.created_min <= t) & ~(p.ship_min <= t)].copy()
    done = lambda c: a[c].notna() & (a[c] <= t) if c in a else pd.Series(False, index=a.index)  # noqa: E731
    step = np.select([done("ready_min"), done("sort_e"), done("pack_e"), done("pick_e"), done("pick_s"), done("released_min")],
                     [STEP_ORDER[6], STEP_ORDER[5], STEP_ORDER[4], STEP_ORDER[3], STEP_ORDER[2], STEP_ORDER[1]], default=STEP_ORDER[0])
    a["step"] = step
    a["age_h"] = (t - a.created_min) / 60
    a["slack_min"] = a.promised_cutoff_min - t
    cum, _ = pick_capacity_curve()
    ti = int(min(max(t, 0), len(cum) - 2))
    waiting = ~done("pick_s")
    q = a[waiting].assign(ex=lambda x: (x.order_priority != "express").astype(int)).sort_values(["promised_cutoff_min", "ex", "created_min"])
    rank = pd.Series(np.arange(1, len(q) + 1), index=q.index)
    target = cum[ti] + rank.to_numpy()
    pick_at = np.searchsorted(cum, target).astype(float)
    pick_at = np.where(target > cum[-1], np.inf, pick_at)
    pick_at = np.maximum(pick_at, a.loc[q.index, "released_min"].to_numpy())
    a["projected_ready_min"] = np.where(done("ready_min"), a.ready_min, t + POST_PICK_MIN)
    a.loc[q.index, "projected_ready_min"] = pick_at + POST_PICK_MIN
    margin = a.promised_cutoff_min - a.projected_ready_min
    a["risk"] = np.where(margin < 0, "critical", np.where(margin < 60, "warning", "ok"))
    a.loc[done("ready_min"), "risk"] = np.where(a.loc[done("ready_min"), "slack_min"] >= 0, "ok", "critical")
    a["will_be_late"] = ~(a.ship_min <= a.promised_cutoff_min)
    bins = [0, 1, 2, 4, 8, 12, 1e9]
    labels = ["< 1 h", "1–2 h", "2–4 h", "4–8 h", "8–12 h", "12 h +"]
    a["age_bucket"] = pd.cut(a.age_h, bins=bins, labels=labels, right=False)
    return a


@st.cache_data(show_spinner=False)
def risk_rule_validation() -> dict:
    """How well the dispatch-risk rule predicts real misses: checked at every hour of the measured window."""
    k = kpis()["hourly_backlog"]
    rows = []
    for t in k.hour_min.to_numpy()[::3]:                       # every 3rd hour keeps this fast (168 snapshots)
        a = backlog_snapshot(float(t))
        a = a[a.slack_min > 0]                                 # still possible to make the truck
        if a.empty:
            continue
        rows.append({"t": t, "flagged": int((a.risk == "critical").sum()), "flagged_late": int(((a.risk == "critical") & a.will_be_late).sum()),
                     "late": int(a.will_be_late.sum()), "open": len(a),
                     "warn": int((a.risk == "warning").sum()), "warn_late": int(((a.risk == "warning") & a.will_be_late).sum())})
    r = pd.DataFrame(rows)
    return {"precision_critical": r.flagged_late.sum() / max(1, r.flagged.sum()),
            "recall_critical": r.flagged_late.sum() / max(1, r.late.sum()),
            "recall_critical_or_warning": (r.flagged_late.sum() + r.warn_late.sum()) / max(1, r.late.sum()),
            "precision_warning": r.warn_late.sum() / max(1, r.warn.sum()),
            "base_rate": r.late.sum() / max(1, r.open.sum()), "snapshots": len(r)}
