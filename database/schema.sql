-- Smart FC — SQLite schema (all data is SIMULATED; see docs/DATA_DICTIONARY.md).
-- Times: *_min = simulated minutes from run_meta.start_date 00:00; *_ts = the same moment as text.
-- Base tables are written by fc_sim/storage.py; the views below give one table per operation
-- (picking_operations, packing_operations, ...) without copying data.
PRAGMA foreign_keys = ON;

CREATE TABLE run_meta (
    seed            INTEGER NOT NULL,
    start_date      TEXT    NOT NULL,
    measured_from   TEXT    NOT NULL,
    measured_to     TEXT    NOT NULL,
    config_json     TEXT    NOT NULL,
    created_at      TEXT    NOT NULL
);

CREATE TABLE skus (
    sku_id          INTEGER PRIMARY KEY,
    popularity_rank INTEGER NOT NULL UNIQUE,
    demand_share    REAL    NOT NULL CHECK (demand_share > 0 AND demand_share < 1),
    velocity_class  TEXT    NOT NULL CHECK (velocity_class IN ('A', 'B', 'C')),
    weight_kg       REAL    NOT NULL CHECK (weight_kg > 0),
    zone            TEXT    NOT NULL,
    aisle           INTEGER NOT NULL CHECK (aisle >= 1),
    side            TEXT    NOT NULL CHECK (side IN ('L', 'R')),
    bay             INTEGER NOT NULL CHECK (bay >= 1),
    level           INTEGER NOT NULL CHECK (level >= 1),
    location        TEXT    NOT NULL
);

CREATE TABLE outbound_trucks (
    truck_id         INTEGER PRIMARY KEY,
    cutoff_min       REAL    NOT NULL,
    sim_day          INTEGER NOT NULL,
    lane             INTEGER NOT NULL CHECK (lane BETWEEN 1 AND 4),
    packages         INTEGER NOT NULL CHECK (packages >= 0),
    express_packages INTEGER NOT NULL CHECK (express_packages BETWEEN 0 AND packages),
    late_packages    INTEGER NOT NULL CHECK (late_packages BETWEEN 0 AND packages),
    cutoff_ts        TEXT    NOT NULL
);

CREATE TABLE orders (
    order_id            INTEGER PRIMARY KEY,
    created_min         REAL    NOT NULL CHECK (created_min >= 0),
    sim_day             INTEGER NOT NULL,
    units               INTEGER NOT NULL CHECK (units >= 1),
    order_priority      TEXT    NOT NULL CHECK (order_priority IN ('standard', 'express')),
    order_type          TEXT    NOT NULL CHECK (order_type IN ('single_unit', 'multi_unit')),
    order_lines         INTEGER NOT NULL CHECK (order_lines BETWEEN 1 AND units),
    total_weight_kg     REAL    NOT NULL CHECK (total_weight_kg > 0),
    warehouse_zone      TEXT    NOT NULL,
    arrival_shift       TEXT    NOT NULL,
    released_min        REAL    NOT NULL CHECK (released_min >= created_min),
    promised_cutoff_min REAL    NOT NULL CHECK (promised_cutoff_min > created_min),
    had_pick_error      INTEGER NOT NULL CHECK (had_pick_error IN (0, 1)),
    had_pack_defect     INTEGER NOT NULL CHECK (had_pack_defect IN (0, 1)),
    pick_attempts       INTEGER NOT NULL CHECK (pick_attempts >= 0),
    pack_attempts       INTEGER NOT NULL CHECK (pack_attempts >= 0),
    ready_min           REAL    CHECK (ready_min IS NULL OR ready_min >= released_min),
    ship_min            REAL    CHECK (ship_min IS NULL OR ship_min >= ready_min),
    ship_truck_id       INTEGER REFERENCES outbound_trucks(truck_id),
    order_status        TEXT    NOT NULL CHECK (order_status IN ('shipped', 'staged', 'in_process')),
    is_measured         INTEGER NOT NULL CHECK (is_measured IN (0, 1)),
    order_date          TEXT    NOT NULL,
    on_time             INTEGER CHECK (on_time IN (0, 1)),
    created_ts          TEXT    NOT NULL,
    released_ts         TEXT    NOT NULL,
    promised_cutoff_ts  TEXT    NOT NULL,
    ready_ts            TEXT,
    ship_ts             TEXT
);

