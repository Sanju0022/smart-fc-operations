"""Ops checks and decision memo: recomputed independently, and the published text must match the data."""
import numpy as np
import pandas as pd

from conftest import ROOT
from fc_sim import bootstrap, memo, opscheck as O


def test_packed_database_matches_reports(tmp_path):
    """The .db.gz that Streamlit Cloud unpacks must be the version the reports were made from."""
    import gzip
    import shutil
    p = tmp_path / "x.db"
    with gzip.open(ROOT / "data" / "fc_baseline.db.gz", "rb") as fi, open(p, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    assert bootstrap.db_matches(p)


def test_stale_or_broken_database_is_rejected(tmp_path):
    import sqlite3
    p = tmp_path / "old.db"
    assert not bootstrap.db_matches(p)
    c = sqlite3.connect(p); c.execute("create table orders(is_measured, on_time)"); c.commit(); c.close()
    assert not bootstrap.db_matches(p)
    p.write_bytes(b"not a database at all, really" * 50)
    assert not bootstrap.db_matches(p)


def test_littles_law_holds():
    d = O.littles_law().set_index("queue")
    assert abs(d.loc["all_open_orders", "gap_pct"]) < 0.005
    assert d.gap_pct.abs().max() < 0.05


def test_littles_law_exact_with_continuous_queue(db):
    """The hourly-snapshot gap is a sampling effect: with the queue measured continuously it disappears."""
    import json
    cfg = json.loads(db.execute("select config_json from run_meta").fetchone()[0])
    t0 = cfg["warmup_days"] * 1440.0; t1 = t0 + cfg["measure_days"] * 1440.0
    t = pd.read_sql("select stage, queued_min q, start_min s from tasks", db)
    d = O.littles_law().set_index("queue")
    for s, g in t.groupby("stage"):
        cont = np.clip(np.minimum(g.s, t1) - np.maximum(g.q, t0), 0, None).sum() / (t1 - t0)
        assert abs(cont / d.loc[s, "predicted_l"] - 1) < 0.005, s


def test_staffed_minutes_against_brute_force():
    rng = np.random.default_rng(1)
    for a, w in zip(rng.integers(0, 4000, 200), rng.integers(0, 3000, 200)):
        m = np.arange(a, a + w) % 1440
        assert O.staffed_minutes(a, a + w) == ((m >= 360) & (m < 1320)).sum()


def test_late_order_delays_add_up(db):
    late = O.late_orders()
    n = db.execute("select count(*) from orders where is_measured = 1 and on_time = 0").fetchone()[0]
    assert len(late) == n
    total = late[list(O.CAUSES)].sum(axis=1)
    assert np.allclose(total, late.ready_min - late.created_min, atol=1e-6)      # every minute is explained once
    c = O.pareto_causes(late)
    assert c.late_orders.sum() == n and abs(c.cum_share.iloc[-1] - 1) < 1e-12


def test_decision_memo_is_in_sync():
    import sys
    sys.path.insert(0, str(ROOT / "reports"))
    import make_decision_memo as M
    text = M.build()
    assert (ROOT / "reports" / "DECISION_MEMO.md").read_text(encoding="utf-8") == M.page(text)
    assert text in (ROOT / "README.md").read_text(encoding="utf-8")
    assert memo.facts()["one"] > 0.98
