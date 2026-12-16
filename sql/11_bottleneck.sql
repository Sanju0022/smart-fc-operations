-- BOTTLENECK VIEW — one row per station, ranked by utilisation.
-- A bottleneck shows high utilisation AND long/large queues.
WITH RECURSIVE meta AS (
    SELECT json_extract(config_json, '$.warmup_days') * 1440.0 AS t0,
           (json_extract(config_json, '$.warmup_days')
            + json_extract(config_json, '$.measure_days')) * 1440.0 AS t1
    FROM run_meta
),
hours(t) AS (SELECT t0 FROM meta UNION ALL SELECT t + 60 FROM hours, meta WHERE t + 60 < meta.t1),
stages(stage) AS (VALUES ('receive'), ('stow'), ('pick'), ('pack'), ('sort'), ('stage')),
s AS (SELECT * FROM worker_shifts WHERE is_measured = 1),
util AS (
    SELECT s.role AS stage,
           SUM(MIN(k.end_min, s.scheduled_end_min) - k.start_min)
             / (SELECT SUM(available_min) FROM s s2 WHERE s2.role = s.role) AS utilization
    FROM tasks k JOIN s ON s.worker_id = k.worker_id AND s.shift_day = k.shift_day
    GROUP BY s.role
),
w AS (
    SELECT k.stage, AVG(k.wait_min) AS avg_wait_min
    FROM tasks k
    LEFT JOIN orders o  ON k.entity_type = 'order'  AND o.order_id  = k.entity_id
    LEFT JOIN cartons c ON k.entity_type = 'carton' AND c.carton_id = k.entity_id
    WHERE COALESCE(o.is_measured, c.is_measured) = 1
    GROUP BY k.stage
),
-- hourly queue per station, same one-pass running count as sql/08_hourly_backlog.sql (+1 when queued, -1 when started)
qe AS (
    SELECT stage, CAST(e / 60.0 AS INTEGER) + (e / 60.0 > CAST(e / 60.0 AS INTEGER)) AS k, d FROM (
        SELECT stage, queued_min AS e, 1 AS d FROM tasks UNION ALL SELECT stage, start_min, -1 FROM tasks)
    UNION ALL SELECT st.stage, CAST(h.t / 60.0 AS INTEGER), 0 FROM stages st CROSS JOIN hours h
),
qk AS (SELECT stage, k, SUM(d) AS d FROM qe GROUP BY stage, k),
qc AS (SELECT stage, k, SUM(d) OVER (PARTITION BY stage ORDER BY k ROWS UNBOUNDED PRECEDING) AS queue FROM qk),
q AS (SELECT qc.stage, h.t, qc.queue FROM qc JOIN hours h ON qc.k = CAST(h.t / 60.0 AS INTEGER)),
qa AS (SELECT stage, AVG(queue) AS avg_hourly_queue, MAX(queue) AS peak_hourly_queue FROM q GROUP BY stage)
SELECT st.stage, util.utilization, w.avg_wait_min, qa.avg_hourly_queue, qa.peak_hourly_queue,
       RANK() OVER (ORDER BY util.utilization DESC) AS utilization_rank
FROM stages st
JOIN util ON util.stage = st.stage
JOIN w    ON w.stage    = st.stage
JOIN qa   ON qa.stage   = st.stage
ORDER BY util.utilization DESC;
