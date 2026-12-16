-- SAFETY AND PEOPLE — breaks, the legal 5-hour rule, overtime, absence and new hires, by role (measured weeks).
-- Legal reference: UAE Federal Decree-Law No. 33 of 2021, Art. 17-18 (max 8 working hours a day; no more than 5 consecutive
-- hours without breaks totalling at least 1 hour). A shift is compliant when every stretch on the floor without a break
-- is <= 5 h AND the breaks add up to >= 60 min. max_continuous_work_min comes from run_meta.config_json.
WITH lim AS (SELECT json_extract(config_json, '$.max_continuous_work_min') AS lim FROM run_meta),
s AS (SELECT * FROM worker_shifts WHERE is_measured = 1),
p AS (SELECT * FROM s WHERE present = 1),
r AS (
    SELECT role, COUNT(*) AS rostered_shifts, SUM(1 - present) AS absent_shifts,
           SUM(new_hire * present) AS new_hire_shifts
    FROM s GROUP BY role
),
b AS (
    SELECT p.role, COUNT(*) AS worked_shifts, AVG(p.break_min) AS avg_break_min, AVG(p.max_stretch_min) AS avg_longest_stretch_min,
           MAX(p.max_stretch_min) AS max_longest_stretch_min,
           AVG(CASE WHEN p.max_stretch_min <= lim.lim + 1e-9 AND p.break_min >= 60 THEN 1.0 ELSE 0.0 END) AS break_compliance,
           SUM(CASE WHEN p.overtime_min > 120 THEN 1 ELSE 0 END) AS shifts_over_2h_overtime,
           AVG(p.overtime_min) AS avg_overtime_min,
           AVG(CASE WHEN p.new_hire = 1 THEN p.speed_mult END) AS avg_new_hire_speed_mult
    FROM p CROSS JOIN lim GROUP BY p.role
),
d AS (SELECT role, AVG(delay_min) AS avg_break_delay_min FROM breaks WHERE is_measured = 1 GROUP BY role)
SELECT r.role, r.rostered_shifts, r.absent_shifts, r.absent_shifts * 1.0 / r.rostered_shifts AS absence_rate,
       b.worked_shifts, r.new_hire_shifts, b.avg_new_hire_speed_mult,
       b.avg_break_min, d.avg_break_delay_min, b.avg_longest_stretch_min, b.max_longest_stretch_min, b.break_compliance,
       b.avg_overtime_min, b.shifts_over_2h_overtime
FROM r JOIN b USING (role) LEFT JOIN d USING (role)
ORDER BY CASE r.role WHEN 'receive' THEN 1 WHEN 'stow' THEN 2 WHEN 'pick' THEN 3
                     WHEN 'pack' THEN 4 WHEN 'sort' THEN 5 WHEN 'stage' THEN 6 END;
