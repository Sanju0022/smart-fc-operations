-- EQUIPMENT — sorter jams in the measured weeks: how often, how long, what share of running time was lost,
-- and how long sort associates stood waiting for the sorter. Running hours come from run_meta.config_json (sorter_hours).
WITH cfg AS (
    SELECT (json_extract(config_json, '$.sorter_hours[1]') - json_extract(config_json, '$.sorter_hours[0]')) / 60.0 AS run_h_day,
           json_extract(config_json, '$.measure_days') AS days
    FROM run_meta
),
j AS (SELECT * FROM equipment_events WHERE equipment = 'sorter' AND is_measured = 1),
w AS (SELECT SUM(blocked_min) AS blocked_min FROM worker_shifts WHERE role = 'sort' AND is_measured = 1)
SELECT 'sorter' AS equipment,
       (SELECT COUNT(*) FROM j)                                         AS jams,
       (SELECT COUNT(*) FROM j) * 1.0 / cfg.days                        AS jams_per_day,
       (SELECT COALESCE(SUM(duration_min), 0) FROM j) / 60.0            AS downtime_hours,
       (SELECT AVG(duration_min) FROM j)                                AS mean_time_to_clear_min,
       cfg.run_h_day * cfg.days                                         AS running_hours_planned,
       1.0 - (SELECT COALESCE(SUM(duration_min), 0) FROM j) / 60.0 / (cfg.run_h_day * cfg.days) AS availability,
       (cfg.run_h_day * cfg.days - (SELECT COALESCE(SUM(duration_min), 0) FROM j) / 60.0)
           / NULLIF((SELECT COUNT(*) FROM j), 0)                        AS mean_running_hours_between_jams,
       (SELECT blocked_min FROM w) / 60.0                               AS sort_associate_hours_blocked
FROM cfg;
