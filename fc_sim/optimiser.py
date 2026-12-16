"""
Smart FC — staffing optimiser (Phase 6).

A mixed-integer linear program (solved with HiGHS through scipy.optimize.milp) chooses how many pickers,
packers and stagers start on each shift template on each day of next week, at the lowest labour cost, such that
the forecast work can always be finished before its promised carrier truck.

Deadline (earliest-deadline-first) capacity constraint, for every start hour a and every truck cut-off c:
    capacity of the role in hours [a, c - buffer)  >=  orders that arrive at/after a and are promised to trucks <= c
Roles planned: pick, pack, sort and stage (sort added in Phase 11). Capacity of one worker for one hour = 60 min x target
utilisation / minutes of work per order (measured
in the baseline simulation, so new hires' slower first weeks are included) x the share of that hour the worker is NOT on a
break (break plan and waves, config.break_plan) x the expected show-up rate (1 - absence_rate). Shifts are 8 h (legal daily
maximum is 8 working hours; the 1 h of breaks is not working time), and people_needed() turns the roster into people on
payroll with one rest day a week (max 6 shifts x 7 h = 42 h < 48 h legal weekly limit) plus cover for no-shows. Flow balance: in every hour, packers and stagers on duty must be able to keep up with the
pickers on duty (otherwise a deadline-feasible roster can still starve a downstream step just before a truck). Because the real process is random, every plan is then checked in the full
discrete-event simulation (10 simulated weeks). If it misses 98% on-time, the target utilisation is lowered
and the plan is solved again (simulation-optimisation loop).
"""
from __future__ import annotations

import copy
import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp

from .config import FCConfig, Shift
from .kpis import run_kpi
from .model import FCSimulation
from .storage import build_tables, load_into

TEMPLATES = {   # name: (start, end, pay premium)
    "A": (360, 840, 0.0),      # 06:00-14:00
    "B": (840, 1320, 0.0),     # 14:00-22:00
    "E": (240, 720, 0.0),      # 04:00-12:00 early
    "M": (600, 1080, 0.0),     # 10:00-18:00 mid
    "N": (1320, 1800, 0.25),   # 22:00-06:00 night (+25% pay)
}
SHIFTS = tuple(Shift(n, s, e) for n, (s, e, _) in TEMPLATES.items())
ROLES = ("pick", "pack", "sort", "stage")
BUFFER = {"pick": 30, "pack": 15, "sort": 10, "stage": 5}   # minutes before the truck by which the role must be done
MAX_CONCURRENT = {"pick": 20, "pack": 8, "sort": 4, "stage": 6}   # aisle congestion / pack benches / sorter induction points / lane area
# small teams need cover for one absence: with 2 sorters, one sick call halves sorting. For these roles the flow balance must
# still hold with one person missing (N - 1 rule) during the operating day 06:00-22:00 (added in Phase 11, after simulated
# weeks with an absent sorter or stager missed 98% although picking was fully staffed)
REDUNDANCY = {"sort": 1, "stage": 1}
OPERATING_HOURS = (6, 22)
PLAN_DAYS = range(1, 8)                    # Mon-Sun of next week (sim day 0 = Sunday warm-up)
N_DAYS = 10


