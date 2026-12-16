"""
Smart FC — Phase 3 scenarios.

Each scenario is the baseline config with a few changes. Every scenario is run
with the same 10 seeds; because the random numbers for orders and task times
are drawn up front (common random numbers), a staffing scenario and the
baseline see exactly the same orders for a given seed. So "scenario minus
baseline" for the same seed isolates the effect of the change.

KPIs are calculated with the same SQL files as Phase 2 (sql/*.sql).
"""
from __future__ import annotations

import copy
import sqlite3
from dataclasses import dataclass
from typing import Callable

from .config import FCConfig, Shift
from .kpis import run_kpi
from .model import FCSimulation
from .storage import build_tables, load_into

SEEDS = tuple(range(42, 52))          # 10 replications
TARGET_ON_TIME = 0.98                  # illustrative service target
EARLY = Shift("E", 240, 720)           # 04:00-12:00
NIGHT = Shift("N", 1320, 1800)         # 22:00-06:00 (ends next morning)


@dataclass(frozen=True)
class Scenario:
    sid: str
    name: str
    question: str
    change: str
    apply: Callable[[FCConfig], None]


def _pick(a, b):
    def f(c):
        c.headcount["pick"] = {"A": a, "B": b}
    return f


def _extra_pick_shift(shift, n):
    def f(c):
        c.shifts = tuple(c.shifts) + (shift,)
        c.headcount["pick"][shift.name] = n
    return f


def _chain(*fs):
    def f(c):
        for g in fs:
            g(c)
    return f


def _set(**kw):
    def f(c):
        for k, v in kw.items():
            setattr(c, k, v)
    return f


BASE_DEMAND = FCConfig().base_orders_per_day


def _orders(pct):
    """Label for a demand level, e.g. '3,565 orders/day base'."""
    return f"{BASE_DEMAND * (1 + pct / 100):,.0f}"


def _receive(a, b):
    def f(c):
        c.headcount["receive"] = {"A": a, "B": b}
    return f


SCENARIOS: list[Scenario] = [
    Scenario("S00", "Baseline", "-", "Pick 12 (A) / 11 (B)", lambda c: None),
    # Q1 — how many extra pickers, on which shift?
    Scenario("S01", "+1 picker, shift B", "Q1", "Pick 12 / 12", _pick(12, 12)),
    Scenario("S02", "+1 picker, shift A", "Q1", "Pick 13 / 11", _pick(13, 11)),
    Scenario("S03", "+2 pickers (A and B)", "Q1", "Pick 13 / 12", _pick(13, 12)),
    Scenario("S04", "+3 pickers", "Q1", "Pick 13 / 13", _pick(13, 13)),
    # Q2 — a different shift instead of more day pickers
    Scenario("S05", "Early pick shift (2)", "Q2", "+2 pickers 04:00-12:00", _extra_pick_shift(EARLY, 2)),
    Scenario("S06", "Night pick shift (2)", "Q2", "+2 pickers 22:00-06:00", _extra_pick_shift(NIGHT, 2)),
    Scenario("S07", "Night pick shift (1)", "Q2", "+1 picker 22:00-06:00", _extra_pick_shift(NIGHT, 1)),
    # Q3 — zero-cost reallocation (assumes cross-trained receivers pick at normal speed)
    Scenario("S08", "Move 1 receiver/shift to pick", "Q3", "Receive 2 / 2, Pick 13 / 12",
             _chain(_receive(2, 2), _pick(13, 12))),
    Scenario("S09", "Move 1 receiver (A) to pick", "Q3", "Receive 2 / 3, Pick 13 / 11",
             _chain(_receive(2, 3), _pick(13, 11))),
    # Process change
    Scenario("S10", "FIFO instead of cut-off priority", "Process", "Work orders oldest-first",
             _set(task_priority="fifo")),
    # Q4 — quality
    Scenario("S11", "Pick accuracy 99.5%", "Q4", "Pick error rate 1.0% -> 0.5%", _set(pick_error_rate=0.005)),
    # Q5 — demand spike
    Scenario("S12", "Demand +15%, baseline staff", "Q5", f"{_orders(15)} orders/day base", _set(base_orders_per_day=BASE_DEMAND * 1.15)),
    Scenario("S13", "Demand +15%, +2 pickers", "Q5", f"{_orders(15)}/day, Pick 13 / 12",
             _chain(_set(base_orders_per_day=BASE_DEMAND * 1.15), _pick(13, 12))),
    Scenario("S14", "Demand +15%, +4 pickers", "Q5", f"{_orders(15)}/day, Pick 14 / 13",
             _chain(_set(base_orders_per_day=BASE_DEMAND * 1.15), _pick(14, 13))),
    Scenario("S15", "Demand +15%, +5 pickers +2 packers", "Q5", f"{_orders(15)}/day, Pick 15 / 13, Pack 7 / 7",
             _chain(_set(base_orders_per_day=BASE_DEMAND * 1.15), _pick(15, 13),
                    lambda c: c.headcount.__setitem__("pack", {"A": 7, "B": 7}))),
]


