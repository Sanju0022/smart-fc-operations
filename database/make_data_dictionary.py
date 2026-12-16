"""Write docs/DATA_DICTIONARY.md from the live database schema (types, keys, nulls) + the descriptions below.

Run:  python database/make_data_dictionary.py   (after python run_simulation.py)
"""
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "fc_baseline.db"
SCHEMA = (ROOT / "database" / "schema.sql").read_text()

TABLES = {
    "orders": ("One row per customer order.", {
        "order_id": "Order number (1, 2, 3 … in creation order)",
        "created_min": "When the order was placed (order_timestamp)",
        "sim_day": "Day of placement (0 = start_date)",
        "units": "Items in the order (item_count)",
        "order_priority": "standard or express (express = paid faster delivery: tighter promise, picked first on ties)",
        "order_type": "single_unit or multi_unit",
        "order_lines": "Number of different SKUs (rows in order_items)",
        "total_weight_kg": "Sum of quantity × SKU weight",
        "warehouse_zone": "Storage zone of all its lines (A–D), or MULTI if the lines are in more than one zone",
        "arrival_shift": "Shift on the floor when the order arrived (A, B, or OFF at night)",
        "released_min": "When the WMS released the order to the floor (next 15-minute wave)",
        "promised_cutoff_min": "Carrier truck the order must leave on (promised_dispatch_time)",
        "had_pick_error": "1 if the first pick was wrong (caught at pack → re-pick); the chance depends on the picker's experience",
        "had_pack_defect": "1 if the first pack failed QC (→ repack)",
        "pick_attempts": "Times picked (incl. rework)",
        "pack_attempts": "Times at the pack station (incl. the error check and repacks)",
        "ready_min": "Sorted and staged at the dock",
        "ship_min": "Truck it actually left on (actual_dispatch_time)",
        "ship_truck_id": "outbound_trucks.truck_id it left on",
        "order_status": "shipped / staged / in_process at the end of the run",
        "is_measured": "1 if placed inside the KPI window",
        "order_date": "Date of placement",
        "on_time": "1 if ship_min ≤ promised_cutoff_min",
        "created_ts": "created_min as a timestamp (same for every *_ts column)",
    }),
    "order_items": ("One row per order line (SKU and quantity).", {
        "order_id": "Order", "line_no": "Line number within the order", "sku_id": "SKU picked", "quantity": "Units of that SKU"}),
    "skus": ("SKU master: demand share and storage location (ABC slotting).", {
        "sku_id": "SKU number (= popularity rank)", "popularity_rank": "1 = most ordered", "demand_share": "Probability that a line is this SKU",
        "velocity_class": "A = SKUs making the first 50% of demand, B = next 30%, C = the rest", "weight_kg": "Weight of one unit",
        "zone": "Storage zone (aisles 1–2 = A, 3–4 = B, 5–6 = C, 7–8 = D)", "aisle": "Pick aisle 1–8", "side": "L or R side of the aisle",
        "bay": "Bay 1–12 (12 = next to the pick induction belt)", "level": "Shelf level 1–4 (2–3 = waist/chest height)",
        "location": "Readable location code, e.g. B04-R-12-2"}),
    "tasks": ("One row per piece of work done by a worker (orders and cartons).", {
        "task_id": "Row id (operation_id in the views)", "entity_type": "order or carton", "entity_id": "orders.order_id or cartons.carton_id",
        "stage": "pick, pack, sort, receive, stow", "attempt": "1 = first try, 2 = rework", "outcome": "ok, reject_pick_error, repack, damaged",
        "worker_id": "e.g. PI-A-03 = picker 3 on shift A", "shift": "Shift that did the task", "shift_day": "Day of that shift",
        "queued_min": "Joined the station queue (arrival_time)", "start_min": "Started (service_start_time)", "end_min": "Finished (service_end_time)",
        "wait_min": "start − queued (waiting_duration)", "duration_min": "end − start (processing_duration)"}),
    "workers": ("One row per worker on the roster.", {
        "worker_id": "Worker position", "role": "Department / station type", "shift": "Shift template", "slot": "Number within role and shift",
        "station_id": "Physical position used (PICK-CART-03, PACK-BENCH-05, …)", "new_hire": "1 = filled by someone in their first weeks (learning curve)"}),
    "worker_shifts": ("One row per rostered worker per day (no-shows included, present = 0).", {
        "worker_id": "Worker", "role": "Role", "shift": "Shift", "shift_day": "Day", "scheduled_start_min": "Shift start",
        "scheduled_end_min": "Shift end", "present": "1 = came in, 0 = no-show (absent; the shift is still paid)",
        "new_hire": "1 = new hire", "speed_mult": "Task-time multiplier that day (1 = experienced; learning curve)",
        "busy_min": "Time on tasks (productive minutes)", "tasks_done": "Tasks finished",
        "overtime_min": "Time past shift end to finish the last task", "break_min": "Minutes on a break (2 × 30 by default)",
        "blocked_min": "Minutes a sort associate waited for a jammed sorter", "max_stretch_min": "Longest time on the floor without a break (legal limit 300)",
        "is_measured": "1 inside the KPI window", "shift_date": "Date", "scheduled_min": "Paid shift length (480 min)",
        "available_min": "Time the worker could work: shift − breaks (0 if absent). Utilisation = busy / available"}),
    "breaks": ("One row per break taken.", {
        "break_id": "Row id", "worker_id": "Worker", "role": "Role", "shift": "Shift", "shift_day": "Day",
        "planned_start_min": "When the break plan said to go", "start_min": "When the worker actually went (after the task in hand)",
        "end_min": "Back at work", "duration_min": "Break length", "delay_min": "start − planned", "is_measured": "1 inside the KPI window",
        "start_ts": "Timestamp", "end_ts": "Timestamp"}),
    "equipment_events": ("One row per equipment stoppage (sorter jams).", {
        "event_id": "Row id", "equipment": "sorter", "cause": "jam", "start_min": "Sorter stopped", "end_min": "Running again",
        "duration_min": "Minutes stopped", "sim_day": "Day", "is_measured": "1 inside the KPI window", "start_ts": "Timestamp", "end_ts": "Timestamp"}),
    "outbound_trucks": ("One row per carrier departure (cut-off).", {
        "truck_id": "Departure number", "cutoff_min": "Departure time", "sim_day": "Day", "lane": "Shipping lane 1–4 (10:00, 14:00, 18:00, 21:30)",
        "packages": "Orders loaded", "express_packages": "Express orders loaded", "late_packages": "Loaded orders that were promised to an earlier truck",
        "cutoff_ts": "Departure timestamp"}),
    "inbound_trucks": ("One row per supplier truck.", {
        "truck_id": "Truck", "scheduled_min": "Planned arrival", "arrival_min": "Actual arrival", "sim_day": "Day", "cartons": "Cartons on board",
        "unload_min": "Unloading time", "dock_start_min": "Docked (a door was free)", "dock_end_min": "Unloaded",
        "is_measured": "1 inside the KPI window"}),
    "cartons": ("One row per inbound carton.", {
        "carton_id": "Carton", "truck_id": "Supplier truck", "damaged": "1 = set aside at receiving (not stowed)",
        "available_min": "Unloaded and ready to receive", "received_min": "Received", "stowed_min": "Put away in the racks",
        "arrival_min": "Truck arrival", "sim_day": "Day", "is_measured": "1 inside the KPI window"}),
    "station_capacity": ("Planned capacity per station type (from the assumptions, not measured).", {
        "station_type": "Station", "stage": "Process step", "physical_positions": "Carts, benches, desks, forklifts, doors or lanes",
        "workers_shift_a": "Staff on shift A", "workers_shift_b": "Staff on shift B", "mean_service_min": "Average minutes per unit of work",
        "units_per_worker_hour": "60 / mean service time", "capacity_per_hour_a": "Shift A capacity per hour",
        "capacity_per_hour_b": "Shift B capacity per hour", "note": "Unit and remarks"}),
    "simulation_scenarios": ("Every Phase 3 scenario and the settings it changes.", {
        "scenario_id": "S00 … ", "name": "Short name", "question": "Business question group", "change": "Plain-language change",
        "config_diff": "JSON of the settings that differ from the baseline"}),
    "run_meta": ("One row: how this database was made.", {
        "seed": "Random seed", "start_date": "Sim day 0", "measured_from": "First KPI day", "measured_to": "Last KPI day",
        "config_json": "Every assumption used (fc_sim/config.py)", "created_at": "When the file was built"}),
}
VIEWS = {
    "picking_operations / packing_operations / sorting_operations": "One row per task at that stage: operation_id, order_id, stage_name, attempt, outcome, arrival_time, service_start_time, service_end_time, processing_duration, waiting_duration, assigned_worker_id, station_id, shift_id.",
    "receiving_operations / stowing_operations": "Same columns for inbound cartons (carton_id instead of order_id).",
    "staging_operations": "One row per sorted order: lane, truck_id, staged_time, loaded_time, staging_duration (minutes waiting at the dock), on_time.",
    "dispatch_operations": "One row per carrier departure: departure_time, lane, packages, express_packages, late_packages, on_time_packages.",
    "workforce": "One row per worker per shift worked (present only): shift_id, department, assigned_station, available_minutes (shift − breaks), productive_minutes, utilization_rate, break_minutes, max_stretch_min, new_hire, speed_mult, tasks_done.",
    "attendance": "One row per rostered worker-day: status present / absent, new_hire, speed_mult.",
    "shift_schedule": "One row per date × shift × role: rostered, present, start/end, scheduled, available, break and overtime hours.",
    "stage_operations": "All task rows with the readable operation columns (the per-stage views filter it).",
}


