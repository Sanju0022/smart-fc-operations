"""Run the KPI SQL files in sql/ against a simulation database.

    from fc_sim.kpis import run_all_kpis
    kpis = run_all_kpis("data/fc_baseline.db")   # {"kpi_summary": DataFrame, ...}

Each file sql/NN_name.sql holds ONE SELECT statement; the result is keyed by "name".
The Streamlit dashboard (Phase 4) will call this same function, so the
dashboard and the reports always use identical calculations.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def kpi_files() -> dict[str, Path]:
    return {re.sub(r"^\d+_", "", p.stem): p for p in sorted(SQL_DIR.glob("*.sql"))}


def run_kpi(con: sqlite3.Connection, name: str) -> pd.DataFrame:
    return pd.read_sql(kpi_files()[name].read_text(encoding="utf-8"), con)


def run_all_kpis(db_path: str | Path) -> dict[str, pd.DataFrame]:
    # read-only connection: KPIs never change the data
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as con:
        return {name: run_kpi(con, name) for name in kpi_files()}


def export_csv(kpis: dict[str, pd.DataFrame], out_dir: str | Path) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in kpis.items():
        df.to_csv(out / f"{name}.csv", index=False)
    return out
