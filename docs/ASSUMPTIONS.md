# Smart FC — Model Assumptions (Phase 1, extended in Phases 8, 9 and 11)

All data is **simulated**. Every number below is an assumption set in `fc_sim/config.py`, not real data from Amazon or any company. Change a value there and re-run to test a different FC.

## Time frame
| Item | Value |
|---|---|
| Warm-up day (excluded from KPIs) | Sun 18 Oct 2026 |
| KPI window | Mon 19 Oct – Sun 8 Nov 2026 (21 days, 3 weeks; ~65,000 orders) |
| Drain period | 2 days, no new work, lets everything finish |
| Time unit | minutes from 18 Oct 2026 00:00 |

## Orders, SKUs and storage (Phase 8)
| Item | Value | Why |
|---|---|---|
| Express share | 15% of orders | Paid fast delivery is a minority of orders |
| Order release | Released to the floor in waves every 15 min (average wait 7.5 min) | WMS batch release |
| Catalogue | 5,000 SKUs; demand share ∝ 1 / rank^0.8 | ~6% of SKUs make half of the demand |
| Lines per order | 1 + Binomial(units − 1, 0.4); a SKU drawn twice in one order becomes one line | Multi-unit orders often repeat a SKU |
| Item weight | Lognormal per SKU, mean 1.1 kg, CV 1.0 | Small parcels, a few heavy items |
| Storage layout | 8 aisles, 14 pick faces, 12 bays, 4 levels = 672 bins (same as the 3D warehouse); zones A–D = 2 aisles each | |
| Slotting (ABC) | Bins ranked by distance to the pick induction belt and shelf height; SKU rank 1 → best bin, rank 2 → 2nd best … round-robin | Fast movers close and at waist height |
| Not modelled | Pick time does **not** depend on the bin (the pick-time formula uses units only); no cancellations; no stock-outs | Kept so Phase 1–7 calibration stays valid |
| Random numbers | Order attributes come from a 5th random stream, so demand, task times, quality and inbound draws are unchanged | Fair comparisons |

## Outbound demand
| Item | Value | Why |
|---|---|---|
| Orders per day | 3,100 × weekday factor (synthetic volume) | Mid-size FC; volume set so picking is the bottleneck at today's staffing, as in earlier phases (recalibrated in Phase 11 when breaks, absence and new hires took capacity out) |
| Weekday factor | Mon 1.146, Tue 1.145, Wed 1.116, Thu 1.050, Fri 0.940, Sat 0.762, Sun 0.841 | **From real public data:** average Olist purchases per weekday ÷ average day (see below) |
| Hourly pattern | Share of Olist purchases per hour: under 0.5% an hour 02:00–06:00, about 6% an hour 10:00–22:00 | **From real public data** (see below) |
| Shape source | Brazilian E-Commerce Public Dataset by Olist, `olist_orders_dataset.csv` (github.com/olist/work-at-olist-data, MIT; also on Kaggle, CC BY-NC-SA 4.0): 96,340 purchase timestamps, Jan 2017 – Aug 2018, Black Friday 2017 (23–27 Nov) excluded. Only the 24 hourly and 7 weekday numbers are used (`data/reference/olist_demand_profile.json`, built by `tools/olist_demand_profile.py`); the raw file is not shipped. | Shape from real shoppers, volume synthetic |
| Proxy caveat | Brazilian shoppers' local-time habits stand in for a UAE fulfilment centre's order intake | An assumption: no public UAE order-timestamp data was used |
| Arrivals | Poisson count per hour, uniform inside the hour | Standard random-arrival model |
| Units per order | Geometric, mean ≈ 1.8, max 10 | Most orders are 1–2 items |

## Promise and carrier trucks
| Item | Value |
|---|---|
| Carrier cut-offs | 10:00, 14:00, 18:00, 21:30 daily |
| Promise rule | Standard: first truck at least 2.5 h after the order. Express: first truck at least 1.5 h after |
| On time | Shipped on or before the promised truck |
| Work order | Earliest promised truck first; on the same truck express first, then the oldest order (`task_priority="cutoff"`; `"fifo"` also available) |
| Truck capacity | Unlimited (not a constraint in Phase 1) |

## Labour
| Role | Shift A (06:00–14:00) | Shift B (14:00–22:00) |
|---|---|---|
| Pick | 12 | 11 |
| Pack | 6 | 6 |
| Sort | 2 | 2 |
| Stage (dispatch associates) | 2 | 2 |
| Receive | 3 | 3 |
| Stow | 4 | 4 |

- No night shift: orders placed 22:00–06:00 wait for the morning.
- Breaks **are** modelled from Phase 11 (see "Phase 11" below); utilisation = time on tasks ÷ time available (present, not on a break).
- A task started before shift end is finished and recorded as overtime.
- Labour cost: AED 30 per worker-hour (illustrative, used in Phase 3). Breaks and no-show days are paid (a shift costs 8 h).

