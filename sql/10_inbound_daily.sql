-- INBOUND DAILY — supplier trucks by arrival day.
-- Dock wait     = truck arrival -> dock door free
-- Dock-to-stock = truck arrival -> carton stowed (good cartons only)
WITH tr AS (
    SELECT sim_day, date(arrival_ts) AS arrival_date, truck_id, cartons,
           dock_start_min - arrival_min AS dock_wait_min, unload_min
    FROM inbound_trucks WHERE is_measured = 1
),
d2s AS (
    SELECT sim_day, (stowed_min - arrival_min) / 60.0 AS h,
           ROW_NUMBER() OVER (PARTITION BY sim_day ORDER BY stowed_min - arrival_min) AS rn,
           COUNT(*)     OVER (PARTITION BY sim_day) AS n
    FROM cartons WHERE is_measured = 1 AND damaged = 0
),
dmg AS (SELECT sim_day, SUM(damaged) AS damaged FROM cartons WHERE is_measured = 1 GROUP BY sim_day)
SELECT tr.arrival_date,
       COUNT(*)                     AS trucks,
       SUM(tr.cartons)              AS cartons,
       MAX(dmg.damaged)             AS damaged_cartons,
       AVG(tr.dock_wait_min)        AS avg_dock_wait_min,
       MAX(tr.dock_wait_min)        AS max_dock_wait_min,
       AVG(tr.unload_min)           AS avg_unload_min,
       (SELECT AVG(h) FROM d2s WHERE d2s.sim_day = tr.sim_day)                      AS avg_dock_to_stock_h,
       (SELECT MIN(h) FROM d2s WHERE d2s.sim_day = tr.sim_day AND rn >= 0.9 * n)   AS p90_dock_to_stock_h
FROM tr JOIN dmg ON dmg.sim_day = tr.sim_day
GROUP BY tr.sim_day, tr.arrival_date
ORDER BY tr.sim_day;
