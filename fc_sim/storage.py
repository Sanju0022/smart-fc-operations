"""Write simulation output to SQLite (tables documented in docs/DATA_DICTIONARY.md)."""
from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from .model import FCSimulation


def _ts(start: dt.datetime, minutes):
    if minutes is None or (isinstance(minutes, float) and pd.isna(minutes)):
        return None
    return (start + dt.timedelta(minutes=float(minutes))).strftime("%Y-%m-%d %H:%M:%S")


def build_tables(sim: FCSimulation) -> dict[str, pd.DataFrame]:
    c = sim.cfg
    start = dt.datetime.fromisoformat(c.start_date)
    first_measured, last_measured = c.warmup_days, c.warmup_days + c.measure_days - 1

    def day_date(d):
        return (start + dt.timedelta(days=int(d))).strftime("%Y-%m-%d")

    # orders
    orders = pd.DataFrame([{k: v for k, v in o.items() if not k.startswith("_")}
                           for o in sim.orders.values()])
    orders["ship_min"] = orders["ship_min"].astype(float)
    orders["ship_truck_id"] = orders["ship_truck_id"].astype("Int64")
    tod = orders["created_min"] % 1440
    orders.insert(orders.columns.get_loc("released_min"), "arrival_shift", "OFF")
    for sh in c.shifts:                                   # shift on the floor when the order arrived
        a0, a1 = sh.start_min % 1440, sh.end_min % 1440
        inside = (tod >= a0) & (tod < a1) if a0 < a1 else (tod >= a0) | (tod < a1)
        orders.loc[inside & (orders["arrival_shift"] == "OFF"), "arrival_shift"] = sh.name
    orders["order_status"] = np.where(orders["ship_min"].notna(), "shipped",
                                      np.where(orders["ready_min"].notna(), "staged", "in_process"))
    orders["is_measured"] = orders["sim_day"].between(first_measured, last_measured).astype(int)
    orders["order_date"] = orders["sim_day"].map(day_date)
    # an order never shipped by the end of the run has missed its promised truck -> late (on_time = 0), never "unknown"
    orders["on_time"] = (orders["ship_min"] <= orders["promised_cutoff_min"]).astype(float)
    orders.loc[orders["ship_min"].isna() & (orders["promised_cutoff_min"] >= c.total_days * 1440), "on_time"] = None
    for col in ["created_min", "released_min", "promised_cutoff_min", "ready_min", "ship_min"]:
        orders[col.replace("_min", "_ts")] = orders[col].map(lambda m: _ts(start, m))
    items = pd.DataFrame(sim.order_lines)
    skus = pd.DataFrame(sim.skus)

    # inbound trucks + cartons
    trucks = pd.DataFrame([{k: v for k, v in t.items() if not k.startswith("_")}
                           for t in sim.inbound_trucks]).sort_values("truck_id")
    trucks["is_measured"] = trucks["sim_day"].between(first_measured, last_measured).astype(int)
    for col in ["scheduled_min", "arrival_min", "dock_start_min", "dock_end_min"]:
        trucks[col.replace("_min", "_ts")] = trucks[col].map(lambda m: _ts(start, m))

    cartons = pd.DataFrame([{k: v for k, v in ct.items() if not k.startswith("_")}
                            for ct in sim.cartons.values()])
    cartons = cartons.merge(trucks[["truck_id", "arrival_min", "sim_day", "is_measured"]],
                            on="truck_id", how="left")
    cartons["damaged"] = cartons["damaged"].astype(int)

    # tasks
    tasks = pd.DataFrame(sim.tasks)
    tasks.insert(0, "task_id", range(1, len(tasks) + 1))
    tasks["wait_min"] = tasks["start_min"] - tasks["queued_min"]
    tasks["duration_min"] = tasks["end_min"] - tasks["start_min"]
    for col in ["queued_min", "start_min", "end_min"]:
        tasks[col.replace("_min", "_ts")] = tasks[col].map(lambda m: _ts(start, m))

    # worker shifts + workers (station = the physical position the worker uses)
    shifts = pd.DataFrame(sim.shift_log)
    station_prefix = {"pick": "PICK-CART", "pack": "PACK-BENCH", "sort": "SORT-INDUCT", "stage": "STAGE-LANE",
                      "receive": "RECV-DESK", "stow": "FORKLIFT"}
    workers = pd.DataFrame(sim.positions).drop_duplicates("worker_id").reset_index(drop=True)
    workers = workers[workers.worker_id.isin(shifts.worker_id)].reset_index(drop=True)   # positions never rostered are dropped
    workers["station_id"] = [f"{station_prefix[r]}-{k:02d}" for r, k in zip(workers.role, workers.slot)]
    workers = workers[["worker_id", "role", "shift", "slot", "station_id", "new_hire"]]
    shifts["is_measured"] = shifts["shift_day"].between(first_measured, last_measured).astype(int)
    shifts["shift_date"] = shifts["shift_day"].map(day_date)
    shifts["scheduled_min"] = shifts["scheduled_end_min"] - shifts["scheduled_start_min"]
    # time the worker could work = on the floor and not on a break (0 when absent); utilisation uses this
    shifts["available_min"] = np.where(shifts["present"] == 1, shifts["scheduled_min"] - shifts["break_min"], 0.0)

    breaks = pd.DataFrame(sim.break_log, columns=["worker_id", "role", "shift", "shift_day", "planned_start_min", "start_min", "end_min"])
    breaks.insert(0, "break_id", range(1, len(breaks) + 1))
    breaks["duration_min"] = breaks["end_min"] - breaks["start_min"]
    breaks["delay_min"] = breaks["start_min"] - breaks["planned_start_min"]
    breaks["is_measured"] = breaks["shift_day"].between(first_measured, last_measured).astype(int)
    for col in ["start_min", "end_min"]:
        breaks[col.replace("_min", "_ts")] = breaks[col].map(lambda m: _ts(start, m))

    jams = pd.DataFrame(sim.jams, columns=["start_min", "end_min"])
    jams.insert(0, "event_id", range(1, len(jams) + 1))
    jams.insert(1, "equipment", "sorter")
    jams.insert(2, "cause", "jam")
    jams["duration_min"] = jams["end_min"] - jams["start_min"]
    jams["sim_day"] = (jams["start_min"] // 1440).astype(int)
    jams["is_measured"] = jams["sim_day"].between(first_measured, last_measured).astype(int)
    for col in ["start_min", "end_min"]:
        jams[col.replace("_min", "_ts")] = jams[col].map(lambda m: _ts(start, m))

    out_trucks = pd.DataFrame(sim.outbound_trucks)
    out_trucks["cutoff_ts"] = out_trucks["cutoff_min"].map(lambda m: _ts(start, m))

    for df in (orders, trucks, cartons):
        for col in df.columns:
            if df[col].dtype == bool:
                df[col] = df[col].astype(int)

    station_capacity = _station_capacity(c)

    meta = pd.DataFrame([{
        "seed": c.seed, "start_date": c.start_date,
        "measured_from": day_date(first_measured), "measured_to": day_date(last_measured),
        "config_json": c.to_json(),
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
    }])

    # parents before children (foreign keys)
    return {"run_meta": meta, "skus": skus, "outbound_trucks": out_trucks, "orders": orders, "order_items": items,
            "inbound_trucks": trucks, "cartons": cartons, "workers": workers, "worker_shifts": shifts,
            "tasks": tasks, "breaks": breaks, "equipment_events": jams, "station_capacity": station_capacity}


def _station_capacity(c) -> pd.DataFrame:
    """Planned capacity per station type from the configuration (assumptions, not measurements)."""
    k = np.arange(1, c.max_units_per_order + 1)
    pk = c.units_geometric_p * (1 - c.units_geometric_p) ** (k - 1)
    pk[-1] += 1 - pk.sum()                               # units are capped at max_units_per_order
    mean_units = float((k * pk).sum())
    hc = c.headcount
    rows = [("pick", "pick", 24, c.pick_base_min + c.pick_per_unit_min * mean_units, "orders", "carts; pick time = base + per unit"),
            ("pack", "pack", 10, c.pack_base_min + c.pack_per_unit_min * mean_units, "orders", "pack benches"),
            ("sort", "sort", 4, c.sort_mean_min, "orders", "sorter induction points"),
            ("staging", "stage", 4, c.stage_mean_min, "orders", "dispatch associates moving packages into the 4 truck lanes"),
            ("receive", "receive", 6, c.receive_mean_min, "cartons", "receiving desks"),
            ("stow", "stow", 9, c.stow_mean_min, "cartons", "forklifts"),
            ("inbound_dock", "unload", c.dock_doors, c.unload_min_per_carton, "cartons", "dock doors (unloading, no staff)"),
            ("order_release", "release", 1, None, "orders", f"WMS releases orders to the floor in waves every {c.release_interval_min} min; a system step, no staff"),
            ("outbound_lane", "dispatch", len(c.cutoffs_min), None, "orders", "one shipping lane per carrier truck; the truck takes every staged package at its cut-off")]
    out = []
    for st_type, stage, pos, mean, unit, note in rows:
        a = hc.get(stage, {}).get("A", 0); b = hc.get(stage, {}).get("B", 0)
        per = 60.0 / mean if mean else None
        out.append({"station_type": st_type, "stage": stage, "physical_positions": pos, "workers_shift_a": a, "workers_shift_b": b,
                    "mean_service_min": mean, "units_per_worker_hour": per,
                    "capacity_per_hour_a": (per * (a if stage in hc else pos)) if per else None,
                    "capacity_per_hour_b": (per * (b if stage in hc else pos)) if per else None,
                    "note": f"{unit}; {note}"})
    return pd.DataFrame(out)


SCHEMA = Path(__file__).resolve().parents[1] / "database" / "schema.sql"


INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_items_sku ON order_items(sku_id)",
    "CREATE INDEX IF NOT EXISTS ix_orders_truck ON orders(ship_truck_id)",
    "CREATE INDEX IF NOT EXISTS ix_shifts_worker ON worker_shifts(worker_id, shift_day)",
    "CREATE INDEX IF NOT EXISTS ix_orders_day ON orders(sim_day)",
    "CREATE INDEX IF NOT EXISTS ix_tasks_entity ON tasks(entity_type, entity_id)",
    "CREATE INDEX IF NOT EXISTS ix_tasks_stage ON tasks(stage, shift_day)",
    "CREATE INDEX IF NOT EXISTS ix_tasks_worker ON tasks(worker_id)",
    "CREATE INDEX IF NOT EXISTS ix_cartons_truck ON cartons(truck_id)",
    "CREATE INDEX IF NOT EXISTS ix_tasks_queue ON tasks(stage, queued_min, start_min)",
    "CREATE INDEX IF NOT EXISTS ix_orders_created ON orders(created_min, ready_min)",
    "CREATE INDEX IF NOT EXISTS ix_breaks_worker ON breaks(worker_id, shift_day)",
]


