# Smart FC — Repository and deployment

## Run locally (Windows / macOS / Linux)
```bash
pip install -r requirements.txt
streamlit run dashboard/app.py          # opens http://localhost:8501
```
On first start the app unpacks `data/fc_baseline.db.gz` (≈35 MB → 100 MB, a few seconds). If neither file exists it rebuilds the
baseline by simulation (≈30–60 s). The standalone 3D dashboard needs nothing: double-click `Smart_FC_3D_Dashboard.html`.

## Put it on GitHub
Large regenerable files are ignored (`.gitignore`): the raw SQLite database (kept as `data/fc_baseline.db.gz`, under GitHub's 100 MB
limit), `data/csv/` (rebuild with `python run_simulation.py`) and `resume/`.
```bash
git init -b main
git add -A
git commit -m "Smart FC Operations decision-support system"
# create an empty repository called smart-fc-operations on github.com (no README), then:
git remote add origin https://github.com/<your-user>/smart-fc-operations.git
git branch -M main
git push -u origin main
```

## Deploy on Streamlit Community Cloud (free)
1. Sign in at https://share.streamlit.io with the same GitHub account → **Create app** → *Deploy a public app from GitHub*.
2. Repository: `<your-user>/smart-fc-operations`, branch `main`, main file path: `dashboard/app.py`.
3. Advanced settings → Python 3.12. Deploy. The first boot installs `requirements.txt` and unpacks the database.
4. Test the deployment: open every page from the sidebar (or run `pytest tests/test_integration.py` locally against the same commit).

Notes: the What-if simulator and Mission mode run real simulations on the server (1 week ≈ 10–20 s on Community Cloud's shared CPU).
The full 3D twin is embedded in the Digital twin page (7 MB, loads once per session).

## Rebuild everything from scratch
```bash
# optional: rebuild the demand shape from the public Olist orders file (the 31-number result is already in data/reference/)
# python -I tools/olist_demand_profile.py /path/to/olist_orders_dataset.csv
python run_simulation.py            # baseline database + CSV (≈30 s)
python run_kpis.py                  # KPI CSVs
python run_scenarios.py             # 33 scenarios × 10 runs × 3 weeks (≈55 min on 2 cores)
python run_forecast_optimise.py     # forecast + MILP + 10-week validation (≈30 min: each MILP solve may use its 120 s limit)
python run_sensitivity.py           # optimiser sensitivity + penalty-form trade-off (≈5 min)
python reports/make_kpi_baseline.py && python reports/make_scenarios_report.py && python reports/make_forecast_report.py
python reports/make_eda_report.py
python database/make_data_dictionary.py
python build_3d_dashboard.py        # standalone 3D HTML (+ the game's coach plans via Node, cached in html_dashboard/game_reference.json, ≈2 min the first time)
gzip -kf data/fc_baseline.db        # refresh the compressed copy used for deployment
pytest -q                           # all tests (add -m "not slow" for the quick set)
```
