-- KPI SUMMARY — one row of headline KPIs for the measured week (orders placed 2-8 Nov).
-- Percentiles use the nearest-rank method: P90 = smallest value with at least 90% of values <= it.
WITH win AS (
    SELECT json_extract(config_json, '$.hourly_rate_aed') AS rate FROM run_meta
),
o AS (SELECT * FROM orders WHERE is_measured = 1),
ct AS (   -- click-to-ship of shipped orders (orders still open at the end of the run count as late, not here)
    SELECT (ship_min - created_min) / 60.0 AS h,
           ROW_NUMBER() OVER (ORDER BY ship_min - created_min) AS rn,
           COUNT(*) OVER () AS n
    FROM o WHERE ship_min IS NOT NULL
),
c AS (SELECT * FROM cartons WHERE is_measured = 1),
lab AS (
    SELECT SUM(scheduled_min + overtime_min) / 60.0 AS paid_h
    FROM worker_shifts WHERE is_measured = 1
)
SELECT
    (SELECT COUNT(*) FROM o)                                            AS orders,
    (SELECT SUM(units) FROM o)                                          AS units,
    (SELECT AVG(on_time) FROM o)                                        AS on_time_rate,
    (SELECT SUM(1 - on_time) FROM o)                                    AS late_orders,
    (SELECT AVG(h) FROM ct)                                             AS avg_click_to_ship_h,
    (SELECT MIN(h) FROM ct WHERE rn >= 0.9 * n)                         AS p90_click_to_ship_h,
    (SELECT AVG((ready_min - created_min) / 60.0) FROM o)               AS avg_click_to_ready_h,
    (SELECT 1.0 - AVG(had_pick_error) FROM o)                           AS pick_accuracy,
    (SELECT 1.0 - AVG(had_pack_defect) FROM o)                          AS pack_first_pass_yield,
    (SELECT AVG(damaged) FROM c)                                        AS carton_damage_rate,
    (SELECT AVG((stowed_min - arrival_min) / 60.0) FROM c WHERE damaged = 0) AS avg_dock_to_stock_h,
    (SELECT paid_h FROM lab)                                            AS paid_labor_hours,
    (SELECT paid_h * rate FROM lab, win)                                AS labor_cost_aed,
    (SELECT paid_h * rate FROM lab, win) / (SELECT COUNT(*) FROM o)     AS labor_cost_per_order_aed,
    (SELECT SUM(units) FROM o) / (SELECT paid_h FROM lab)               AS units_per_paid_hour;