## Process times (minutes, lognormal)
| Step | Mean | Variability (CV) |
|---|---|---|
| Pick | 2.0 + 0.4 × units | 0.35 |
| Pack | 1.0 + 0.15 × units | 0.30 |
| Sort | 0.3 | 0.25 |
| Stage (move the sorted parcel into its truck lane) | 0.35 | 0.30 |
| Truck unload | 0.25 × cartons | 0.20 |
| Receive (per carton) | 1.5 | 0.30 |
| Stow (per carton) | 2.5 | 0.35 |

## Quality
| Event | Rate | Effect |
|---|---|---|
| Wrong item picked | 1.0% for an experienced picker (up to 2.0% for a brand-new hire, see learning curve) | Caught at pack (0.5 min check), order goes back to pick (rework) |
| Bad pack | 0.5% | Caught at pack QC, packed again |
| Damaged carton | 2.0% | Set aside at receive, not stowed |

## Inbound
| Item | Value |
|---|---|
| Trucks per day | 8, scheduled evenly 06:00–18:00 |
| Lateness | Normal, SD 30 min |
| Cartons per truck | 120–200 (uniform) |
| Dock doors | 3 |
| Cartons released to receive | All at once when unloading ends |

## Simplifications (known limits)
- Inventory is not linked: every order is assumed to have stock. Inbound and outbound share no staff.
- One pick/pack/sort/stage task per order (no batch picking). Orders ARE released in 15-minute waves by the WMS (a system step, no labour).
- Order release is modelled as a timed system step (the next 15-minute wave), not a staffed station: in real FCs release is done by the warehouse management system. Its wait is reported in `release_operations`.
- Staging is a staffed station (added in Phase 9): 2 dispatch associates per shift. Truck loading itself is not modelled separately: a truck takes every parcel that is staged by its cut-off.
- Equipment breakdowns (sorter jams), absenteeism and new-hire learning are modelled from Phase 11. Other equipment (conveyors, forklifts, dock doors) never fails.
- Experienced workers in a role are identical in speed; new hires are slower (learning curve).
- A worker "position" (e.g. PI-A-03) is filled every rostered day; the people behind it rotate to get their weekly rest day (see "people on payroll" below), and rest-day relief is assumed to be experienced.

## Phase 3 scenario assumptions
- 10 replications per scenario (seeds 42–51), each covering the 3-week window (30 weeks per scenario); results reported as mean ± 95% confidence interval. Cost, hours and late orders are reported per week.
- Extra shifts: early 04:00–12:00, night 22:00–06:00 (picking only). Same AED 30/h rate — no night premium.
- A receiver moved to picking is assumed cross-trained and picks at normal speed.
- Demand +15% = 3,565 base orders/day instead of 3,100 (all demand scenarios scale the base volume; the Olist shape stays).

## Random numbers
- One seed (default 42) drives seven separate streams: demand, process times, quality, inbound, order attributes, staging times and sorter jams. Attendance and new-hire status come from a stream per worker position (seed, role, shift, slot), so adding a worker in a scenario does not change anybody else's attendance.
- All random values for an order or carton are drawn before the run. So a staffing scenario sees **exactly the same orders and task times** as the baseline — differences come only from the change being tested.

## Phase 6 — forecast and staffing optimiser
Details and results: `reports/FORECAST_AND_STAFFING.md`.

| Item | Value |
|---|---|
| History | 12 simulated weeks before 2 Nov (same hourly and weekday pattern as the model) + the real baseline week |
| Growth | +0.4% per week |
| Week-to-week noise | lognormal, 3% SD |
| Promotions (true lift) | Sales 27 Aug, 8 Oct, **11 Nov: ×1.30, ×1.30, ×1.35**; day after a sale ×1.10; paydays (29 Aug, 26 Sep, 31 Oct) ×1.12 |
| What the models know | Only the promotion *type* per day (sale, day after sale, payday), not its size |
| Forecast band | P10–P90 from the ratio of actual to predicted daily totals in the 4 backtest weeks |
| Shift templates | E 04:00–12:00, A 06:00–14:00, M 10:00–18:00, B 14:00–22:00, N 22:00–06:00 |
| Night premium | +25% (all other shifts AED 30/h) |
| Planning limits | At most 20 pickers and 8 packers working at once; finish picking 30 min (packing 15 min) before each truck |
| Capacity per worker | Measured in the baseline: 2.76 pick-minutes and 1.29 pack-minutes per order (rework included) × target utilisation |
| Pass rule | A roster passes only if at least 9 of the 10 simulated next weeks (seeds 101–110), and their average, reach 98% on time (10 of 10 until Phase 10; changed in Phase 11 because a 2–3 person team occasionally loses two people to no-shows on the same day) |
| Not optimised | Receive and stow staff stay at today's levels (staging is optimised from Phase 9: max 6 stagers at once, finish 5 min before each truck; sorting from Phase 11: max 4 sorters at once, finish 10 min before each truck) |
| Absence cover (Phase 11) | Sort and stage teams follow an N − 1 rule from 06:00 to 22:00: the flow balance must hold with one person missing (teams of 2 lose half their capacity to one sick call) |
| Workforce | Anyone can work any shift. From Phase 11 capacity per hour is reduced by breaks (by template and wave) and by the expected show-up rate (1 − 3.4%), and `people_needed()` converts the roster into people on payroll: at most 6 shifts a week each (one rest day; 6 × 7 working hours = 42 h ≤ 48 h legal limit) plus binomial cover so the busiest day is fully staffed with 95% probability |