def _role(role, a, b):
    def f(c):
        c.headcount[role] = {"A": a, "B": b}
    return f


def _demand(pct):
    return _set(base_orders_per_day=BASE_DEMAND * (1 + pct / 100))


def _faster_pick(pct):
    def f(c):
        c.pick_base_min *= 1 - pct / 100
        c.pick_per_unit_min *= 1 - pct / 100
    return f


SCENARIOS += [
    # Q6 — demand growth with today's staff (10 / 20 / 30%)
    Scenario("S16", "Demand +10%, baseline staff", "Q6", f"{_orders(10)} orders/day base", _demand(10)),
    Scenario("S17", "Demand +20%, baseline staff", "Q6", f"{_orders(20)} orders/day base", _demand(20)),
    Scenario("S18", "Demand +30%, baseline staff", "Q6", f"{_orders(30)} orders/day base", _demand(30)),
    # Q7 — capacity at other stations (is the bottleneck really picking?)
    Scenario("S19", "+1 sorter per shift", "Q7", "Sort 3 / 3", _role("sort", 3, 3)),
    Scenario("S20", "+1 stager per shift (dispatch capacity)", "Q7", "Stage 3 / 3", _role("stage", 3, 3)),
    # Q8 — process improvement instead of people
    Scenario("S21", "Picking 10% faster (better slotting / pick path)", "Q8", "Pick time -10%", _faster_pick(10)),
    # Q6 — demand growth with the staffing it needs
    Scenario("S22", "Demand +10%, +5 pickers +2 packers", "Q6", f"{_orders(10)}/day, Pick 14 / 14, Pack 7 / 7",
             _chain(_demand(10), _pick(14, 14), _role("pack", 7, 7))),
    Scenario("S23", "Demand +20%, +8 pickers +4 packers", "Q6", f"{_orders(20)}/day, Pick 16 / 15, Pack 8 / 8",
             _chain(_demand(20), _pick(16, 15), _role("pack", 8, 8))),
    Scenario("S24", "Demand +30%, +10 pickers +4 packers +2 stagers", "Q6", f"{_orders(30)}/day, Pick 17 / 16, Pack 8 / 8, Stage 3 / 3",
             _chain(_demand(30), _pick(17, 16), _role("pack", 8, 8), _role("stage", 3, 3))),
    # Q9 — safety and people: what do breaks, absence and new hires do to service, and what covers them?
    Scenario("S25", "No breaks (illegal - only to show what breaks cost)", "Q9", "No breaks at all", _set(break_plan=())),
    Scenario("S26", "Everyone breaks at the same time", "Q9", "1 break wave instead of 2", _set(break_waves=1)),
    Scenario("S27", "Truck-aware breaks (right after a truck leaves)", "Q9", "Breaks at +4 h and +6 h (10:00 / 12:00, 18:00 / 20:00)",
             _set(break_plan=((240, 30), (360, 30)))),
    Scenario("S28", "Absence 8% (flu season), today's staff", "Q9", "No-show rate 3.4% -> 8%", _set(absence_rate=0.08)),
    Scenario("S29", "Absence 8% + 1 float picker per shift", "Q9", "No-show 8%, Pick 13 / 12", _chain(_set(absence_rate=0.08), _pick(13, 12))),
    Scenario("S30", "Peak hiring: 30% new hires, all starting day 1", "Q9", "New-hire share 10% -> 30%, no experience",
             _set(new_hire_share=0.30, new_hire_start_hours_max=0.0, new_hire_cycle_h=0.0)),
    # Q10 — equipment
    Scenario("S31", "Sorter preventive maintenance", "Q10", "Jams halved (MTBF 8 h -> 16 h), +AED 150/day",
             _set(sorter_mtbf_h=16.0, extra_cost_aed_per_day=150.0)),
    Scenario("S32", "Sorter never jams (for comparison)", "Q10", "No jams", _set(sorter_mtbf_h=0.0)),
]
BY_ID = {s.sid: s for s in SCENARIOS}


