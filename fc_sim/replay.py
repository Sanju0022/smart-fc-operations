"""Compact task-log replay for the 3D dashboard.

The HTML dashboard replays the simulation task by task: every worker, order and carton follows the
real log (start / end time, worker id). This module packs the log from the SQLite database into a
small binary block (typed arrays -> byte shuffle -> zlib -> base64) with the same structure as
FCSim.toReplay() in html_dashboard/src/simcore.js, so recorded runs and browser runs share one code path.

Times are stored as 32-bit floats (rounding at most ~0.12 s over a 3-week run) to keep the file small. Rounding never
moves a time across a whole-hour boundary, so hour-start counts still equal sql/08_hourly_backlog.sql.
KPIs are never recomputed from these rounded times: they come from the SQL files.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import sqlite3
import zlib
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from .config import FCConfig

STAGE = {"pick": 0, "pack": 1, "sort": 2, "receive": 3, "stow": 4, "stage": 5}
OUTCOME = {"ok": 0, "reject_pick_error": 1, "repack": 2, "damaged": 3}
NIGHT_PREMIUM = {"N": 0.25}


def q32(x) -> np.ndarray:
    """float64 minutes -> float32, never rounding a time down onto a whole-hour boundary."""
    x = np.asarray(x, dtype=np.float64)
    q = x.astype(np.float32)
    qd = q.astype(np.float64)
    bad = (qd < x) & (np.mod(qd, 60.0) == 0.0)          # x just after an hour boundary, rounded onto it
    q[bad] = np.nextafter(q[bad], np.float32(np.inf))
    return q


def js_config(cfg: FCConfig) -> dict:
    """FCConfig -> the config keys used by the JavaScript engine (simcore.js DEFAULT)."""
    d = asdict(cfg)
    start = dt.date.fromisoformat(d.pop("start_date"))
    d["start_weekday"] = start.weekday()
    d["shifts"] = [{"name": s["name"], "start": s["start_min"], "end": s["end_min"]} for s in d["shifts"]]
    d["weekday_multiplier"] = {str(k): v for k, v in cfg.weekday_multiplier.items()}
    d["night_premium"] = dict(NIGHT_PREMIUM)
    for k, v in list(d.items()):
        if isinstance(v, tuple):
            d[k] = list(v)
    return d


def config_diff(base: dict, other: dict) -> dict:
    return {k: v for k, v in other.items() if json.dumps(base.get(k), sort_keys=True) != json.dumps(v, sort_keys=True)}


def assign_doors(trucks: pd.DataFrame, n_doors: int) -> list[int]:
    """Dock door per truck (first free door, trucks in docking order) — same rule as the model."""
    free = [0.0] * n_doors
    doors = []
    for r in trucks.itertuples():
        d = next(i for i, f in enumerate(free) if f <= r.dock_start_min + 1e-9)
        free[d] = r.dock_end_min
        doors.append(d)
    return doors


def build_replay(db: Path) -> dict:
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    q = lambda s: pd.read_sql(s, con)  # noqa: E731
    cfg = json.loads(q("select config_json from run_meta").config_json[0])
    tasks = q("select task_id, entity_type, entity_id, stage, attempt, outcome, worker_id, queued_min, start_min, end_min "
              "from tasks order by start_min, task_id")
    orders = q("select order_id, created_min, promised_cutoff_min, ready_min, ship_min, units, order_priority from orders order by order_id")
    lines = q("""select i.order_id, s.aisle, s.side, s.bay, s.level from order_items i join skus s using (sku_id)
                 order by i.order_id, i.line_no""")
    cartons = q("select carton_id, truck_id, damaged, available_min from cartons order by carton_id")
    ws = q("select worker_id, role, shift, shift_day, scheduled_start_min, scheduled_end_min, busy_min, tasks_done, overtime_min, "
           "present, new_hire, speed_mult from worker_shifts order by scheduled_start_min, worker_id")
    brk = q("select worker_id, start_min, end_min from breaks order by start_min, worker_id")
    jams = q("select start_min, end_min from equipment_events where equipment = 'sorter' order by start_min")
    it = q("select truck_id, arrival_min, dock_start_min, dock_end_min, cartons from inbound_trucks order by dock_start_min")
    ot = q("select cutoff_min, packages, express_packages from outbound_trucks order by cutoff_min")
    assert (orders.order_id.diff().dropna() == 1).all() and orders.order_id.iloc[0] == 1
    assert (cartons.carton_id.diff().dropna() == 1).all() and cartons.carton_id.iloc[0] == 1

    workers = ws[["worker_id", "role", "shift"]].drop_duplicates("worker_id").sort_values("worker_id").reset_index(drop=True)
    widx = {w: i for i, w in enumerate(workers.worker_id)}
    it = it.reset_index(drop=True)
    it["door"] = assign_doors(it, cfg["dock_doors"])
    late = orders[orders.ship_min > orders.promised_cutoff_min].groupby("promised_cutoff_min").size()
    promised = orders.groupby("promised_cutoff_min").size()
    waves = sorted(int(m) for m in cfg["cutoffs_min"])

    arrays = [
        ("t_stage", tasks.stage.map(STAGE).to_numpy(np.uint8)),
        ("t_kind", (tasks.entity_type == "carton").to_numpy(np.uint8)),
        ("t_entity", (tasks.entity_id - 1).to_numpy(np.uint32)),
        ("t_attempt", tasks.attempt.to_numpy(np.uint8)),
        ("t_outcome", tasks.outcome.map(OUTCOME).to_numpy(np.uint8)),
        ("t_worker", tasks.worker_id.map(widx).to_numpy(np.uint16)),
        ("t_queued", q32(tasks.queued_min)), ("t_start", q32(tasks.start_min)), ("t_end", q32(tasks.end_min)),
        ("o_created", q32(orders.created_min)), ("o_promised", q32(orders.promised_cutoff_min)),
        ("o_ready", q32(orders.ready_min)), ("o_ship", q32(orders.ship_min)), ("o_units", orders.units.to_numpy(np.uint8)),
        ("o_express", (orders.order_priority == "express").to_numpy(np.uint8)),
        # order lines (CSR): lines of order i are o_line_bin[o_line_start[i] : o_line_start[i+1]]
        # bin code = (aisle-1)*96 + (side R ? 48 : 0) + (bay-1)*4 + (level-1)  (same as simcore.js)
        ("o_line_start", np.concatenate([[0], np.cumsum(np.bincount(lines.order_id - 1, minlength=len(orders)))]).astype(np.uint32)),
        ("o_line_bin", ((lines.aisle - 1) * 96 + (lines.side == "R") * 48 + (lines.bay - 1) * 4 + (lines.level - 1)).to_numpy(np.uint16)),
        ("c_truck", (cartons.truck_id - 1).to_numpy(np.uint16)), ("c_damaged", cartons.damaged.to_numpy(np.uint8)),
        ("c_avail", q32(cartons.available_min)),
    ]
    blob, index = bytearray(), []
    for name, a in arrays:
        a = np.ascontiguousarray(a)
        shuffled = a.dtype.itemsize > 1
        raw = a.view(np.uint8).reshape(len(a), a.dtype.itemsize).T.tobytes() if shuffled else a.tobytes()
        index.append([name, a.dtype.name, int(len(a)), int(len(blob)), 1 if shuffled else 0])
        blob += raw
    head = {
        "arrays": index, "bytes": len(blob),
        "workers": [{"id": r.worker_id, "role": r.role, "shift": r.shift} for r in workers.itertuples()],
        "shifts": [{"worker": widx[r.worker_id], "role": r.role, "shift": r.shift, "day": int(r.shift_day),
                    "s": float(r.scheduled_start_min), "e": float(r.scheduled_end_min), "overtime": round(float(r.overtime_min), 3),
                    "busy": round(float(r.busy_min), 3), "tasks": int(r.tasks_done), "present": int(r.present), "nh": int(r.new_hire),
                    "speed": round(float(r.speed_mult), 3)} for r in ws.itertuples()],
        "breaks": [{"worker": widx[r.worker_id], "s": round(float(r.start_min), 3), "e": round(float(r.end_min), 3)} for r in brk.itertuples()],
        "jams": {"s": [round(float(x), 3) for x in jams.start_min], "e": [round(float(x), 3) for x in jams.end_min]},
        "inbound": [{"id": int(r.truck_id), "arr": round(float(r.arrival_min), 3), "ds": round(float(r.dock_start_min), 3),
                     "de": round(float(r.dock_end_min), 3), "cartons": int(r.cartons), "door": int(r.door)} for r in it.itertuples()],
        "outbound": [{"t": float(r.cutoff_min), "pkgs": int(r.packages), "express": int(r.express_packages), "missed": int(late.get(r.cutoff_min, 0)),
                      "promised": int(promised.get(r.cutoff_min, 0)), "lane": waves.index(int(r.cutoff_min % 1440))}
                     for r in ot.itertuples()],
        "window": {"t0": cfg["warmup_days"] * 1440.0, "t1": (cfg["warmup_days"] + cfg["measure_days"]) * 1440.0},
        "counts": {"tasks": int(len(tasks)), "orders": int(len(orders)), "cartons": int(len(cartons))},
    }
    return {"head": head, "z": base64.b64encode(zlib.compress(bytes(blob), 9)).decode("ascii")}
