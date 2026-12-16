-- HOURLY BACKLOG — snapshot of the FC at the start of every hour in the measured window.
-- open_orders  = placed but not yet sorted/ready
-- *_queue      = tasks waiting at that station (queued, not yet started)
-- stage_queue  = sorted packages waiting for a dispatch associate to move them into the truck lane
-- staged       = in the truck lane, waiting for the next carrier truck
-- Method (one pass, fast even with very long queues): every item adds +1 when it enters a state and -1 when it
-- leaves. An event at time e counts for every hour start t >= e, i.e. from hour index ceil(e / 60). The running
-- sum of the changes up to an hour index = number of items in that state at that hour start. This equals
-- COUNT(items WHERE entered <= t AND left > t) exactly (checked against pandas in tests/check_phase2.py).
WITH RECURSIVE meta AS (
    SELECT start_date,
           json_extract(config_json, '$.warmup_days') * 1440.0 AS t0,
           (json_extract(config_json, '$.warmup_days')
            + json_extract(config_json, '$.measure_days')) * 1440.0 AS t1
    FROM run_meta
),
hours(t) AS (
    SELECT t0 FROM meta
    UNION ALL SELECT t + 60 FROM hours, meta WHERE t + 60 < meta.t1
),
ev(e, op, pk, pa, so, st, rc, sw, sg) AS (
    SELECT created_min, 1, 0, 0, 0, 0, 0, 0, 0 FROM orders
    UNION ALL SELECT ready_min, -1, 0, 0, 0, 1, 0, 0, 0 FROM orders WHERE ready_min IS NOT NULL
    UNION ALL SELECT ship_min, 0, 0, 0, 0, -1, 0, 0, 0 FROM orders WHERE ship_min IS NOT NULL
    UNION ALL SELECT queued_min, 0, stage = 'pick', stage = 'pack', stage = 'sort', 0, stage = 'receive', stage = 'stow', stage = 'stage' FROM tasks
    UNION ALL SELECT start_min, 0, -(stage = 'pick'), -(stage = 'pack'), -(stage = 'sort'), 0, -(stage = 'receive'), -(stage = 'stow'), -(stage = 'stage') FROM tasks
),
byk AS (   -- changes per hour index k = ceil(e / 60); plus a zero row for every reported hour
    SELECT k, SUM(op) op, SUM(pk) pk, SUM(pa) pa, SUM(so) so, SUM(st) st, SUM(rc) rc, SUM(sw) sw, SUM(sg) sg FROM (
        SELECT CAST(e / 60.0 AS INTEGER) + (e / 60.0 > CAST(e / 60.0 AS INTEGER)) AS k, op, pk, pa, so, st, rc, sw, sg FROM ev
        UNION ALL SELECT CAST(t / 60.0 AS INTEGER), 0, 0, 0, 0, 0, 0, 0, 0 FROM hours
    ) GROUP BY k
),
cum AS (
    SELECT k,
           SUM(op) OVER w AS open_orders, SUM(pk) OVER w AS pick_queue, SUM(pa) OVER w AS pack_queue,
           SUM(so) OVER w AS sort_queue, SUM(st) OVER w AS staged_orders, SUM(rc) OVER w AS receive_queue, SUM(sw) OVER w AS stow_queue, SUM(sg) OVER w AS stage_queue
    FROM byk WINDOW w AS (ORDER BY k ROWS UNBOUNDED PRECEDING)
)
SELECT
    h.t AS hour_min,
    datetime(meta.start_date, printf('+%d minutes', CAST(h.t AS INTEGER))) AS hour_ts,
    c.open_orders, c.pick_queue, c.pack_queue, c.sort_queue, c.stage_queue, c.staged_orders, c.receive_queue, c.stow_queue
FROM hours h CROSS JOIN meta JOIN cum c ON c.k = CAST(h.t / 60.0 AS INTEGER)
ORDER BY h.t;
