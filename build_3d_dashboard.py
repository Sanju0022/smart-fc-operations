"""Build the standalone 3D HTML dashboard: Smart_FC_3D_Dashboard.html (one file, works offline).

Usage:  python build_3d_dashboard.py

All numbers come from data/fc_baseline.db through the same KPI SQL files (sql/*.sql),
plus the Phase 3 scenario summary. Three.js and ECharts are bundled inside the file.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from fc_sim import FCConfig
from fc_sim import forecast as F
from fc_sim import optimiser as O
from fc_sim import scenarios as SC
from fc_sim.kpis import run_all_kpis
from fc_sim.replay import build_replay, config_diff, js_config

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "fc_baseline.db"
SRC = ROOT / "html_dashboard"
OUT = ROOT / "Smart_FC_3D_Dashboard.html"
ROLES = ["receive", "stow", "pick", "pack", "sort", "stage"]


def _r(x, n=4):
    """Round floats (n=None keeps full precision, used for every KPI value)."""
    if isinstance(x, (float, np.floating)):
        return float(x) if n is None else round(float(x), n)
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


def records(df: pd.DataFrame, n=None) -> list[dict]:
    return [{k: _r(v, n) for k, v in row.items()} for row in df.to_dict("records")]


def build_payload() -> dict:
    k = run_all_kpis(DB)
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    q = lambda s: pd.read_sql(s, con)  # noqa: E731
    meta = q("select * from run_meta").iloc[0]
    cfg = json.loads(meta.config_json)
    t0 = cfg["warmup_days"] * 1440.0
    t1 = (cfg["warmup_days"] + cfg["measure_days"]) * 1440.0
    hours = np.arange(t0, t1, 60.0)

    # ---- hour-by-hour flows (tasks finished in each hour, orders placed in each hour)
    tasks = q("select stage, entity_type, entity_id, end_min from tasks where end_min >= %f and end_min < %f" % (t0, t1))
    tasks["h"] = ((tasks.end_min - t0) // 60).astype(int)
    done = {st: np.bincount(tasks[tasks.stage == st].h, minlength=len(hours)).tolist() for st in ROLES}
    orders = q("select order_id, created_min, promised_cutoff_min, ship_min, on_time, units from orders")
    placed = orders[(orders.created_min >= t0) & (orders.created_min < t1)]
    placed_h = np.bincount(((placed.created_min - t0) // 60).astype(int), minlength=len(hours)).tolist()

    # ---- workers on shift at each hour snapshot
    sh = q("select role, scheduled_start_min, scheduled_end_min from worker_shifts where present = 1")
    on_shift = {r: [int(((sh.role == r) & (sh.scheduled_start_min <= t) & (sh.scheduled_end_min > t)).sum()) for t in hours]
                for r in ROLES}

    # ---- cartons stowed since the start of the week
    stowed = np.sort(q("select stowed_min from cartons where stowed_min is not null").stowed_min.to_numpy())
    base = np.searchsorted(stowed, t0, "right")
    stowed_week = [int(np.searchsorted(stowed, t, "right") - base) for t in hours]

    # ---- inbound trucks with their dock door (3 doors, first free door)
    it = q("select truck_id, arrival_min, dock_start_min, dock_end_min, cartons from inbound_trucks "
           "where arrival_min >= %f and arrival_min < %f order by dock_start_min" % (t0, t1))
    dmg = q("select truck_id, sum(damaged) d from cartons group by truck_id").set_index("truck_id").d
    free = [0.0] * cfg["dock_doors"]
    inbound = []
    for r in it.itertuples():
        door = next(i for i, f in enumerate(free) if f <= r.dock_start_min + 1e-9)
        free[door] = r.dock_end_min
        inbound.append({"id": int(r.truck_id), "arr": _r(r.arrival_min, 2), "ds": _r(r.dock_start_min, 2),
                        "de": _r(r.dock_end_min, 2), "cartons": int(r.cartons), "damaged": int(dmg.get(r.truck_id, 0)),
                        "door": door})

    # ---- outbound carrier trucks: packages loaded and orders that missed this truck
    ot = q("select cutoff_min, cutoff_ts, packages, express_packages from outbound_trucks where cutoff_min > %f and cutoff_min <= %f" % (t0, t1))
    late = orders[orders.on_time == 0].groupby("promised_cutoff_min").size()
    promised = orders.groupby("promised_cutoff_min").size()
    waves = sorted({int(m) for m in cfg["cutoffs_min"]})
    outbound = [{"t": _r(r.cutoff_min, 2), "ts": r.cutoff_ts, "pkgs": int(r.packages), "express": int(r.express_packages),
                 "missed": int(late.get(r.cutoff_min, 0)), "promised": int(promised.get(r.cutoff_min, 0)),
                 "lane": waves.index(int(r.cutoff_min % 1440))} for r in ot.itertuples()]

    hb = k["hourly_backlog"]
    hourly = [{"t": _r(r.hour_min, 2), "ts": r.hour_ts, "open": int(r.open_orders), "pick": int(r.pick_queue),
               "pack": int(r.pack_queue), "sort": int(r.sort_queue), "stage": int(r.stage_queue), "staged": int(r.staged_orders),
               "receive": int(r.receive_queue), "stow": int(r.stow_queue)} for r in hb.itertuples()]

    sc = pd.read_csv(ROOT / "reports" / "scenario_summary.csv")
    scen = records(sc[["scenario", "name", "question", "change", "on_time_rate", "on_time_ci95", "share_runs_meeting_target",
                       "late_orders", "util_pick", "util_pack", "util_receive", "avg_dock_to_stock_h", "headcount_week",
                       "delta_cost_aed", "labor_cost_aed", "labor_cost_per_order_aed"]])

    return {
        "meta": {"seed": int(meta.seed), "start_date": meta.start_date, "measured_from": meta.measured_from,
                 "measured_to": meta.measured_to, "t0": t0, "t1": t1, "cutoffs": waves,
                 "shifts": [{"name": s["name"], "start": s["start_min"], "end": s["end_min"]} for s in cfg["shifts"]],
                 "headcount": cfg["headcount"], "dock_doors": cfg["dock_doors"], "rate_aed": cfg["hourly_rate_aed"]},
        "targets": {"on_time_rate": 0.98, "pick_accuracy": 0.995, "pack_first_pass_yield": 0.995,
                    "carton_damage_rate": 0.01, "util_low": 0.75, "util_high": 0.90, "util_red": 0.97},
        "hourly": hourly,
        "done": done, "placed": placed_h, "on_shift": on_shift, "stowed_week": stowed_week,
        "inbound": inbound, "outbound": outbound,
        "kpi": {name: records(df) for name, df in k.items()},
        "scenarios": scen,
    }


def build_phase6() -> dict:
    """What-if lab presets (both weeks), demand forecast and staffing plan for the charts."""
    # the lab simulates ONE normal week (2-8 Nov) so a browser run takes seconds; the presets are the Phase 3 scenario changes
    lab_week = dict(start_date="2026-11-01", measure_days=7)
    base = js_config(FCConfig(**lab_week))
    def lab_cfg(sid):
        c = SC.make_config(sid, base["seed"]); c.start_date, c.measure_days = lab_week["start_date"], lab_week["measure_days"]; return c
    this = {"id": "this", "name": "Normal week · 2–8 Nov", "start_date": lab_week["start_date"], "base": base, "defaults": ["S00", "S01"],
            "presets": [{"id": s.sid, "name": "Today's staffing (baseline)" if s.sid == "S00" else s.name, "change": s.change,
                         "cfg": config_diff(base, js_config(lab_cfg(s.sid)))} for s in SC.SCENARIOS]}
    out = {"lab": {"worlds": [this]}, "forecast": None, "plan": None}
    summ = ROOT / "data" / "forecast_optimise_summary.json"
    if not summ.exists():
        return out
    S6 = json.loads(summ.read_text())
    dm = F.next_week_day_multipliers(S6["true_next_week_level"])
    cfg0 = FCConfig()
    nxt = O.next_week_config(base["seed"], dm, None)
    nbase = js_config(nxt)
    plus1 = {**O.default_counts(cfg0), "pick": {**O.default_counts(cfg0)["pick"], "B": [12] * O.N_DAYS}}
    rec = S6["recommended_basis"]
    pres = [{"id": "N0", "name": "Today's staffing", "change": "Pick 12 / 11, pack 6 / 6 every day", "cfg": {}},
            {"id": "N1", "name": "+1 picker, shift B (Phase 3 fix)", "change": "Pick 12 / 12 every day",
             "cfg": config_diff(nbase, js_config(O.next_week_config(base["seed"], dm, plus1)))},
            {"id": "N2", "name": "Optimised roster (recommended)", "change": "MILP roster built on the P90 forecast (cheapest plan that passed 10 simulated weeks)",
             "cfg": config_diff(nbase, js_config(O.next_week_config(base["seed"], dm, S6["plans"][rec]["counts"])))}]
    for b, p in S6["plans"].items():
        if b != rec:
            pres.append({"id": "N3", "name": "Optimised roster (point forecast)", "change": "MILP roster built on the point forecast",
                         "cfg": config_diff(nbase, js_config(O.next_week_config(base["seed"], dm, p["counts"])))})
    out["lab"]["worlds"].append({"id": "next", "name": "Next week · 9–15 Nov (11.11 sale)", "start_date": nxt.start_date, "base": nbase,
                                 "defaults": ["N0", "N2"], "presets": pres})
    fut = pd.read_csv(ROOT / "data" / "forecast_next_week.csv")
    hist = pd.read_csv(ROOT / "data" / "forecast_history.csv")
    daily = fut.groupby("date")[["forecast", "upper", "lower", "actual"]].sum().reset_index()
    hd = hist.groupby("date").agg(orders=("orders", "sum"), promo=("promo", "first")).reset_index()
    out["forecast"] = {"best_model": S6["best_model"], "backtest": records(pd.DataFrame(S6["backtest"]), 6), "accuracy": S6["accuracy_on_actual"],
                       "days_inside": S6["days_inside_upper_band"], "upper_ratio": S6["upper_ratio"], "daily": records(daily, 2),
                       "history": records(hd)}
    out["plan"] = {"basis": rec, "rho": S6["final_target_utilisation"], "counts": S6["plans"][rec]["counts"], "today": O.default_counts(cfg0),
                   "templates": {k: list(v) for k, v in O.TEMPLATES.items()}, "comparison": S6["comparison"], "iterations": S6["iterations"],
                   "minutes": S6["minutes_per_order"], "seeds": S6["seeds"], "start_date": nxt.start_date}
    return out


GAME_REF = SRC / "game_reference.json"


def build_game(base: dict) -> dict:
    """Coach's reference plan per game level, computed with the browser engine in Node (tools/game_reference.js).
    Cached in html_dashboard/game_reference.json and recomputed when the engine, the game rules or the base config change."""
    import hashlib
    import subprocess
    import tempfile
    key = hashlib.sha256((SRC / "src" / "simcore.js").read_bytes() + (SRC / "src" / "gamecore.js").read_bytes()
                         + (ROOT / "tools" / "game_reference.js").read_bytes() + json.dumps(base, sort_keys=True).encode()).hexdigest()
    if GAME_REF.exists():
        ref = json.loads(GAME_REF.read_text())
        if ref.get("key") == key:
            return {"base": base, **ref}
    with tempfile.TemporaryDirectory() as d:
        bp, op = Path(d) / "base.json", Path(d) / "out.json"
        bp.write_text(json.dumps(base))
        subprocess.run(["node", str(ROOT / "tools" / "game_reference.js"), str(bp), str(op)], check=True)
        ref = json.loads(op.read_text())
    ref["key"] = key
    GAME_REF.write_text(json.dumps(ref, indent=1))
    return {"base": base, **ref}


def build() -> Path:
    payload = build_payload()
    payload.update(build_phase6())
    world = payload["lab"]["worlds"][0]
    payload["game"] = build_game({**world["base"], "start_date": world["start_date"]})
    payload["replay"] = build_replay(DB)
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    tpl = (SRC / "template.html").read_text(encoding="utf-8")
    three = (SRC / "vendor" / "three.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    ech = (SRC / "vendor" / "echarts.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    src = lambda n: (SRC / "src" / n).read_text(encoding="utf-8").replace("</script", "<\\/script")
    # order matters: our own code first, the big libraries last (they may contain placeholder-like text)
    ffl = (SRC / "vendor" / "fflate.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    html = (tpl.replace("/*__CSS__*/", src("style.css")).replace("/*__SCENE__*/", src("scene.js"))
               .replace("/*__MODELS__*/", src("models.js")).replace("/*__ACTORS__*/", src("actors.js"))
               .replace("/*__REPLAY__*/", src("replay.js")).replace("/*__SIMCORE__*/", src("simcore.js"))
               .replace("/*__GAMECORE__*/", src("gamecore.js")).replace("/*__GAME__*/", src("game.js"))
               .replace("/*__APP__*/", src("app.js")).replace("/*__DATA__*/null", data)
               .replace("/*__FFLATE__*/", ffl).replace("/*__ECHARTS__*/", ech).replace("/*__THREE__*/", three))
    OUT.write_text(html, encoding="utf-8")
    # the same page, served by Streamlit as a two-way component (dashboard/twin3d.py)
    comp = ROOT / "dashboard" / "components" / "fc_twin"
    comp.mkdir(parents=True, exist_ok=True)
    (comp / "index.html").write_text(html, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    p = build()
    print(f"Saved {p.name} ({p.stat().st_size / 1e6:.1f} MB) — double-click it to open.")
