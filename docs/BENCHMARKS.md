# Smart FC — Industry benchmarks ("current standards")

The dashboard (Level 5 · Beat the benchmark) compares the simulated FC with best-in-class values from the
**WERC DC Measures** surveys (Warehousing Education and Research Council). "Best-in-class" = the top 20% of respondents.

**Caveats.** Respondents are mostly general distribution centres and 3PL warehouses (largely North America), not only e-commerce FCs.
Some definitions differ from ours (noted below). The comparison shows where the gaps would be; it is not a claim about any real operation.
Values and definitions are in `fc_sim/benchmarks.py` (single source used by the dashboard and tests).

| Metric | Best-in-class | Year | Our measure (from the simulation) | Note |
|---|---|---|---|---|
| On-time shipments | ≥ 99.5% | 2026 | on_time_rate (orders loaded on or before the promised truck) | |
| Order-picking accuracy | ≥ 99.7% | 2026 | 1 − share of orders with a wrong first pick | per order |
| Dock-to-stock cycle time | < 3.1 h | 2026 | truck arrival → carton stowed (average) | |
| Internal order cycle time | < 3.36 h | 2025 | click → truck departure | ours includes waiting for one of 4 scheduled trucks |
| … to "ready to ship" | < 3.36 h | 2025 | click → staged in the lane | our own split, same benchmark |
| Lines picked and shipped per person-hour | ≥ 70 | 2025 | order lines shipped ÷ paid pick+pack+sort+stage hours | our model is fully manual |
| Supplier receipts damage-free | ≥ 99.07% | 2025 | 1 − damaged cartons share | WERC counts orders, we count cartons |

Status colours: green = meets best-in-class; amber = within reach (for percentages: our miss rate ≤ 2× the best-in-class miss rate;
for times/rates: within 10%); red = further away.

## Sources
- Yale Materials Handling, *Improving DC metrics — WERC 2026 DC Measures update* (white paper): on-time shipments ≥ 99.5%, dock-to-stock < 3.1 h, order-picking accuracy ≥ 99.7%.
  https://www.yale.com/4a4034/globalassets/coms/yale/north-america/documents/white-papers/yal-1558_werc2026updates_improvingdcmetricswhitepaper.pdf
- Yale, *WERC 2025 DC metrics infographic*: internal order cycle time < 3.36 h, supplier orders received damage free ≥ 99.07%.
  https://www.yale.com/globalassets/coms/yale/north-america/documents/white-papers/snack-drawer/YALE-1520_WERC-DC-Metrics-infographic.pdf
- Extensiv, *3PL fulfillment KPIs, formulas and benchmarks* (citing the 2025 WERC DC Measures Report): ≥ 70 lines picked and shipped per person-hour.
  https://www.extensiv.com/blog/3pl-fulfillment-kpis-formulas-benchmarks
- Yale, *Benchmarking and improving DC metrics* (WERC 2023): best-in-class = top 20% of respondents.
  https://www.yale.com/globalassets/coms/yale/north-america/documents/white-papers/0000ybc0wp001_e_en-us_benchmarking-and-improving-dc-metrics.pdf

Utilisation guidance (75–90% healthy, > 97% critical) is not a WERC benchmark; it follows queueing theory (waiting time grows without
limit as utilisation approaches 100%) and is the project's own documented threshold.