## Phase 7 — 3D replay and browser simulation
- The 3D view replays the recorded task log exactly (times stored to about 0.05 s). KPIs are never recomputed from the rounded times; they come from SQL.
- Not in the model, so chosen for the picture only: the rack location of each order (assigned from the order number), walking routes, the split of a task's time between walking and handling, belt speeds (totes 60 m/min, parcels 90 m/min), and truck manoeuvre times (2.5 min).
- Walk-in and walk-out at shift change: 4 minutes each, shown before the shift starts and after it ends (not counted as work).
- The browser engine (`html_dashboard/src/simcore.js`) uses the same rules and parameters as the Python model, with its own random number generator (sfc32). Results match the Python model statistically, not run for run.

## Phase 9 — staging station, new scenarios, game layer and benchmarks
- **Staging station:** after sort, a dispatch associate moves each parcel into the lane of its truck (lognormal, mean 0.35 min, CV 0.30; 2 per shift). An order is "ready" when staged.
- **New scenarios (Q6–Q8):** demand +10/+20/+30% with today's staff and with the staff they need; +1 sorter per shift; +1 stager per shift (dispatch capacity); picking 10% faster (both pick-time parameters × 0.9, standing in for better slotting or pick paths — the cost of such a project is not modelled).
- **Mission mode** (dashboard) simulates one week (2–8 Nov, seed 42, empty FC at the start). Night shifts cost +25%. Results are for learning; decisions use the 10 × 3-week scenario results.
- **Dispatch-risk projection** (Backlog page): pickers work in priority order at the rostered speed (pickers on shift ÷ average pick minutes); +15 min to pack, sort and stage. Breaks and rework are ignored, so it is slightly optimistic. Validated against what really happened (precision/recall shown on the page).
- **Penalty-form objective** (Optimiser page): weekly cost = labour + p × late orders + AED 0.05 × open orders at 06:00 per day. The late-order penalty p is a business choice, explored from AED 0 to 80.
- **Benchmarks:** WERC DC Measures best-in-class values (top 20% of survey respondents, mostly general DCs, 2025–2026 public summaries). Reference points only; see `docs/BENCHMARKS.md`.

## Phase 11 — safety, people, equipment and the real demand shape
| Item | Value | Source / why |
|---|---|---|
| Legal limits | Max 8 working hours a day / 48 a week; no more than 5 consecutive hours without breaks totalling ≥ 1 hour (breaks are not working time); ≥ 1 paid rest day a week; overtime ≤ 2 h a day | UAE Federal Decree-Law No. 33 of 2021, Art. 17–18 (working hours, breaks); MOHRE worker-rights guidance (weekly rest day, overtime limits) — mohre.gov.ae |
| Break plan | 2 × 30 min per 8-hour shift at +2.5 h and +5 h, in 2 waves 30 min apart (worker k is in wave k mod 2). A task in hand is finished first, then the full break is taken | Keeps every stretch ≤ ~3 h and a station never empty. Alternatives tested: one wave, truck-aware (+4 h / +6 h), none (illegal, comparison only) |
| Break compliance KPI | A worker-shift complies when every stretch on the floor without a break is ≤ 5 h and breaks total ≥ 60 min (`sql/13_safety_people.sql`) | Legal test above |
| Absence | Each rostered worker-day is a no-show with probability 3.4%; absent days are paid (sick leave) | BLS Current Population Survey 2025, table 47: absence rate of full-time transportation & material moving workers 3.4% (lost-worktime rate 1.8%, so 3.4% is the cautious end) |
| New hires | 10% of positions; task time × 1 + 0.5 × e^(−h/30), wrong-pick rate × 1 + 1.0 × e^(−h/30), h = hours on the floor (updated daily). Hiring is continuous: on day 0 a new hire has U(0, 70) hours done | Illustrative learning curve (assumption, not measured). Peak-hiring scenario: 30%, all starting day 1 |
| Sorter jams | Sorter runs 06:00–22:00; running time between jams ~ Exponential(mean 8 h); time to clear ~ Lognormal(mean 12 min, CV 0.6). No sort task starts during a jam; parcels already inducted finish | Illustrative (no public sorter reliability data used). Preventive maintenance scenario: mean 16 h between jams for AED 150 a day |
| Rework | Wrong picks (above) are caught at pack and re-picked; bad packs repacked. Rework time is reported in `sql/09_quality.sql` | Already in the model since Phase 1; Phase 11 links the wrong-pick rate to the picker's experience |
| Game levels (3D dashboard) | Level weeks use the lab week (2–8 Nov) with one fixed seed per level (101–105); flu 8% no-shows; peak hiring 30% new + demand +10%; sorter jams every 2.5 h; sale week demand ×1.10…×1.50 by day. Training (AED 600/week) and maintenance (AED 150/day) costs are illustrative | Teaching game, `html_dashboard/src/gamecore.js` |
