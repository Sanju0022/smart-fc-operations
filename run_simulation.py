"""Run the baseline FC simulation and save it to data/fc_baseline.db.

Usage:  python run_simulation.py            (seed 42; also writes data/csv/)
        python run_simulation.py --seed 7 --out data/fc_seed7.db
"""
import argparse
import time

import json
from dataclasses import asdict

import pandas as pd

from fc_sim import FCConfig, FCSimulation, build_tables, write_sqlite
from fc_sim.storage import export_csv


def scenario_table() -> pd.DataFrame:
    """simulation_scenarios: every scenario and the settings it changes vs the baseline."""
    from fc_sim.scenarios import SCENARIOS, make_config
    base = json.loads(FCConfig().to_json())
    rows = []
    for sc in SCENARIOS:
        cfg = json.loads(make_config(sc.sid, base["seed"]).to_json())
        diff = {k: v for k, v in cfg.items() if v != base.get(k)}
        rows.append({"scenario_id": sc.sid, "name": sc.name, "question": sc.question, "change": sc.change,
                     "config_diff": json.dumps(diff)})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data/fc_baseline.db")
    ap.add_argument("--no-csv", dest="csv", action="store_false", help="skip the CSV export")
    args = ap.parse_args()

    t0 = time.time()
    cfg = FCConfig(seed=args.seed)
    sim = FCSimulation(cfg).run()
    tables = build_tables(sim)
    tables["simulation_scenarios"] = scenario_table()
    path = write_sqlite(tables, args.out)
    if args.csv:
        rows = export_csv(path, "data/csv")
        print("CSV export (data/csv/):", ", ".join(f"{k} {v:,}" for k, v in rows.items()))
    print(f"Saved {path} in {time.time() - t0:.1f}s")
    for name, df in tables.items():
        print(f"  {name:16s} {len(df):>8,d} rows")


if __name__ == "__main__":
    main()
