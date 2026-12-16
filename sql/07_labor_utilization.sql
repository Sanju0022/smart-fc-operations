-- LABOUR UTILISATION AND PRODUCTIVITY — by role and shift, plus an ALL-shift row per role.
-- Utilisation = time on tasks INSIDE the shift / AVAILABLE time (shift time of workers who showed up, minus breaks; max 100%).
-- Overtime    = time past shift end spent finishing the last task.
-- Items/paid hour = units (outbound) or cartons (inbound) handled, incl. rework / (scheduled + overtime hours, incl. paid no-shows).
WITH s AS (SELECT * FROM worker_shifts WHERE is_measured = 1),
t AS (
    SELECT s.role, s.shift,
           MIN(k.end_min, s.scheduled_end_min) - k.start_min                 AS in_shift_min,
           CASE WHEN k.entity_type = 'order' THEN o.units ELSE 1 END         AS items
    FROM tasks k
    JOIN s ON s.worker_id = k.worker_id AND s.shift_day = k.shift_day
    LEFT JOIN orders o ON k.entity_type = 'order' AND o.order_id = k.entity_id
),
sa AS (
    SELECT role, shift, COUNT(DISTINCT worker_id) AS headcount,
           SUM(scheduled_min) AS sched_min, SUM(overtime_min) AS ot_min, SUM(available_min) AS avail_min,
           SUM(break_min) AS break_min, SUM(1 - present) AS absent_shifts, COUNT(*) AS rostered_shifts
    FROM s GROUP BY role, shift
    UNION ALL
    SELECT role, 'ALL', COUNT(DISTINCT worker_id), SUM(scheduled_min), SUM(overtime_min), SUM(available_min),
           SUM(break_min), SUM(1 - present), COUNT(*)
    FROM s GROUP BY role
),
ta AS (
    SELECT role, shift, SUM(in_shift_min) AS busy_min, SUM(items) AS items, COUNT(*) AS tasks
    FROM t GROUP BY role, shift
    UNION ALL
    SELECT role, 'ALL', SUM(in_shift_min), SUM(items), COUNT(*) FROM t GROUP BY role
)
SELECT sa.role, sa.shift, sa.headcount,
       sa.sched_min / 60.0                               AS scheduled_hours,
       sa.ot_min / 60.0                                  AS overtime_hours,
       sa.avail_min / 60.0                               AS available_hours,
       sa.break_min / 60.0                               AS break_hours,
       sa.absent_shifts, sa.rostered_shifts,
       ta.busy_min / 60.0                                AS busy_hours,
       ta.busy_min / sa.avail_min                        AS utilization,
       ta.tasks,
       ta.items,
       CASE WHEN sa.role IN ('receive', 'stow') THEN 'cartons' ELSE 'units' END AS item_type,
       ta.items / ((sa.sched_min + sa.ot_min) / 60.0)    AS items_per_paid_hour
FROM sa JOIN ta ON ta.role = sa.role AND ta.shift = sa.shift
ORDER BY CASE sa.role WHEN 'receive' THEN 1 WHEN 'stow' THEN 2 WHEN 'pick' THEN 3
                      WHEN 'pack' THEN 4 WHEN 'sort' THEN 5 WHEN 'stage' THEN 6 END, sa.shift;
