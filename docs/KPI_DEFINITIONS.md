# Smart FC — KPI Definitions (Phase 2)

Every KPI has one calculation rule, written once in SQL (`sql/`) and used everywhere (reports and dashboard).
Each rule was re-calculated independently in pandas (`tests/check_phase2.py`); every value matches to within 10⁻⁹ (rounding noise only).

**Measured window:** orders placed, cartons arrived and shifts worked from **19 Oct to 8 Nov 2026** (3 weeks). The warm-up day (18 Oct) is excluded.
**Cohort rule:** every order-level KPI counts each measured order exactly once (rework never adds a second count). Percentages are pooled
(total late ÷ total orders), never an average of daily percentages.
**Orders not shipped by the end of a run** (only in overloaded scenarios; the baseline ships every order) count as **late**, never as
"unknown". They are open in the hourly backlog until the end. Click-to-ship and hours-late averages use the orders that did ship.
Station queues in the hourly backlog count tasks that started before the run ended (in overloaded runs some orders are never
picked, so late-hour pick queues are a lower bound; open orders stay exact).
**Targets** are illustrative assumptions for judging the baseline, not real company targets.

## 1. Service (is the customer promise kept?)
| KPI | Formula | Unit | Target (assumption) | SQL file |
|---|---|---|---|---|
| On-time dispatch rate | orders shipped on or before promised truck ÷ orders | % | ≥ 98% | 01, 02, 03 |
| Late orders | orders − on-time orders | count | — | 01, 02 |
| Trucks late | carrier cut-offs after the promised one, up to and including the actual one | trucks | 0 | 04 |
| Hours late | ship time − promised truck time (late orders only) | hours | — | 04 |
| Slack by wave | promised truck time − time order was ready (negative = too late) | hours | > 0 | 03 |
| On-time by priority | on-time rate, late orders, click-to-ship and first-pick wait for express vs standard orders | %, h, min | express ≥ 98% | 12 |

## 2. Speed (how long does work take?)
| KPI | Formula | Unit | SQL |
|---|---|---|---|
| Click-to-ship | ship time − order time | hours (avg, P90) | 01, 02 |
| Click-to-ready | sorted/ready time − order time (FC processing only, no truck wait) | hours | 01, 02 |
| Waiting time | task start − time it joined the station queue | minutes (avg, P90, max) | 05 |
| Touch time | task end − task start (hands-on) | minutes | 05 |
| Dock wait | dock door start − truck arrival | minutes | 10 |
| Dock-to-stock | carton stowed − truck arrival (good cartons) | hours (avg, P90) | 01, 10 |

**P90** uses the nearest-rank rule: the smallest value that at least 90% of values are at or below.

## 3. Throughput (how much work gets done?)
| KPI | Formula | Unit | SQL |
|---|---|---|---|
| Orders / units shipped per day | count by the day they left on a truck | orders, units | 06 |
| Cartons stowed per day | count by the day stowed | cartons | 06 |
| Items per paid hour (productivity) | units (or cartons) handled, incl. rework ÷ (scheduled + overtime hours) | units/h or cartons/h | 07 |
| Units shipped per paid hour (site) | units ordered in window ÷ all paid hours (all roles) | units/h | 01 |

## 4. Labour
| KPI | Formula | Unit | Target (assumption) | SQL |
|---|---|---|---|---|
| Utilisation | task time **inside** the shift ÷ **available** time (shifts of workers who showed up, minus breaks) | % (max 100%) | 75–90% | 07, 11 |
| Overtime | time after shift end spent finishing the last task | hours | low | 07 |
| Paid hours | scheduled + overtime hours, all rostered shifts (breaks and no-show days are paid) | hours | — | 01, 07 |
| Labour cost | paid hours × AED 30 (illustrative rate) | AED | — | 01 |
| Labour cost per order | labour cost ÷ orders placed in window | AED/order | — | 01 |

Utilisation above ~90% leaves no room for demand spikes, so queues grow quickly. Below ~75% suggests spare staff.