CREATE TABLE order_items (
    order_id    INTEGER NOT NULL REFERENCES orders(order_id),
    line_no     INTEGER NOT NULL CHECK (line_no >= 1),
    sku_id      INTEGER NOT NULL REFERENCES skus(sku_id),
    quantity    INTEGER NOT NULL CHECK (quantity >= 1),
    PRIMARY KEY (order_id, line_no)
);

CREATE TABLE inbound_trucks (
    truck_id       INTEGER PRIMARY KEY,
    scheduled_min  REAL    NOT NULL,
    arrival_min    REAL    NOT NULL CHECK (arrival_min >= 0),
    sim_day        INTEGER NOT NULL,
    cartons        INTEGER NOT NULL CHECK (cartons > 0),
    unload_min     REAL    NOT NULL CHECK (unload_min > 0),
    dock_start_min REAL    CHECK (dock_start_min IS NULL OR dock_start_min >= arrival_min),
    dock_end_min   REAL    CHECK (dock_end_min IS NULL OR dock_end_min >= dock_start_min),
    is_measured    INTEGER NOT NULL CHECK (is_measured IN (0, 1)),
    scheduled_ts   TEXT    NOT NULL,
    arrival_ts     TEXT    NOT NULL,
    dock_start_ts  TEXT,
    dock_end_ts    TEXT
);

CREATE TABLE cartons (
    carton_id     INTEGER PRIMARY KEY,
    truck_id      INTEGER NOT NULL REFERENCES inbound_trucks(truck_id),
    damaged       INTEGER NOT NULL CHECK (damaged IN (0, 1)),
    available_min REAL,
    received_min  REAL    CHECK (received_min IS NULL OR received_min >= available_min),
    stowed_min    REAL    CHECK (stowed_min IS NULL OR stowed_min >= received_min),
    arrival_min   REAL    NOT NULL,
    sim_day       INTEGER NOT NULL,
    is_measured   INTEGER NOT NULL CHECK (is_measured IN (0, 1))
);

CREATE TABLE workers (
    worker_id   TEXT    PRIMARY KEY,
    role        TEXT    NOT NULL CHECK (role IN ('pick', 'pack', 'sort', 'stage', 'receive', 'stow')),
    shift       TEXT    NOT NULL,
    slot        INTEGER NOT NULL CHECK (slot >= 1),
    station_id  TEXT    NOT NULL,
    new_hire    INTEGER NOT NULL CHECK (new_hire IN (0, 1))   -- position filled by someone in their first weeks
);

CREATE TABLE worker_shifts (
    worker_id           TEXT    NOT NULL REFERENCES workers(worker_id),
    role                TEXT    NOT NULL,
    shift               TEXT    NOT NULL,
    shift_day           INTEGER NOT NULL,
    scheduled_start_min REAL    NOT NULL,
    scheduled_end_min   REAL    NOT NULL CHECK (scheduled_end_min > scheduled_start_min),
    present             INTEGER NOT NULL CHECK (present IN (0, 1)),       -- 0 = no-show (row kept: the shift is paid)
    new_hire            INTEGER NOT NULL CHECK (new_hire IN (0, 1)),
    speed_mult          REAL    NOT NULL CHECK (speed_mult >= 1),         -- task time multiplier that day (learning curve)
    busy_min            REAL    NOT NULL CHECK (busy_min >= 0),
    tasks_done          INTEGER NOT NULL CHECK (tasks_done >= 0),
    overtime_min        REAL    NOT NULL CHECK (overtime_min >= 0),
    break_min           REAL    NOT NULL CHECK (break_min >= 0),
    blocked_min         REAL    NOT NULL CHECK (blocked_min >= 0),        -- waiting for the jammed sorter
    max_stretch_min     REAL    NOT NULL CHECK (max_stretch_min >= 0),    -- longest time on the floor without a break
    is_measured         INTEGER NOT NULL CHECK (is_measured IN (0, 1)),
    shift_date          TEXT    NOT NULL,
    scheduled_min       REAL    NOT NULL,
    available_min       REAL    NOT NULL CHECK (available_min >= 0 AND available_min <= scheduled_min),
    CHECK (present = 1 OR (busy_min = 0 AND tasks_done = 0 AND break_min = 0)),
    PRIMARY KEY (worker_id, shift_day)
);

