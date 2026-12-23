"""Make sure data/fc_baseline.db exists AND belongs to this version of the code.

Used by the dashboard on first start (fresh clone, Streamlit Cloud) and by the tests.
Order: keep the .db if it matches the published KPI report -> unpack data/fc_baseline.db.gz -> rebuild by simulation (same seed).
The check matters: a packed database from an older model version has other columns and other numbers than the reports.
"""
from __future__ import annotations

import csv
import gzip
import shutil
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "fc_baseline.db"
KPI = ROOT / "reports" / "kpi_csv" / "kpi_summary.csv"
_LOCK = threading.Lock()
_ok: set[tuple] = set()


def _stamp(path: Path) -> tuple:
    s = path.stat()
    return str(path), s.st_size, s.st_mtime_ns


def db_matches(path: Path = DB) -> bool:
    """True if the file is readable, has the current schema and gives the published order count and on-time rate."""
    if not path.exists():
        return False
    if _stamp(path) in _ok:
        return True
    try:
        con = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
        try:
            con.execute("select available_min, present from worker_shifts limit 1").fetchone()
            con.execute("select 1 from breaks limit 1").fetchone()
            con.execute("select 1 from equipment_events limit 1").fetchone()
            n, rate = con.execute("select count(*), avg(coalesce(on_time, 0)) from orders where is_measured = 1").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return False
    if KPI.exists():
        with open(KPI, newline="") as f:
            pub = next(csv.DictReader(f))
        if int(float(pub["orders"])) != n or abs(float(pub["on_time_rate"]) - rate) > 1e-9:
            return False
    _ok.add(_stamp(path))
    return True


def ensure_db(path: Path = DB) -> str:
    """Returns what was done: 'ready', 'unpacked' or 'simulated'."""
    with _LOCK:                                             # two visitors may open a cold app at the same moment
        if db_matches(path):
            return "ready"
        gz = path.with_suffix(".db.gz")
        if gz.exists():
            tmp = path.with_suffix(".db.part")
            with gzip.open(gz, "rb") as fi, open(tmp, "wb") as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
            if db_matches(tmp):
                tmp.replace(path)
                return "unpacked"
            tmp.unlink()
        subprocess.run([sys.executable, str(ROOT / "run_simulation.py"), "--no-csv", "--out", str(path)], cwd=ROOT, check=True)
        if not path.exists():
            raise RuntimeError("The baseline simulation did not produce a database.")
        return "simulated"