def work_minutes_per_order(db) -> dict:
    """Hands-on minutes of each role per order in the baseline weeks (includes rework)."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    o = pd.read_sql("select count(*) n from orders where is_measured = 1", con).n[0]
    t = pd.read_sql("""select k.stage, sum(k.duration_min) m from tasks k join orders o
                       on k.entity_type='order' and o.order_id=k.entity_id where o.is_measured=1 group by k.stage""", con)
    return {r.stage: float(r.m / o) for r in t.itertuples()}


def demand_matrix(hourly: np.ndarray, cfg: FCConfig, n_days: int = N_DAYS):
    """D[h, j]: orders arriving in hour h promised to cut-off j (cut-offs over all days)."""
    cut = np.array([d * 1440 + m for d in range(n_days + 1) for m in cfg.cutoffs_min], float)
    H = len(hourly)
    D = np.zeros((H, len(cut)))
    e = cfg.express_share                                   # express orders get a shorter lead time
    for h in range(H):
        for q in range(4):                                  # spread each hour over 4 quarter-hours
            t = h * 60 + q * 15 + 7.5
            D[h, int(np.searchsorted(cut, t + cfg.min_lead_time_min))] += (1 - e) * hourly[h] / 4
            D[h, int(np.searchsorted(cut, t + cfg.express_lead_time_min))] += e * hourly[h] / 4
    return D, cut


@dataclass
class Plan:
    counts: dict            # counts[role][shift] = list of workers per sim day (len N_DAYS)
    rho: float
    cost_model: float
    status: str
    gap: float = float("nan")          # relative MIP gap reported by HiGHS (0 = proven optimal)


def break_availability(cfg: FCConfig, start_min: int, end_min: int) -> np.ndarray:
    """Share of each hour of the grid (0..23 + overnight) that a worker on a shift starting at start_min is NOT on a break,
    averaged over the break waves (a team is split evenly over the waves). Index = hour counted from the shift's day start."""
    hours = np.arange(0, 48)
    waves = max(1, cfg.break_waves)
    on_break = np.zeros(len(hours))
    for w in range(waves):
        for off, ln in cfg.break_plan:
            b0 = start_min + off + w * cfg.break_wave_offset_min
            if off >= end_min - start_min:
                continue
            b1 = b0 + ln
            on_break += np.clip(np.minimum(b1, (hours + 1) * 60) - np.maximum(b0, hours * 60), 0, 60) / 60 / waves
    return 1.0 - on_break


def people_needed(counts: dict, cfg: FCConfig = FCConfig(), conf: float = 0.95, rest_days: int = 1) -> pd.DataFrame:
    """People on payroll for a roster: every person works at most 7 - rest_days shifts a week (UAE law: at least one rest
    day; 6 x 7 working hours = 42 h <= 48 h), and enough extra people so that, with each person absent with probability
    absence_rate on any day, the busiest day is fully covered with probability `conf` (binomial, see absence_buffer)."""
    rows = []
    for r, by_s in counts.items():
        week = [sum(by_s[s][d] for s in by_s) for d in PLAN_DAYS]
        peak = max(week)
        need_shifts = sum(week)
        base_people = int(np.ceil(need_shifts / (7 - rest_days)))
        cover = absence_buffer(peak, cfg.absence_rate, conf) - peak
        rows.append({"role": r, "shifts_per_week": need_shifts, "busiest_day_people": peak, "people_for_rest_days": base_people,
                     "extra_for_absence": cover, "people_on_payroll": base_people + cover})
    return pd.DataFrame(rows)


def absence_buffer(n: int, p: float, conf: float = 0.95) -> int:
    """Smallest roster R with P(at least n of R show up) >= conf when each person is absent with probability p."""
    from scipy.stats import binom
    if n <= 0:
        return 0
    R = n
    while binom.sf(n - 1, R, 1 - p) < conf:
        R += 1
    return R


def default_counts(cfg: FCConfig) -> dict:
    return {r: {s: [cfg.headcount[r].get(s, 0)] * N_DAYS for s in TEMPLATES} for r in ROLES}