CREATE TABLE breaks (
    break_id          INTEGER PRIMARY KEY,
    worker_id         TEXT    NOT NULL REFERENCES workers(worker_id),
    role              TEXT    NOT NULL,
    shift             TEXT    NOT NULL,
    shift_day         INTEGER NOT NULL,
    planned_start_min REAL    NOT NULL,
    start_min         REAL    NOT NULL CHECK (start_min >= planned_start_min),
    end_min           REAL    NOT NULL CHECK (end_min > start_min),
    duration_min      REAL    NOT NULL CHECK (duration_min > 0),
    delay_min         REAL    NOT NULL CHECK (delay_min >= 0),          -- finished the task in hand first
    is_measured       INTEGER NOT NULL CHECK (is_measured IN (0, 1)),
    start_ts          TEXT    NOT NULL,
    end_ts            TEXT    NOT NULL,
    FOREIGN KEY (worker_id, shift_day) REFERENCES worker_shifts(worker_id, shift_day)
);

CREATE TABLE equipment_events (
    event_id      INTEGER PRIMARY KEY,
    equipment     TEXT    NOT NULL CHECK (equipment IN ('sorter')),
    cause         TEXT    NOT NULL CHECK (cause IN ('jam')),
    start_min     REAL    NOT NULL,
    end_min       REAL    NOT NULL CHECK (end_min > start_min),
    duration_min  REAL    NOT NULL CHECK (duration_min > 0),
    sim_day       INTEGER NOT NULL,
    is_measured   INTEGER NOT NULL CHECK (is_measured IN (0, 1)),
    start_ts      TEXT    NOT NULL,
    end_ts        TEXT    NOT NULL
);

CREATE TABLE tasks (
    task_id      INTEGER PRIMARY KEY,
    entity_type  TEXT    NOT NULL CHECK (entity_type IN ('order', 'carton')),
    entity_id    INTEGER NOT NULL,              -- orders.order_id or cartons.carton_id (checked in tests)
    stage        TEXT    NOT NULL CHECK (stage IN ('pick', 'pack', 'sort', 'stage', 'receive', 'stow')),
    attempt      INTEGER NOT NULL CHECK (attempt >= 1),
    outcome      TEXT    NOT NULL,
    worker_id    TEXT    NOT NULL REFERENCES workers(worker_id),
    shift        TEXT    NOT NULL,
    shift_day    INTEGER NOT NULL,
    queued_min   REAL    NOT NULL,
    start_min    REAL    NOT NULL CHECK (start_min >= queued_min),
    end_min      REAL    NOT NULL CHECK (end_min > start_min),
    wait_min     REAL    NOT NULL CHECK (wait_min >= 0),
    duration_min REAL    NOT NULL CHECK (duration_min > 0),
    queued_ts    TEXT    NOT NULL,
    start_ts     TEXT    NOT NULL,
    end_ts       TEXT    NOT NULL
);

CREATE TABLE station_capacity (
    station_type            TEXT    PRIMARY KEY,
    stage                   TEXT    NOT NULL,
    physical_positions      INTEGER NOT NULL CHECK (physical_positions > 0),
    workers_shift_a         INTEGER NOT NULL,
    workers_shift_b         INTEGER NOT NULL,
    mean_service_min        REAL,
    units_per_worker_hour   REAL,
    capacity_per_hour_a     REAL,
    capacity_per_hour_b     REAL,
    note                    TEXT
);

CREATE TABLE simulation_scenarios (
    scenario_id   TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    question      TEXT NOT NULL,
    change        TEXT NOT NULL,
    config_diff   TEXT NOT NULL      -- JSON: settings that differ from the baseline
);