def make_config(sid: str, seed: int) -> FCConfig:
    cfg = FCConfig(seed=seed)
    cfg.headcount = copy.deepcopy(cfg.headcount)
    BY_ID[sid].apply(cfg)
    return cfg


def kpis_from_connection(con: sqlite3.Connection) -> dict:
    """Pull the scenario metrics out of the Phase 2 KPI SQL."""
    s = run_kpi(con, "kpi_summary").iloc[0]
    lab = run_kpi(con, "labor_utilization")
    lab = lab[lab["shift"] == "ALL"].set_index("role")
    cut = run_kpi(con, "cutoff_performance").set_index("promised_wave")
    daily = run_kpi(con, "daily_service")
    hb = run_kpi(con, "hourly_backlog")
    out = {
        "orders": int(s.orders),
        "on_time_rate": s.on_time_rate,
        "late_orders": int(s.late_orders),
        "avg_click_to_ready_h": s.avg_click_to_ready_h,
        "avg_click_to_ship_h": s.avg_click_to_ship_h,
        "p90_click_to_ship_h": s.p90_click_to_ship_h,
        "pick_accuracy": s.pick_accuracy,
        "avg_dock_to_stock_h": s.avg_dock_to_stock_h,
        "paid_labor_hours": s.paid_labor_hours,
        "labor_cost_aed": s.labor_cost_aed,
        "labor_cost_per_order_aed": s.labor_cost_per_order_aed,
        "on_time_10am_wave": cut.loc["10:00", "on_time_rate"],
        "worst_day_on_time": daily.on_time_rate.min(),
        "peak_open_orders": int(hb.open_orders.max()),
        "avg_open_orders_0600": hb[hb.hour_ts.str.endswith("06:00:00")].open_orders.mean(),
        "headcount_week": int(lab.headcount.sum()),
    }
    # per-week view of the run (3 measured weeks): weekly on-time, cost and late orders
    d = daily.reset_index(drop=True)
    wk = d.index // 7
    late_w = d.groupby(wk).late_orders.sum()
    ot_w = 1 - late_w / d.groupby(wk).orders.sum()
    n_w = len(ot_w)
    out.update({"weeks": n_w, "worst_week_on_time": float(ot_w.min()), "weeks_meeting_target": int((ot_w >= TARGET_ON_TIME).sum()),
                "late_orders_week": s.late_orders / n_w, "labor_cost_week_aed": s.labor_cost_aed / n_w})
    import json as _json
    cfgj = _json.loads(con.execute("select config_json from run_meta").fetchone()[0])
    other_week = cfgj.get("extra_cost_aed_per_day", 0.0) * 7
    sp = run_kpi(con, "safety_people").set_index("role")
    eq = run_kpi(con, "equipment").iloc[0]
    q = run_kpi(con, "quality").iloc[0]
    out.update({"other_cost_week_aed": other_week, "total_cost_week_aed": out["labor_cost_week_aed"] + other_week,
                "break_compliance": float(sp.break_compliance.min()), "absence_rate": float(sp.absent_shifts.sum() / sp.rostered_shifts.sum()),
                "longest_stretch_h": float(sp.max_longest_stretch_min.max() / 60), "sorter_jams_week": float(eq.jams_per_day * 7),
                "sorter_availability": float(eq.availability) if eq.availability == eq.availability else 1.0,
                "rework_share": float(q.rework_share)})
    pr = run_kpi(con, "priority_service").set_index("order_priority")
    for k in ("express", "standard"):
        out[f"on_time_{k}"] = float(pr.loc[k, "on_time_rate"]) if k in pr.index else float("nan")
    for role in ("pick", "pack", "sort", "stage", "receive", "stow"):
        out[f"util_{role}"] = lab.loc[role, "utilization"] if role in lab.index else float("nan")
    return out


def run_one(sid: str, seed: int) -> dict:
    cfg = make_config(sid, seed)
    tables = build_tables(FCSimulation(cfg).run())
    with sqlite3.connect(":memory:") as con:
        load_into(con, tables)
        k = kpis_from_connection(con)
    return {"scenario": sid, "seed": seed, **k}
