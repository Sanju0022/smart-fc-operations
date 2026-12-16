# Smart Fulfillment Center (FC) Operations — Analytics, Simulation, Optimisation & 3D Digital Twin

A decision-support system for a **simulated** e-commerce fulfillment center: see how an FC works, find the bottleneck, watch the
backlog and the orders at risk of missing their truck, test staffing and capacity changes, optimise the roster, and compare the
result with industry best-in-class — in a dashboard built so that **someone with no warehouse knowledge can follow it like a game**.

**All data is synthetic.** Independent portfolio project inspired by how fulfillment centers work. It uses no company's internal
data, systems, algorithms or performance figures.

**Dataset:** 3 simulated weeks (19 Oct – 8 Nov 2026) · 64,379 orders · 85,219 order lines · 5,000 SKUs in 672 rack bins ·
305,477 worker tasks in the measured window · 15% express orders · 7 process steps (release → pick → pack → sort → stage → dispatch, plus receive → stow).
**Real life in the model:** legal breaks (UAE: max 5 h without one) taken in waves, 3.4% no-shows, new hires on a learning curve, sorter jams —
and the hour-of-day / day-of-week **order pattern comes from real public data** (Olist e-commerce orders; volumes stay synthetic).

Author: Sanjay Seemakurti — MAIB, SP Jain School of Global Management, Dubai

![3D dashboard](docs/screenshots/10_3d_dashboard_dark.png)

