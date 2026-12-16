"""KPI tests: SQL vs independent pandas, benchmark rules, EDA consistency."""
import numpy as np
import pandas as pd

from conftest import ROOT, run_check


def test_phase2_sql_matches_pandas():
    """Every SQL KPI table recomputed independently in pandas, plus an overloaded run (never-shipped = late)."""
    run_check("check_phase2.py")


def test_on_time_denominator_counts_every_order(db):
    s = pd.read_csv(ROOT / "reports" / "kpi_csv" / "kpi_summary.csv").iloc[0]
    o = pd.read_sql("select on_time from orders where is_measured = 1", db)
    assert s.orders == len(o)
    assert abs(s.on_time_rate - o.on_time.fillna(0).mean()) < 1e-12


def test_benchmark_status_rules():
    from fc_sim import benchmarks as B
    b = {"higher": True, "value": 0.995, "fmt": "pct"}
    assert B.status(b, 0.996) == "good" and B.status(b, 0.991) == "warning" and B.status(b, 0.97) == "critical"
    c = {"higher": False, "value": 3.1, "fmt": "h"}
    assert B.status(c, 2.0) == "good" and B.status(c, 3.3) == "warning" and B.status(c, 5.0) == "critical"
    assert all(k in B.SOURCES for k in {x["source"] for x in B.BENCHMARKS})


def test_eda_findings_are_data_driven():
    from fc_sim import eda as E
    e = E.load()
    f = E.findings(e)
    assert len(f) >= 6 and all(set(x) >= {"data", "issue", "process", "factors", "action"} for x in f)
    st = E.stage_stats(e).set_index("stage")
    k = pd.read_csv(ROOT / "reports" / "kpi_csv" / "stage_times.csv").set_index("stage")
    assert np.allclose(st.loc[k.index, "wait_mean"], k.avg_wait_min) and np.allclose(st.loc[k.index, "touch_mean"], k.avg_touch_min)
    corr = E.daily_correlation(e)
    assert np.allclose(np.diag(corr), 1) and (corr.abs() <= 1 + 1e-9).all().all()
