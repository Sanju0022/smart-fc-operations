"""Classic operations checks on the simulated FC: Little's Law, Pareto of late orders, Theory of Constraints.

Everything is computed from data/fc_baseline.db, the KPI SQL and reports/scenario_summary.csv.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from .kpis import run_kpi

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "fc_baseline.db"
SCEN = ROOT / "reports" / "scenario_summary.csv"
OPEN, CLOSE = 6 * 60, 22 * 60                                   # floor staffed 06:00-22:00 (shifts A and B)
STATIONS = ["pick", "pack", "sort", "stage", "receive", "stow"]


def _con(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{Path(db).resolve().as_posix()}?mode=ro", uri=True)


def staffed_minutes(a, b):
    """Minutes between a and b (simulated minutes) that fall inside 06:00-22:00."""
    def f(x):
        x = np.asarray(x, dtype=float)
        return np.floor(x / 1440) * (CLOSE - OPEN) + np.clip(x % 1440 - OPEN, 0, CLOSE - OPEN)
    return f(b) - f(a)


# --------------------------------------------------------------------- Little's Law
def littles_law(db: Path = DB) -> pd.DataFrame:
    """L = lambda x W per queue. L is counted from the 504 hourly snapshots (sql/08); lambda and W come from the task log.
    The two sides use different records, so a gap would mean the event log or the KPI SQL is wrong."""
    with _con(db) as con:
        cfg = json.loads(con.execute("select config_json from run_meta").fetchone()[0])
        hb = run_kpi(con, "hourly_backlog")
        t = pd.read_sql("select stage, queued_min, wait_min from tasks", con)
        o = pd.read_sql("select created_min, ready_min from orders where ready_min is not null", con)
    t0 = cfg["warmup_days"] * 1440.0
    t1 = t0 + cfg["measure_days"] * 1440.0
    hours = (t1 - t0) / 60
    rows = []
    for s in STATIONS:
        x = t[(t.stage == s) & (t.queued_min >= t0) & (t.queued_min < t1)]
        rows.append((s, hb[f"{s}_queue"].mean(), len(x) / hours, x.wait_min.mean() / 60))
    x = o[(o.created_min >= t0) & (o.created_min < t1)]
    rows.append(("all_open_orders", hb.open_orders.mean(), len(x) / hours, (x.ready_min - x.created_min).mean() / 60))
    d = pd.DataFrame(rows, columns=["queue", "measured_l", "arrivals_per_h", "avg_time_h"])
    d["predicted_l"] = d.arrivals_per_h * d.avg_time_h
    d["gap"] = d.measured_l - d.predicted_l
    d["gap_pct"] = d.gap / d.predicted_l
    return d


# --------------------------------------------------------------------- Pareto of late orders
CAUSES = {"pick_queue": "Queue for a picker (floor open)", "closed": "Waiting while the FC is closed (22:00-06:00)",
          "pack_queue": "Queue for a packer", "sort_queue": "Queue for the sorter", "stage_queue": "Queue for a stager",
          "touch": "Hands-on work", "release": "Waiting for the 15-min release wave"}


def late_orders(db: Path = DB) -> pd.DataFrame:
    """One row per late order: minutes spent in each kind of delay up to 'ready', and the largest one."""
    with _con(db) as con:
        o = pd.read_sql("select order_id, created_min, released_min, ready_min, promised_cutoff_min, promised_cutoff_ts, order_date "
                        "from orders where is_measured = 1 and on_time = 0 and ready_min is not null", con)
        t = pd.read_sql("select k.entity_id order_id, k.stage, k.queued_min, k.start_min, k.wait_min, k.duration_min from tasks k "
                        "join orders o on o.order_id = k.entity_id where k.entity_type = 'order' and o.is_measured = 1 and o.on_time = 0", con)
    t["open_wait"] = staffed_minutes(t.queued_min, t.start_min)
    t["closed_wait"] = t.wait_min - t.open_wait
    d = o.set_index("order_id")
    g = t.pivot_table(index="order_id", columns="stage", values="open_wait", aggfunc="sum", fill_value=0.0)
    for s in ("pick", "pack", "sort", "stage"):
        d[f"{s}_queue"] = g[s]
    d["closed"] = t.groupby("order_id").closed_wait.sum()
    d["touch"] = t.groupby("order_id").duration_min.sum()
    d["release"] = d.released_min - d.created_min
    d["main_cause"] = d[list(CAUSES)].idxmax(axis=1)
    return d.reset_index()


def _pareto(s: pd.Series) -> pd.DataFrame:
    s = s.sort_values(ascending=False, kind="stable")
    return pd.DataFrame({"key": s.index, "late_orders": s.to_numpy(), "share": s.to_numpy() / s.sum(),
                         "cum_share": s.cumsum().to_numpy() / s.sum()})


def pareto_causes(late: pd.DataFrame) -> pd.DataFrame:
    d = _pareto(late.main_cause.value_counts())
    d["cause"] = d.key.map(CAUSES)
    return d


def pareto_trucks(late: pd.DataFrame, db: Path = DB) -> dict:
    with _con(db) as con:
        n = con.execute("select count(distinct promised_cutoff_min) from orders where is_measured = 1").fetchone()[0]
    d = _pareto(late.promised_cutoff_ts.value_counts())
    k = int((d.cum_share < 0.8).sum()) + 1
    return {"table": d, "trucks": int(n), "trucks_with_late": len(d), "trucks_for_80pct": k, "share_covered": float(d.cum_share[k - 1])}


# --------------------------------------------------------------------- Theory of Constraints
FOCUS = [  # (step, meaning, scenario ids that test it)
    ("Exploit", "Get more out of the bottleneck without hiring", ["S21", "S11"]),
    ("Subordinate", "Let everything else follow the bottleneck", ["S10", "S27", "S09"]),
    ("Elevate", "Buy more bottleneck capacity", ["S01", "S02", "S03"]),
    ("Not the bottleneck", "The same idea at stations that are not the constraint", ["S19", "S20", "S31"]),
]


def constraint_tests(path: Path = SCEN) -> pd.DataFrame:
    s = pd.read_csv(path).set_index("scenario")
    rows = [{"step": a, "meaning": b, "scenario": i, **s.loc[i, ["name", "on_time_rate", "on_time_ci95", "delta_on_time_pts", "delta_on_time_ci95_pts",
             "delta_total_cost_aed", "avg_dock_to_stock_h", "share_weeks_meeting_target"]].to_dict()} for a, b, ids in FOCUS for i in ids]
    return pd.DataFrame(rows)


def next_constraint(scenario: str, path: Path = SCEN) -> tuple[str, float]:
    """Busiest station after a change (the 5th focusing step: go back to step 1)."""
    r = pd.read_csv(path).set_index("scenario").loc[scenario]
    u = r[[f"util_{s}" for s in STATIONS]].astype(float)
    return u.idxmax().removeprefix("util_"), float(u.max())