## What's inside
| Area | What you get |
|---|---|
| 🎮 **FC Academy (game mode)** | 5 levels with XP and badges: *How an FC works* (animated flow, every number live) → *Follow one order* (a real order's timeline from the task log) → *Find the bottleneck* (quiz scored from the data) → *Mission: fix the FC* (change the roster, run the real simulation, earn ⭐ within a budget) → *Beat the benchmark* (vs WERC best-in-class). Jargon buster on every page. |
| 🕹️ **FC Manager game (3D dashboard)** | A six-card course for beginners, then 5 levels (normal week, flu season, peak hiring, jamming sorter, White Friday sale): set people per team and shift, the break plan, training and maintenance, simulate the week in the browser in about a second, win ⭐ for service, budget and **safety**, read the coach's plain-language diagnosis, compare your plan with the coach's step-by-step plan, and watch *today vs your plan* side by side in 3D |
| 🧊 **3D Control Room** | The full 3D twin inside Streamlit, linked **both ways**: click anything in 3D → charts and plain-language explanations for that station at that minute; Streamlit controls, jump buttons and a clickable timeline steer the 3D clock, camera and overlays |
| 📊 Monitor | Executive command center (▶ day time-lapse, click-a-bar drill-down dialogs, management insights: observed vs proposed), full 3D digital twin embedded, service & dispatch, **backlog aging + orders at risk of missing their truck** (projection validated: precision/recall shown), labour, quality, **safety, people & equipment** (5-hour rule, no-shows, learning curves, sorter jams) |
| 🔬 Analyse | **EDA report** (histograms, box plots, heatmaps, scatter, percentiles, correlation; 9 findings in a what → issue → process → factors → action format) — `reports/EDA_REPORT.md` and an interactive page |
| 🧮 Decide | 33 scenarios × 10 replications × 3 weeks (paired seeds, 95% CIs) incl. breaks, absence, new hires and equipment; what-if simulator; **optimiser** (MILP with break- and absence-adjusted capacity, flow balance and N − 1 cover for small teams, validated in simulation; people-on-payroll with rest days; sensitivity analysis; penalty-form cost-service trade-off); demand forecast for next week |
| 🧊 3D twin | Three.js replay of every task (pickers walk to the real bin, people walk to the break area during their logged breaks, no-shows never walk in, red beacons flash during a sorter jam), **5 switchable heat-map overlays**, **0.5× / 1× / 2× / 4×** playback presets (+ faster), in-browser what-if lab with side-by-side replay, 2D fallback, reduced-motion support |

## Quick start (Windows / macOS / Linux, Python 3.10+)
```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```
The app opens at http://localhost:8501 on the **FC Academy** page. On the very first start it unpacks `data/fc_baseline.db.gz`
(a few seconds). No internet needed after installing. The standalone 3D dashboard needs nothing: double-click
**`Smart_FC_3D_Dashboard.html`** (works offline).

Tests: `pytest -q` (all, ~15 min) or `pytest -q -m "not slow"` (quick set). GitHub + Streamlit Cloud: `docs/DEPLOYMENT.md`.

## Headline results (all simulated)
- **Picking is the bottleneck.** Pickers are busy 91.3% of the time they are on the floor (shift minus breaks, no-shows excluded); orders wait
  185 min on average for a picker but under 15 min at any later step.
- **Today's staffing misses the target.** The recorded 3 weeks ship 86.86% on time (express 97.7%, standard 85.0%). Over 10 × 3-week runs
  the baseline averages **91.74%** and only 11 of 30 weeks meet 98%: Monday–Wednesday demand (the real weekly shape) builds a backlog that
  peaks on Thursday–Friday mornings.
- **Cheapest fix that holds up:** one extra picker on shift B (+AED 1,698 a week, +1.8%) → **98.37%**; two extra pickers → 99.23% (27/30 weeks).
  Moving cross-trained receivers to picking also lifts service, but pushes dock-to-stock past the 3.1 h best-in-class mark
  (4.0 h for one receiver, 21 h for one per shift) — it moves the problem inbound.
- **Real life costs real capacity:** without breaks (illegal, measured only for comparison) the same roster would reach 99.98%; a flu week
  (8% no-shows) drops service to 61.8% (one float picker per shift → 87.9%); 30% brand-new hires → 82.4%. Sorter jams cost only
  0.14 points because sorting is not the bottleneck; when breaks are taken barely matters (±0.2 pts) — the hour of capacity does.
- **Small teams need cover:** in simulated sale weeks one absent sorter or stager (teams of 2) stalled shipping even with enough pickers, so the
  optimiser now keeps an N − 1 cover for sort and stage and plans on break- and absence-adjusted hours.
- **Next week (9–15 Nov, includes the 11.11 sale, +56% that day):** today's roster would ship only 46.7% on time and +1 picker 58.6%. The optimised
  day-by-day roster (pickers, packers, sorters and stagers; MILP on break- and absence-adjusted hours, then 10 simulated weeks) reaches **98.90%**
  (9 of 10 weeks ≥ 98%) for **+AED 8,666 a week (+9.0%)** — the same number of picker shifts as "+1 picker", moved to the hours that matter, plus
  sort and stage cover. On payroll that is 31 pickers, 17 packers, 8 sorters and 9 stagers with one rest day each. `reports/FORECAST_AND_STAFFING.md`.
- **Vs industry best-in-class (WERC):** dock-to-stock (2.4 h vs < 3.1 h) meets it; on-time shipments (86.9% vs ≥ 99.5%), picking accuracy
  (99.0% vs ≥ 99.7%) and order cycle time (3.9 h vs < 3.36 h) do not. Sources in `docs/BENCHMARKS.md`.

## Project layout
```
dashboard/            Streamlit app: app.py, data.py (all numbers), ui.py (theme, game layer, glossary), views/ (20 pages), motion.py (animated + 3D charts),
                      twin3d.py + components/fc_twin/ (two-way 3D component), assets/ (light twin)
fc_sim/               model.py (SimPy DES), config.py (assumptions), storage.py, kpis.py, scenarios.py, forecast.py,
                      optimiser.py (MILP), eda.py, benchmarks.py, replay.py (task-log export for 3D)
database/schema.sql   tables, keys, CHECK constraints and one view per operation (picking/packing/sorting/staging/release/dispatch…)
sql/                  14 KPI queries — the only place KPIs are defined (incl. safety & people, equipment)
html_dashboard/       source of the standalone 3D dashboard (Three.js scene, actors, replay, simcore.js = the model in JS, overlays,
                      gamecore.js + game.js = the FC Manager game, game_reference.json = the coach's plans)
data/reference/       olist_demand_profile.json — the 31 numbers taken from the public Olist orders file (shape only)
tools/                olist_demand_profile.py (rebuilds that profile), game_reference.js (computes the coach's plans)
reports/              KPI baseline, EDA (+ figures), scenarios, forecast & staffing, testing report — all generated from the data
docs/                 REQUIREMENTS, ARCHITECTURE, ASSUMPTIONS, DATA_DICTIONARY, KPI_DEFINITIONS, BENCHMARKS, DASHBOARD, 3D_DASHBOARD, DEPLOYMENT
tests/                pytest suite (test_data, test_kpis, test_simulation, test_optimization, test_integration) + the phase check scripts + browser tests (tests/ui)
run_*.py              pipeline: simulation → KPIs → scenarios → forecast/optimise → sensitivity
```
Mapping to the master prompt's suggested layout: `src/` → `fc_sim/`, `digital_twin/` → `html_dashboard/`, `documentation/` → `docs/`.

## How the FC works in the model
- **Outbound:** order → released by the WMS in a 15-minute wave → **pick** (walk to the SKU's bin) → **pack** (error check, QC) → **sort** →
  **stage** (a dispatch associate moves it into its truck's lane) → leaves on a carrier truck at 10:00, 14:00, 18:00 or 21:30.
- **Inbound:** supplier truck → dock door → unload → **receive** (damage check) → **stow** (forklift).
- **Express orders** (15%) are promised a truck 1.5 h ahead instead of 2.5 h and go first among orders for the same truck.
- Two shifts (06:00–14:00, 14:00–22:00) with two 30-minute breaks each, taken in waves; scenarios and the optimiser can add early, mid or night shifts. Workers always pull the most urgent task.
- **Real life:** 3.4% of rostered worker-days are no-shows (BLS rate for warehouse/transport jobs), 10% of positions are new hires who start up to 50% slower
  and make more picking errors, the sorter jams about every 8 running hours, and wrong picks are re-done (rework).
- One status rule everywhere: 🟢 ≤ 90% busy and < 30 min queue · 🟠 90–97% or 30–120 min · 🔴 > 97% or ≥ 120 min (`docs/KPI_DEFINITIONS.md`).

## Rebuild everything from scratch
See `docs/DEPLOYMENT.md` (≈ 2.5 h on 2 cores, mostly the 330 scenario runs and the optimiser's simulation checks). Every report and the data dictionary are generated, never typed.

## Status (phases)
| Phase | What | Status |
|---|---|---|
| 0 | Requirements, architecture, roadmap | ✅ `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md` |
| 1 | Process model, discrete-event simulation, SQL schema, 64k measured orders | ✅ |
| 2 | KPI dictionary + 14 SQL KPI queries, independently verified | ✅ |
| 3 | EDA report | ✅ |
| 4 | Simulation engine (Python + identical browser port) | ✅ |
| 5 | Staffing optimisation (MILP + simulation loop, flow balance, sensitivity, penalty form) | ✅ |
| 6 | Scenarios: 33 × 10 runs (demand ±, pick/pack/sort/stage capacity, shifts, quality, faster picking, breaks, absence, new hires, sorter jams) | ✅ |
| 7 | Streamlit dashboard incl. game-style learning path, backlog aging, dispatch risk, benchmarks | ✅ |
| 8 | 3D digital twin (exact replay, overlays, playback presets, lab, 2D fallback) | ✅ |
| 9–10 | Motion and visual design system (light/dark, reduced motion) | ✅ |
| 11 | Testing (pytest + browser tests) | ✅ `reports/TESTING_REPORT.md` |
| 12 | Git-ready repository (.gitignore, compressed DB) + deployment guide | ✅ ready to push (needs your GitHub account) |
| 13 | Realism layer (breaks & 5-hour rule, no-shows, learning curve, sorter jams, Olist demand shape) + FC Manager game in the 3D dashboard | ✅ |

Bundled libraries (MIT / Apache-2.0, licences in `html_dashboard/vendor/`): Three.js, ECharts, fflate.
