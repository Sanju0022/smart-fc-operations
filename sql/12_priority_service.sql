-- SERVICE BY ORDER PRIORITY — express vs standard orders placed in the measured window.
-- avg_pick_wait_min = time from release to the start of the first pick attempt (orders never picked by the end of
-- the run have no value and are left out of that average only).
WITH main AS (
    SELECT order_priority,
           COUNT(*)                                         AS orders,
           SUM(units)                                       AS units,
           AVG(on_time)                                     AS on_time_rate,
           SUM(1 - on_time)                                 AS late_orders,
           AVG((ready_min - created_min) / 60.0)            AS avg_click_to_ready_h,
           AVG((ship_min - created_min) / 60.0)             AS avg_click_to_ship_h,
           AVG((promised_cutoff_min - created_min) / 60.0)  AS avg_promised_lead_h
    FROM orders WHERE is_measured = 1
    GROUP BY order_priority
),
wt AS (   -- first pick of each measured order (tasks -> orders by primary key)
    SELECT o.order_priority, AVG(t.start_min - t.queued_min) AS avg_pick_wait_min
    FROM tasks t JOIN orders o ON o.order_id = t.entity_id
    WHERE t.entity_type = 'order' AND t.stage = 'pick' AND t.attempt = 1 AND o.is_measured = 1
    GROUP BY o.order_priority
)
SELECT main.*, wt.avg_pick_wait_min
FROM main LEFT JOIN wt USING (order_priority)
ORDER BY main.order_priority;
