# Smart FC Control Tower — Dashboard Guide

A Streamlit app on top of the simulated FC. It does **not** calculate KPIs its own way: every number comes from the same SQL files (`sql/*.sql`) used in the reports, or from the Phase 3 scenario files.

## Run it
```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```
Open http://localhost:8501. Works offline: Three.js is bundled in `dashboard/vendor/`, no internet needed.

## Pages (22, in five groups)
### Overview
| Page | What it does |
|---|---|
| **Start here (3 minutes)** | The home page: the problem, the cause, the decision and what real data would be needed. Numbers from `fc_sim/memo.py`, the same source as the README memo |
### Learn (game mode) — for anyone, no warehouse knowledge needed
| Page | What it does |
|---|---|
| **FC Academy** | 3 headline numbers, the 20-second version, a map of 5 levels with XP, badges and shortcuts |
| **1 · How an FC works** | Animated flow (inbound + 7 outbound steps); parcels slow down at overloaded steps; open each station for a plain explanation, an everyday analogy, what goes wrong, and its live numbers |
| **2 · Follow one order** | Pick a story (express / typical / late): an animated timeline of a real order from the task log, with waiting vs working time |
| **3 · Find the bottleneck** | Two-question challenge; correct answers are computed from the KPIs and the simulated scenario runs |
| **4 · Mission: fix the FC** | Three missions (normal week / +10% sale / zero budget): set the roster, run the real simulation (1 week), earn up to ⭐⭐⭐ within a budget; coach notes from your run; attempts table |
| **5 · Beat the benchmark** | Scorecard vs WERC best-in-class (7 measures) with bullet charts, what would close each gap, and sources |
### Monitor
| Page | What it answers |
|---|---|
| **Executive command center** | KPI cards vs target, daily on-time (click a day → focus), utilisation by station, the story in four lines, management insights (observed vs proposed actions, all from data) |
| **3D Control Room** | The full 3D twin and Streamlit linked both ways: click a station, person or truck in 3D → the right panel drills into it at that minute (live queue, busy/on shift, time to clear, the station's day hour by hour); Streamlit overlay / camera / speed / play controls, jump buttons (peak backlog, worst truck, shift change) and a clickable 3-week backlog timeline steer the 3D clock; "see every order at risk at this minute" opens the Backlog page at that hour |
| **Digital twin (3D)** | The full task-by-task 3D twin embedded (overlays, 0.5×–4× presets, lab), or the light hourly twin for slower devices; download the standalone file |
| **Service & dispatch** | Placed vs shipped, on-time by truck wave, hourly backlog with truck departures, lateness |
| **Backlog & dispatch risk** | Freeze the FC at any hour: backlog by step and by age, trend, the list of orders projected to miss their truck (CSV), and how accurate that projection was |
| **Labour & bottleneck** | Utilisation by role and shift, waits, bottleneck ranking, productivity and overtime |
| **Quality & inbound** | Accuracy, first-pass yield, rework, dock-to-stock, damage |
| **Safety, people & equipment** | Break compliance vs the legal 5-hour rule, people on a break by time of day (waves vs truck times), no-shows per day, new hires' learning curves, sorter jams and downtime, what each costs in the scenarios (Q9/Q10), and people needed on payroll (rest days + absence cover) |
### Analyse & decide
| Page | What it answers |
|---|---|
| **EDA report** | Findings (what → issue → process → factors → action), data quality, demand heatmap, station distributions, queues, labour, quality, cycle time, correlations |
| **Ops checks** | Little's Law on every queue, Pareto of late orders by cause and by truck, Theory of Constraints with the scenario results (`fc_sim/opscheck.py`) |
| **Scenarios** | 33 scenarios × 10 runs × 3 weeks with 95% CIs; cost vs late orders; run-by-run comparison; demand growth +10/15/20/30% |
| **What-if simulator** | Your own staffing / demand / quality settings, 1 or 3 simulated weeks |
| **Optimiser** | Recommendation, the maths, try-it-yourself MILP, sensitivity (tornado + simulated checks), penalty-form cost-service trade-off |
| **Forecast & staffing** | Next week's hourly forecast (11.11 sale) and the optimised roster tested in 10 simulated weeks |
### Reference
| **Data & methods** | Assumptions, KPI definitions, data dictionary, benchmarks, requirements, architecture, table explorer, exports |

## Interactive features across pages
- **Two-way 3D component** (`dashboard/twin3d.py`): the 3D page is served as a Streamlit component (static, cached by the browser) and speaks the
  component protocol — events out (`select`, `pause`, `seek`, `ready` with the live state at that minute), commands in (`t`, `view`, `overlay`, `speed`, `play`, `select`).
- **Executive command center:** ▶ time-lapse of every station's queue through any day (Plotly animation with play/pause and slider);
  click a station bar → details dialog → "watch it at its peak in 3D".
- **Level 1:** every station has "see it live in the 3D warehouse", which opens the Control Room at that station's busiest hour.
- **Backlog:** rotatable 3D backlog landscape (day × hour × open orders); hand-off from the Control Room at the chosen minute.
- **Scenarios:** rotatable 3D scenario space (extra cost × late orders × pick utilisation, colour = on-time).

## Global controls (sidebar)
- **Focus day** — filters hourly charts and sets the digital twin start time. Clicking a day bar on Overview or Service sets it too.
- **Animations** — count-up numbers, card motion and 3D movement. Also off automatically when the device asks for reduced motion.
- **FC Academy progress** — XP, levels and badges (this browser session only).
- **Jargon buster** — searchable plain-language glossary of every term.
- **Alerts** — KPI breaches found in the data (on-time, days below target, overloaded stations, quality, peak backlog).
- **Theme** — follows the system; switch light/dark in ⋮ → Settings. Charts, cards and the 3D scene follow it.

## Labels
- **Simulated** — produced by the simulation model, not real company data.
- **Calculated** — a KPI computed from the simulated records by SQL.
- Targets are illustrative. Labour cost uses an illustrative AED 30 per paid hour.

## Design choices
- Colours: a colour-blind-checked palette; status colours (green ✔, amber ▲, red ✖) always come with an icon or label.
- Each key chart has a **"What this tells you"** note. All numbers inside the notes are computed from the data at run time.
- No dual-axis charts; legends on every multi-series chart.

## Features left out on purpose
- **Presentation / storytelling mode** — the Overview page already tells the story in order.
- **Live anomaly feed** — the data is one simulated week, not a live stream; alerts cover it.

## Known limitations
- All data is simulated (see `docs/ASSUMPTIONS.md`).
- The light twin shows hourly snapshots; the full 3D twin (embedded) replays every task.
- The what-if simulator runs one week per click (≈ 5–15 s on a laptop). One week is one possible outcome; the Scenarios page uses 10.
- Phone: everything works, but the 3D view is small — pinch to zoom or use a camera preset.
- Theme switching uses Streamlit's own menu (⋮ → Settings); there is no separate toggle in the sidebar.
