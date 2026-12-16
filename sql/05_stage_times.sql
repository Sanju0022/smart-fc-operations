-- STAGE TIMES — waiting time (in queue) and touch time (hands-on) at each process step.
-- Includes rework tasks. Orders and cartons from the measured week only.
WITH t AS (
    SELECT k.stage, k.wait_min, k.duration_min
    FROM tasks k JOIN orders o ON k.entity_type = 'order' AND o.order_id = k.entity_id
    WHERE o.is_measured = 1
    UNION ALL
    SELECT k.stage, k.wait_min, k.duration_min
    FROM tasks k JOIN cartons c ON k.entity_type = 'carton' AND c.carton_id = k.entity_id
    WHERE c.is_measured = 1
),
r AS (
    SELECT stage, wait_min, duration_min,
           ROW_NUMBER() OVER (PARTITION BY stage ORDER BY wait_min) AS rn,
           COUNT(*)     OVER (PARTITION BY stage)                   AS n
    FROM t
)
SELECT
    stage,
    COUNT(*)                                           AS tasks,
    AVG(wait_min)                                      AS avg_wait_min,
    MIN(CASE WHEN rn >= 0.9 * n THEN wait_min END)     AS p90_wait_min,
    MAX(wait_min)                                      AS max_wait_min,
    AVG(duration_min)                                  AS avg_touch_min
FROM r
GROUP BY stage
ORDER BY CASE stage WHEN 'receive' THEN 1 WHEN 'stow' THEN 2 WHEN 'pick' THEN 3
                    WHEN 'pack' THEN 4 WHEN 'sort' THEN 5 WHEN 'stage' THEN 6 END;