## 4b. Safety, people and equipment (Phase 11)
| KPI | Formula | Unit | Target / limit | SQL |
|---|---|---|---|---|
| Break compliance | worker-shifts whose longest stretch without a break ≤ 5 h **and** breaks ≥ 60 min ÷ worker-shifts worked | % | 100% (UAE law, Art. 18) | 13 |
| Longest stretch | longest time on the floor between shift start, breaks and shift end (or the last task) | min | ≤ 300 | 13 |
| Absence (no-show) rate | absent rostered shifts ÷ rostered shifts | % | — (assumption 3.4%) | 13 |
| New-hire speed | average task-time multiplier of new hires on the days they worked | × | 1.0 = experienced | 13 |
| Overtime > 2 h | worker-shifts with more than 120 min overtime | count | 0 (UAE overtime limit) | 13 |
| Sorter jams | equipment_events with equipment = sorter in the window | count, per day | — | 14 |
| Sorter availability | 1 − jam minutes ÷ planned running minutes (06:00–22:00 × days) | % | — | 14 |
| Sort associates blocked | minutes sort associates waited for a jammed sorter | hours | — | 14 |

## 5. Quality
| KPI | Formula | Unit | Target (assumption) | SQL |
|---|---|---|---|---|
| Pick accuracy | 1 − orders with a wrong pick ÷ orders | % | ≥ 99.5% | 01, 09 |
| Pack first-pass yield | 1 − orders needing a repack ÷ orders | % | ≥ 99.5% | 01, 09 |
| Perfect order rate | orders with no pick error and no repack ÷ orders | % | — | 09 |
| Carton damage rate | damaged cartons ÷ cartons received | % | ≤ 1% | 01, 09 |
| Rework share | minutes on work that was redone ÷ all outbound task minutes | % | — | 09 |

Rework minutes = the wrong pick + the pack-station check that caught it + the defective pack.

## 6. Backlog and bottleneck
| KPI | Formula | Unit | SQL |
|---|---|---|---|
| Open orders | at each hour: orders placed but not yet staged in a truck lane | orders | 08 |
| Queue length per station | at each hour: tasks waiting (queued, not started) | tasks | 08 |
| Stage queue | at each hour: sorted parcels waiting for a dispatch associate | parcels | 08 |
| Staged orders | at each hour: in a truck lane, waiting for the truck | orders | 08 |
| Backlog aging | open orders at time t grouped by hours since placed (< 1, 1–2, 2–4, 4–8, 8–12, 12+ h) and by where they are | orders | `dashboard/data.py: backlog_snapshot` |
| Dispatch risk | open order whose projected staging time (queue position ÷ rostered pick capacity + 15 min) is after its truck (critical) or within 60 min of it (warning) | orders | `backlog_snapshot` |
| Release wait | released_min − created_min (next 15-minute wave) | min | view `release_operations` |
| Bottleneck view | station utilisation + avg wait + avg and peak hourly queue, ranked by utilisation | — | 11 |

A station is the **bottleneck** when it has both the highest utilisation and the largest, longest queues.

## SQL files
| File | Output |
|---|---|
| 01_kpi_summary.sql | one row of headline KPIs |
| 02_daily_service.sql | service by order day |
| 03_cutoff_performance.sql | on-time rate by promised truck wave |
| 04_lateness.sql | how late the late orders were |
| 05_stage_times.sql | wait and touch time per station |
| 06_throughput_daily.sql | daily output |
| 07_labor_utilization.sql | utilisation, overtime, productivity by role and shift |
| 08_hourly_backlog.sql | hourly snapshot of backlog and queues |
| 09_quality.sql | quality and rework |
| 10_inbound_daily.sql | inbound trucks, dock wait, dock-to-stock |
| 11_bottleneck.sql | station ranking |
| 12_priority_service.sql | express vs standard service |
| 13_safety_people.sql | breaks, 5-hour rule, overtime, absence and new hires by role |
| 14_equipment.sql | sorter jams, downtime, availability, associates blocked |

## Station status (one rule everywhere)
Defined once in `dashboard/data.py` (`STATION_RAG`, `QUEUE_RAG`) and repeated in the 3D HTML (`statusCol`, overlays):

| Status | Utilisation | Average wait / time to clear the queue |
|---|---|---|
| 🟢 Good | ≤ 90% | < 30 min |
| 🟠 Warning | 90–97% | 30–120 min |
| 🔴 Critical | > 97% | ≥ 120 min |

A station takes the worse of the two. Queueing theory explains the 90% line: as utilisation approaches 100%, waiting time grows without limit.

## Benchmarks
`docs/BENCHMARKS.md` lists the industry reference values (WERC best-in-class), how each of our KPIs maps to them, and the sources.
