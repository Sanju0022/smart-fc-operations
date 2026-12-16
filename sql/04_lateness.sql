-- LATENESS — for late orders, how many trucks late did they leave, and how many hours late.
WITH late AS (
    SELECT o.order_id,
           (o.ship_min - o.promised_cutoff_min) / 60.0 AS hours_late,
           (SELECT COUNT(*) FROM outbound_trucks t
             WHERE t.cutoff_min > o.promised_cutoff_min
               AND t.cutoff_min <= o.ship_min)          AS trucks_late
    FROM orders o
    WHERE o.is_measured = 1 AND o.on_time = 0
)
SELECT trucks_late,
       COUNT(*)        AS orders,
       AVG(hours_late) AS avg_hours_late
FROM late
GROUP BY trucks_late
ORDER BY trucks_late;
