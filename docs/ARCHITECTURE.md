# Smart FC — System architecture

```mermaid
flowchart LR
  subgraph Engine["Simulation engine (fc_sim/)"]
    C[config.py<br/>assumptions] --> M[model.py<br/>SimPy DES]
    M --> S[storage.py<br/>tables + CSV]
  end
  S --> DB[(SQLite<br/>data/fc_baseline.db<br/>schema.sql: tables, keys,<br/>CHECKs, operation views)]
  DB --> K[sql/*.sql<br/>12 KPI queries]
  K --> R[reports/<br/>KPI, EDA, scenarios,<br/>forecast, testing]
  DB --> E[eda.py]
  E --> R
  subgraph Decide["Decision layer"]
    SC[scenarios.py<br/>25 × 10 runs] --> SS[scenario_summary.csv]
    FO[forecast.py<br/>Poisson GLM] --> OP[optimiser.py<br/>MILP · HiGHS]
    OP -->|validate 10 weeks| M
    OP --> SE[run_sensitivity.py<br/>sensitivity + penalty form]
  end
  DB --> SC
  DB --> FO
  subgraph UI["Presentation"]
    ST[Streamlit app<br/>dashboard/] 
    TW[3D twin<br/>html_dashboard/ → Smart_FC_3D_Dashboard.html<br/>Three.js + ECharts + simcore.js]
  end
  K --> ST
  SS --> ST
  SE --> ST
  DB -->|task log replay| TW
  SS --> TW
  TW -->|embedded| ST
```

## Layers and rules
| Layer | Code | Rule |
|---|---|---|
| Configuration | `fc_sim/config.py`, `data/reference/olist_demand_profile.json` | Every number is an assumption, documented in `docs/ASSUMPTIONS.md`; the order-arrival shape comes from public Olist data (`tools/olist_demand_profile.py`) |
| Simulation | `fc_sim/model.py` (SimPy), `html_dashboard/src/simcore.js` (browser port) | Common random numbers: demand and task times are drawn before the run (attendance and new-hire status per worker position, sorter jams on their own stream), so scenarios differ only by the change tested. Realism layer: breaks in waves, no-shows, learning curve, sorter jams |
| Data | `database/schema.sql`, `fc_sim/storage.py` | Keys, foreign keys and CHECK constraints enforced on write; one view per operation (picking_operations …) |
| Analytics | `sql/*.sql`, `fc_sim/kpis.py`, `fc_sim/eda.py` | Every KPI on every screen comes from these; pandas re-implementation checks them |
| Decision | `fc_sim/scenarios.py`, `forecast.py`, `optimiser.py`, `run_sensitivity.py` | Paired seeds, 10 replications, 95% CIs; MILP plans are re-validated in simulation |
| Presentation | `dashboard/` (Streamlit), `html_dashboard/` (3D + `gamecore.js`/`game.js` FC Manager game) | No numbers typed in; the 3D twin replays the recorded task log or a browser run of the same model; the game's coach plans are computed with the same engine (`tools/game_reference.js`) |

## Order flow in the model
```mermaid
flowchart LR
  A[🛒 Order arrives<br/>promise = first truck ≥ +2.5 h<br/>express +1.5 h] --> B[🧾 Release<br/>WMS wave every 15 min]
  B --> P[🧺 Pick] --> K[📦 Pack + QC]
  K -->|wrong item 1% · up to 2% for new hires| P
  K -->|bad pack 0.5%| K
  K --> S[🔀 Sort] --> G[🛗 Stage into truck lane] --> D[🚚 Dispatch<br/>10:00 · 14:00 · 18:00 · 21:30]
  I[🚛 Supplier truck] --> R[Receive] --> W[Stow] --> X[(Racks)] -.feeds.-> P
  J[⚠️ Sorter jam] -.stops.-> S
  Q[☕ Breaks · 🤧 no-shows · 🧑‍🎓 new hires] -.reduce capacity.-> P
```