def load_into(con: sqlite3.Connection, tables: dict[str, pd.DataFrame], check_keys: bool = False) -> sqlite3.Connection:
    """Create the schema (database/schema.sql: keys, CHECK constraints, views) and insert all tables.
    check_keys=True also enforces foreign keys while inserting (used for the saved baseline)."""
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.execute(f"PRAGMA foreign_keys = {'ON' if check_keys else 'OFF'}")
    for name, df in tables.items():
        df.to_sql(name, con, index=False, if_exists="append", chunksize=50000)
    for sql in INDEXES:
        con.execute(sql)
    con.commit()
    return con


def write_sqlite(tables: dict[str, pd.DataFrame], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as con:
        load_into(con, tables, check_keys=True)
        bad = con.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise ValueError(f"foreign key check failed: {bad[:5]}")
    return path


def export_csv(db_path: str | Path, out_dir: str | Path) -> dict[str, int]:
    """Every table and operation view as CSV (data/csv/)."""
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    names = ["orders", "order_items", "skus", "picking_operations", "packing_operations", "sorting_operations",
             "release_operations", "staging_operations", "dispatch_operations", "receiving_operations", "stowing_operations",
             "workforce", "shift_schedule", "attendance", "breaks", "equipment_events", "station_capacity",
             "simulation_scenarios", "inbound_trucks", "cartons"]
    rows = {}
    with sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True) as con:
        for n in names:
            df = pd.read_sql(f"SELECT * FROM {n}", con)
            df.to_csv(out / f"{n}.csv", index=False); rows[n] = len(df)
    return rows
