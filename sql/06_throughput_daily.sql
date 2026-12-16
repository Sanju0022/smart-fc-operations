-- DAILY THROUGHPUT — work completed each calendar day of the measured week
-- (by the day it finished, not the day it arrived).
WITH meta AS (
    SELECT start_date,
           json_extract(config_json, '$.warmup_days') AS w,
           json_extract(config_json, '$.measure_days') AS m
    FROM run_meta
),
days(d) AS (
    SELECT w FROM meta
    UNION ALL SELECT d + 1 FROM days, meta WHERE d + 1 < w + m
),
sh AS (
    SELECT CAST(ship_min / 1440 AS INTEGER) AS d, COUNT(*) AS orders_shipped, SUM(units) AS units_shipped
    FROM orders GROUP BY d
),
st AS (
    SELECT CAST(stowed_min / 1440 AS INTEGER) AS d, COUNT(*) AS cartons_stowed
    FROM cartons WHERE stowed_min IS NOT NULL GROUP BY d
)
SELECT date(meta.start_date, printf('+%d days', days.d)) AS work_date,
       COALESCE(sh.orders_shipped, 0)  AS orders_shipped,
       COALESCE(sh.units_shipped, 0)   AS units_shipped,
       COALESCE(st.cartons_stowed, 0)  AS cartons_stowed
FROM days CROSS JOIN meta
LEFT JOIN sh ON sh.d = days.d
LEFT JOIN st ON st.d = days.d
ORDER BY days.d;