def checks_for(table: str) -> dict:
    """column -> CHECK / UNIQUE text found on its line in schema.sql."""
    body = re.search(rf"CREATE TABLE {table} \((.*?)\n\);", SCHEMA, re.S).group(1)
    out = {}
    for line in body.splitlines():
        m = re.match(r"\s+(\w+)\s+\w+(.*)", line)
        if not m or m.group(1) in ("PRIMARY", "FOREIGN"):
            continue
        rest = m.group(2).split("--")[0].strip().rstrip(",")
        bits = re.findall(r"CHECK \((.*)\)", rest) + (["UNIQUE"] if "UNIQUE" in rest else [])
        out[m.group(1)] = "; ".join(bits)
    return out


con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
meta = con.execute("select start_date, measured_from, measured_to from run_meta").fetchone()
L = ["# Smart FC — Data Dictionary (`data/fc_baseline.db`, SQLite)", "",
     "**All data is simulated** (synthetic). Nothing comes from a real company. Schema with keys, CHECK constraints and views: "
     "`database/schema.sql`. This file is generated by `database/make_data_dictionary.py` from the live database.", "",
     f"Times are stored twice: `*_min` = minutes from {meta[0]} 00:00 (use for maths) and `*_ts` = readable timestamp. "
     f"`is_measured = 1` marks the KPI window ({meta[1]} to {meta[2]}). The first day is a warm-up and the last 2 days let work finish "
     "(no new orders), so every measured order is shipped. Every table is also exported as CSV to `data/csv/` (`python run_simulation.py`).", "",
     "**Missing values:** `ready_*`, `ship_*` (orders) and `received_*`, `stowed_*` (cartons) are empty only if that step never happened "
     "(e.g. damaged cartons are never stowed). In the measured window every order is shipped. No other column has missing values. "
     "**Cancellations** are not modelled (no order is cancelled).", ""]
