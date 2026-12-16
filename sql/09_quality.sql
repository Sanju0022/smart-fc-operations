-- QUALITY — error rates and the labour they waste (measured week).
-- Rework minutes = time on work that had to be redone:
--   the wrong pick, the pack-station check that caught it, and the defective pack.
WITH ot AS (
    SELECT k.duration_min,
           CASE WHEN k.outcome IN ('reject_pick_error', 'repack')
                  OR (k.stage = 'pick' AND k.attempt = 1 AND o.had_pick_error = 1)
                THEN 1 ELSE 0 END AS is_rework
    FROM tasks k JOIN orders o ON o.order_id = k.entity_id
    WHERE k.entity_type = 'order' AND o.is_measured = 1
),
oq AS (
    SELECT COUNT(*) AS orders,
           SUM(had_pick_error) AS pick_errors,
           SUM(had_pack_defect) AS pack_defects,
           SUM(CASE WHEN had_pick_error = 0 AND had_pack_defect = 0 THEN 1 ELSE 0 END) AS perfect
    FROM orders WHERE is_measured = 1
),
cq AS (SELECT COUNT(*) AS cartons, SUM(damaged) AS damaged FROM cartons WHERE is_measured = 1),
rq AS (SELECT SUM(duration_min * is_rework) AS rework_min, SUM(duration_min) AS total_min FROM ot)
SELECT
    oq.orders,
    oq.pick_errors,
    1.0 - oq.pick_errors * 1.0 / oq.orders   AS pick_accuracy,
    oq.pack_defects,
    1.0 - oq.pack_defects * 1.0 / oq.orders  AS pack_first_pass_yield,
    oq.perfect * 1.0 / oq.orders             AS perfect_order_rate,
    cq.cartons,
    cq.damaged                               AS damaged_cartons,
    cq.damaged * 1.0 / cq.cartons            AS carton_damage_rate,
    rq.rework_min                            AS rework_minutes,
    rq.total_min                             AS outbound_task_minutes,
    rq.rework_min / rq.total_min             AS rework_share
FROM oq, cq, rq;