-- ------------------------------------------------------------------ views: one per operation
CREATE VIEW stage_operations AS
SELECT t.task_id                         AS operation_id,
       t.entity_id                       AS entity_id,
       t.stage                           AS stage_name,
       t.attempt, t.outcome,
       t.queued_ts                       AS arrival_time,
       t.start_ts                        AS service_start_time,
       t.end_ts                          AS service_end_time,
       t.duration_min                    AS processing_duration,
       t.wait_min                        AS waiting_duration,
       t.worker_id                       AS assigned_worker_id,
       w.station_id,
       t.shift || '-' || date(r.start_date, printf('+%d days', t.shift_day)) AS shift_id
FROM tasks t JOIN workers w USING (worker_id) CROSS JOIN run_meta r;

CREATE VIEW picking_operations   AS SELECT entity_id AS order_id, * FROM stage_operations WHERE stage_name = 'pick';
CREATE VIEW packing_operations   AS SELECT entity_id AS order_id, * FROM stage_operations WHERE stage_name = 'pack';
CREATE VIEW sorting_operations   AS SELECT entity_id AS order_id, * FROM stage_operations WHERE stage_name = 'sort';
CREATE VIEW receiving_operations AS SELECT entity_id AS carton_id, * FROM stage_operations WHERE stage_name = 'receive';
CREATE VIEW stowing_operations   AS SELECT entity_id AS carton_id, * FROM stage_operations WHERE stage_name = 'stow';

-- staging: a dispatch associate moves the sorted package into the lane of its truck (a labour task, stage = 'stage');
-- the package then waits in the lane until the truck leaves (lane_dwell_min)
CREATE VIEW staging_operations AS
SELECT s.operation_id, s.entity_id AS order_id, o.order_priority, ot.lane, o.ship_truck_id AS truck_id,
       s.arrival_time, s.service_start_time, s.service_end_time AS staged_time,
       s.processing_duration, s.waiting_duration, s.assigned_worker_id, s.station_id, s.shift_id,
       o.ship_ts AS loaded_time, o.ship_min - o.ready_min AS lane_dwell_min, o.on_time
FROM stage_operations s JOIN orders o ON o.order_id = s.entity_id
LEFT JOIN outbound_trucks ot ON ot.truck_id = o.ship_truck_id
WHERE s.stage_name = 'stage';

-- order release: the WMS releases each order to the floor in the next 15-minute wave (a system step, no labour)
CREATE VIEW release_operations AS
SELECT order_id, order_priority, created_ts AS arrival_time, released_ts AS release_time,
       released_min - created_min AS release_wait_min, is_measured
FROM orders;

CREATE VIEW dispatch_operations AS
SELECT truck_id, cutoff_ts AS departure_time, lane, packages, express_packages, late_packages,
       packages - late_packages AS on_time_packages
FROM outbound_trucks;

-- workforce: one row per worker per shift worked (no-shows are in the attendance view)
CREATE VIEW workforce AS
SELECT ws.worker_id, ws.shift || '-' || ws.shift_date AS shift_id, ws.role AS department, w.station_id AS assigned_station,
       ws.available_min AS available_minutes, ws.busy_min AS productive_minutes,
       ws.busy_min / ws.available_min AS utilization_rate, ws.break_min AS break_minutes, ws.max_stretch_min,
       ws.new_hire, ws.speed_mult, ws.tasks_done, ws.is_measured
FROM worker_shifts ws JOIN workers w USING (worker_id) WHERE ws.present = 1;

-- attendance: every rostered worker-day, present or absent
CREATE VIEW attendance AS
SELECT worker_id, role, shift, shift_day, shift_date, CASE present WHEN 1 THEN 'present' ELSE 'absent' END AS status,
       new_hire, speed_mult, is_measured
FROM worker_shifts;

CREATE VIEW shift_schedule AS
SELECT shift_date, shift, role, COUNT(*) AS rostered, SUM(present) AS present, MIN(scheduled_start_min) AS start_min,
       MAX(scheduled_end_min) AS end_min, SUM(scheduled_min) / 60.0 AS scheduled_hours, SUM(available_min) / 60.0 AS available_hours,
       SUM(break_min) / 60.0 AS break_hours, SUM(overtime_min) / 60.0 AS overtime_hours, MAX(is_measured) AS is_measured
FROM worker_shifts GROUP BY shift_date, shift, role;