def optimise(hourly: np.ndarray, minutes: dict, rho: float, cfg: FCConfig = FCConfig(), buffer: dict | None = None,
             max_concurrent: dict | None = None, premium: dict | None = None, time_limit: float = 120) -> Plan:
    """Cheapest roster whose capacity covers every (start hour, truck) deadline window.
    buffer / max_concurrent / premium override the module defaults (used by the sensitivity analysis)."""
    BUF = {**BUFFER, **(buffer or {})}
    MAXC = {**MAX_CONCURRENT, **(max_concurrent or {})}
    PREM = {s: v[2] for s, v in TEMPLATES.items()} | (premium or {})
    D, cut = demand_matrix(hourly, cfg)
    H = len(hourly) + 48                                    # hours on the grid (incl. drain)
    base = default_counts(cfg)
    # variables: x[role, shift, day] for planned days; other days fixed to today's staffing
    roles = [r for r in ROLES if r in minutes]             # roles without a measured work rate keep today's staffing
    var = [(r, s, d) for r in roles for s in TEMPLATES for d in PLAN_DAYS]
    idx = {v: i for i, v in enumerate(var)}
    n = len(var)
    def cover(s, d, h):                                     # 1 if shift s on day d covers hour h
        st, en, _ = TEMPLATES[s]
        return 1.0 if d * 1440 + st <= h * 60 < d * 1440 + en else 0.0
    cov = {}
    for s in TEMPLATES:
        for d in range(N_DAYS):
            for h in range(H):
                if cover(s, d, h): cov.setdefault((s, d), []).append(h)
    # effective share of an hour a rostered worker can work: not on a break, and showed up today
    show = 1.0 - cfg.absence_rate
    avail = {s: break_availability(cfg, st, en) for s, (st, en, _) in TEMPLATES.items()}
    eff = lambda s, d, h: show * avail[s][h - d * 24]  # noqa: E731
    rows, lo = [], []
    for r in roles:
        rate = 60.0 * rho / minutes[r]                      # orders per worker-hour
        fixed_cap = np.zeros(H)
        var_cap = np.zeros((H, n))
        for s in TEMPLATES:
            for d in range(N_DAYS):
                for h in cov.get((s, d), []):
                    if d in PLAN_DAYS: var_cap[h, idx[(r, s, d)]] += rate * eff(s, d, h)
                    else: fixed_cap[h] += base[r][s][d] * rate * eff(s, d, h)
        cumD = D[::-1].cumsum(0)[::-1]                      # orders arriving at/after hour a, by cut-off
        for j, c in enumerate(cut):
            dl = int((c - BUF[r]) // 60)                 # last full hour usable
            if dl <= 0 or dl > H: continue
            need_by_c = cumD[:, :j + 1].sum(1)              # arriving >= a, promised to cut-offs <= c
            for a in range(0, min(dl, len(hourly))):
                need = need_by_c[a]
                if need < 0.5: continue
                rows.append(var_cap[a:dl].sum(0)); lo.append(need - fixed_cap[a:dl].sum())
        # physical limit on people working at the same time
        for h in range(H):
            rr = np.zeros(n)
            for s in TEMPLATES:
                for d in PLAN_DAYS:
                    if h in cov.get((s, d), []): rr[idx[(r, s, d)]] = 1
            if rr.any():
                fixed = sum(base[r][s][d] for s in TEMPLATES for d in range(N_DAYS) if d not in PLAN_DAYS and h in cov.get((s, d), []))
                rows.append(-rr); lo.append(fixed - MAXC[r])
    # flow balance (line balancing): in every hour, each downstream role must be able to keep up with what the
    # pickers on duty produce:  rate_r * N_r(h) >= rate_pick * N_pick(h)  <=>  N_r(h) >= N_pick(h) * m_r / m_pick.
    # Without it the MILP can leave downstream gaps (e.g. 1 stager while 15 pickers finish orders just before a truck),
    # because its deadline windows assume work is available from the moment the order arrives.
    if "pick" in roles:
        for r in [x for x in roles if x != "pick"]:
            k_ = minutes[r] / minutes["pick"]
            for h in range(H):
                rr = np.zeros(n); fixed = 0.0
                for s in TEMPLATES:
                    for d in range(N_DAYS):
                        if h not in cov.get((s, d), []):
                            continue
                        e_ = eff(s, d, h)
                        if d in PLAN_DAYS:
                            rr[idx[(r, s, d)]] += e_; rr[idx[("pick", s, d)]] -= k_ * e_
                        else:
                            fixed += (base[r][s][d] - k_ * base["pick"][s][d]) * e_
                if rr.any():
                    rows.append(rr); lo.append(-fixed)
                # N - 1 rule for small teams, in raw headcount: N_r(h) - red >= k * N_pick(h)
                red = REDUNDANCY.get(r, 0)
                if red and OPERATING_HOURS[0] <= h % 24 < OPERATING_HOURS[1] and any(d in PLAN_DAYS for d in [h // 24]):
                    rr = np.zeros(n); fixed = 0.0
                    for s in TEMPLATES:
                        for d in range(N_DAYS):
                            if h not in cov.get((s, d), []):
                                continue
                            if d in PLAN_DAYS:
                                rr[idx[(r, s, d)]] += 1; rr[idx[("pick", s, d)]] -= k_
                            else:
                                fixed += base[r][s][d] - k_ * base["pick"][s][d]
                    if rr.any():
                        rows.append(rr); lo.append(red - fixed)
    A = np.array(rows); lo = np.array(lo)
    cost = np.array([8 * cfg.hourly_rate_aed * (1 + PREM[s]) for (r, s, d) in var])
    res = milp(c=cost, constraints=LinearConstraint(A, lo, np.inf), integrality=np.ones(n),
               bounds=Bounds(0, max(MAXC.values())), options={"time_limit": time_limit, "mip_rel_gap": 1e-4})
    if res.x is None:
        return Plan(None, rho, float("nan"), res.message)
    x = np.round(res.x).astype(int)
    counts = copy.deepcopy(base)
    for (r, s, d), i in idx.items():
        counts[r][s][d] = int(x[i])
    gap = float(getattr(res, "mip_gap", float("nan")) or 0.0)
    return Plan(counts, rho, float(res.fun), res.message, gap)


# ------------------------------------------------------------------ simulate a roster on next week's demand
def next_week_config(seed: int, day_mult: tuple, counts: dict | None) -> FCConfig:
    cfg = FCConfig(seed=seed, start_date="2026-11-08", measure_days=7, day_multiplier=day_mult)
    cfg.shifts = SHIFTS
    cfg.headcount = {r: {"A": v["A"], "B": v["B"]} for r, v in copy.deepcopy(FCConfig().headcount).items()}
    if counts is not None:
        cfg.headcount_by_day = {r: {s: list(v) for s, v in counts[r].items()} for r in counts}
    return cfg


def evaluate(seed: int, day_mult: tuple, counts: dict | None, label: str) -> dict:
    cfg = next_week_config(seed, day_mult, counts)
    t = build_tables(FCSimulation(cfg).run())
    with sqlite3.connect(":memory:") as con:
        load_into(con, t)
        s = run_kpi(con, "kpi_summary").iloc[0]
        lab = run_kpi(con, "labor_utilization")
    ws = t["worker_shifts"]; ws = ws[ws.is_measured == 1]
    prem = ws["shift"].map(lambda x: TEMPLATES.get(x, (0, 0, 0.0))[2])
    cost = float(((ws.scheduled_min + ws.overtime_min) / 60 * cfg.hourly_rate_aed * (1 + prem)).sum())
    allr = lab[lab["shift"] == "ALL"].set_index("role")
    daily = t["orders"][t["orders"].is_measured == 1].groupby("order_date").on_time.mean()
    return {"plan": label, "seed": seed, "orders": int(s.orders), "on_time_rate": float(s.on_time_rate),
            "late_orders": int(s.late_orders), "worst_day_on_time": float(daily.min()),
            "labour_cost_aed": cost, "cost_per_order_aed": cost / s.orders,
            "pick_shifts": int((ws.role == "pick").sum()), "pack_shifts": int((ws.role == "pack").sum()), "stage_shifts": int((ws.role == "stage").sum()),
            "sort_shifts": int((ws.role == "sort").sum()), "util_sort": float(allr.loc["sort", "utilization"]),
            "util_pick": float(allr.loc["pick", "utilization"]), "util_pack": float(allr.loc["pack", "utilization"]), "util_stage": float(allr.loc["stage", "utilization"]),
            "night_shifts": int((ws["shift"] == "N").sum())}
