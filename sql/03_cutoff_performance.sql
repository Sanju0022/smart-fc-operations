-- CUT-OFF PERFORMANCE — on-time rate for each carrier truck wave the orders were promised to.
-- Slack = promised truck time minus time the order was sorted and ready (negative = ready too late).
SELECT
    strftime('%H:%M', promised_cutoff_ts)               AS promised_wave,
    COUNT(*)                                            AS orders,
    AVG(on_time)                                        AS on_time_rate,
    SUM(1 - on_time)                                    AS late_orders,
    AVG((promised_cutoff_min - ready_min) / 60.0)       AS avg_slack_h
FROM orders
WHERE is_measured = 1
GROUP BY promised_wave
ORDER BY promised_wave;