for t, (desc, cols) in TABLES.items():
    n = con.execute(f"select count(*) from {t}").fetchone()[0]
    info = con.execute(f"pragma table_info({t})").fetchall()
    fks = {r[3]: f"→ {r[2]}.{r[4]}" for r in con.execute(f"pragma foreign_key_list({t})")}
    pk = [r[1] for r in info if r[5]]
    chk = checks_for(t)
    L += [f"## {t}", f"{desc} {n:,} rows. Primary key: `{', '.join(pk) if pk else '—'}`.", "",
          "| Column | Type | Null? | Key / constraint | Meaning |", "|---|---|---|---|---|"]
    for cid, name, typ, notnull, dflt, ispk in info:
        if name.endswith("_ts") and name != "created_ts" and name != "cutoff_ts" and t in ("orders", "inbound_trucks"):
            continue
        key = " ".join(x for x in ["PK" if ispk else "", fks.get(name, ""), chk.get(name, "")] if x)
        meaning = cols.get(name, "Timestamp of the matching *_min column" if name.endswith("_ts") else "")
        L.append(f"| {name} | {typ} | {'no' if notnull or ispk else 'yes'} | {key} | {meaning} |")
    if t in ("orders", "inbound_trucks"):
        L.append(f"| *_ts | TEXT | as *_min | | Timestamps of the other *_min columns |")
    L.append("")
L += ["## Views (no data copied; defined in `database/schema.sql`)", "", "| View | Rows / columns |", "|---|---|"]
L += [f"| {k} | {v} |" for k, v in VIEWS.items()]
L += ["", "## Validation rules (checked by `tests/check_phase1.py`)",
      "- Primary keys unique; foreign keys valid (`PRAGMA foreign_key_check`); every task points to a real order or carton.",
      "- The database itself rejects impossible rows (CHECK constraints): start before queue, end before start, zero units, unknown order.",
      "- queued ≤ start ≤ end for every task; release ≥ order time; ready ≥ release; ship ≥ ready; ship = a real truck departure.",
      "- Order lines add up to units, line count, weight and zone; no duplicate SKU in one order.",
      "- Every order goes pick → pack → sort (rework adds pick/pack visits); no order or worker does two things at once.",
      "- Same seed → identical data; a staffing change keeps the orders and task times identical (common random numbers)."]
(ROOT / "docs" / "DATA_DICTIONARY.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("wrote docs/DATA_DICTIONARY.md", len(L), "lines")
