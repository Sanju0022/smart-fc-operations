# Smart FC — Requirements specification (Phase 0)

> Independent portfolio project inspired by how e-commerce fulfillment centers (FCs) work. **All operational data is synthetic.**
> No company's internal systems, data, algorithms or performance figures are used or claimed.

## 1. Business problem
An FC must ship every customer order on the carrier truck it was promised to. Orders arrive around the clock, but labour is
scheduled in shifts and every process step has limited capacity. When one step cannot keep up, orders queue, the backlog carries
into the next day, and trucks leave without them. Managers need to see **what is happening, why, and what to change** — and to
test changes (more people, other shifts, faster processes) before paying for them.

## 2. Objectives
1. Model the complete order lifecycle: arrival → release → pick → pack → sort → stage → dispatch (plus inbound receive → stow).
2. Produce a reproducible operational dataset (50,000–100,000 orders) in a documented SQL schema.
3. Define and validate the KPIs managers use (throughput, cycle time, waiting/backlog, labour, quality, dispatch).
4. Find the bottleneck with evidence; quantify backlog aging and dispatch risk.
5. Test staffing / capacity / demand scenarios fairly (paired seeds, replications, confidence intervals).
6. Optimise the roster (cost vs service), with sensitivity analysis.
7. Present it all in a dashboard that a non-specialist can understand (game-style learning path) and a manager can use,
   including an interactive 3D digital twin that only shows what the simulation recorded.
8. Compare the FC with current industry standards (public WERC benchmarks).

## 3. Business questions → where they are answered
| # | Question | Answer lives in |
|---|---|---|
| 1 | How many orders enter and leave? | Executive command center, Service & dispatch, `sql/01`, `sql/06` |
| 2 | Which stage is the bottleneck? | Level 3, Labour & bottleneck, EDA F2, `sql/11` |
| 3 | Why is the backlog increasing? | EDA F1/F3/F4, Backlog & dispatch risk |
| 4 | How long do orders wait at each station? | EDA (stations), `sql/05`, Level 2 |
| 5 | How efficiently is the workforce used? | Labour page, EDA F6, `sql/07` |
| 6 | Which orders are at risk of missing dispatch? | Backlog & dispatch risk (validated projection) |
| 7 | What happens when demand increases? | Scenarios Q5/Q6 (+10/15/20/30%), Mission 2, Optimiser sensitivity |
| 8 | How many additional workers are required? | Scenarios S13–S15, S22–S24; Optimiser |
| 9 | Which station needs capacity? | Bottleneck evidence + Q7 (sort/stage capacity barely matter) |
| 10 | Additional labour cost? | Every scenario (Δ AED/week with 95% CI), Optimiser |
| 11 | Best cost-service configuration? | Optimiser (MILP + simulation; penalty form trade-off) |
| 12 | How can decisions improve on-time dispatch? | Executive recommendations, Mission mode, Benchmarks |

## 4. Scope
**In:** one FC, outbound and inbound flows, two day shifts (+ optional early/mid/night), express vs standard orders, order lines and
SKU locations, quality errors and rework, carrier cut-offs, staffing scenarios, forecasting next week, roster optimisation, dashboard, 3D twin.
**Out:** inventory stock-outs, returns, transport after the dock, equipment breakdowns, absenteeism, learning curves, real-time data feeds.

## 5. Confirmed requirements vs proposed assumptions
| Item | Status |
|---|---|
| Workflow stages, KPIs, simulation, optimisation, Streamlit + Three.js, pytest, docs | Confirmed (master prompt) |
| 3 weeks / ~84,000 measured orders, seed 42 | Proposed and adopted (fits the 50–100k target) |
| Shift pattern, headcount, process-time distributions, error rates | Assumptions — `docs/ASSUMPTIONS.md` |
| Order release = WMS wave (no labour); staging = staffed station | Design decision — `docs/ASSUMPTIONS.md` |
| AED 30 per paid hour, +25% night premium | Illustrative assumption |
| 98% on-time target; WERC best-in-class 99.5% | Target = assumption; benchmark = public source |
| Synthetic data only (no public FC event data at this granularity exists) | Confirmed |

## 6. Technical requirements
Python 3.10+, pandas, NumPy, SimPy, SQLite, SciPy (HiGHS MILP), scikit-learn (forecast), Streamlit ≥ 1.65, Plotly, Three.js (bundled),
ECharts (bundled), pytest. Runs offline after `pip install`. Reproducible from seeds. Analytics, simulation, optimisation and
visualisation are separate modules (`docs/ARCHITECTURE.md`).

## 7. Deliverables and acceptance checklist
| Deliverable | Acceptance test | Status |
|---|---|---|
| Reproducible dataset + SQL schema (11 master-prompt tables as tables/views) | `tests/test_data.py` | ✅ |
| KPI engine (12 SQL files) independently verified | `tests/test_kpis.py` | ✅ |
| EDA report | `reports/EDA_REPORT.md`, EDA page | ✅ |
| Discrete-event simulation (Python + identical browser port) | `tests/test_simulation.py` | ✅ |
| Scenarios (25 × 10 replications) | `check_phase3.py` | ✅ |
| Staffing optimiser + sensitivity + penalty form | `tests/test_optimization.py` | ✅ |
| Streamlit dashboard (18 pages incl. 5-level game) | `tests/test_integration.py` + browser checks | ✅ |
| 3D digital twin (replay, overlays, playback presets, lab, 2D fallback) | `check_3d_dashboard.py` + browser checks | ✅ |
| Documentation | this folder | ✅ |
| Git repository + deployment | `docs/DEPLOYMENT.md` | Ready to push (needs the owner's GitHub account) |
