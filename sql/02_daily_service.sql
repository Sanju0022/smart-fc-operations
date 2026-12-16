-- DAILY SERVICE — orders grouped by the day they were placed.
SELECT
    order_date,
    COUNT(*)                                  AS orders,
    SUM(units)                                AS units,
    AVG(on_time)                              AS on_time_rate,
    SUM(1 - on_time)                          AS late_orders,
    AVG((ship_min - created_min) / 60.0)      AS avg_click_to_ship_h,
    AVG((ready_min - created_min) / 60.0)     AS avg_click_to_ready_h
FROM orders
WHERE is_measured = 1
GROUP BY order_date
ORDER BY order_date;
