"""Shared pytest helpers. The phase check scripts (tests/check_*.py) stay runnable on their own;
pytest runs each one and fails with the exact [FAIL] lines it printed."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fc_sim.bootstrap import ensure_db  # noqa: E402


def pytest_sessionstart(session):
    ensure_db()                     # a fresh clone has only the packed database


def run_check(script: str, timeout: int = 1800) -> str:
    p = subprocess.run([sys.executable, str(ROOT / "tests" / script)], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    out = p.stdout + p.stderr
    fails = [line for line in out.splitlines() if line.startswith("[FAIL]")]
    passes = len(re.findall(r"^\[PASS\]", out, flags=re.M))
    assert p.returncode == 0 and not fails, f"{script}: {len(fails)} failed / {passes} passed\n" + "\n".join(fails) + "\n" + out[-3000:]
    return out


@pytest.fixture(scope="session")
def db():
    import sqlite3
    con = sqlite3.connect(f"file:{(ROOT / 'data' / 'fc_baseline.db').as_posix()}?mode=ro", uri=True)
    yield con
    con.close()


def has_node() -> bool:
    return shutil.which("node") is not None
