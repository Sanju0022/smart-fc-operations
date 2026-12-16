"""Simulation tests: scenarios, browser engine parity, dispatch-risk projection, conservation."""
import numpy as np
import pandas as pd
import pytest

from conftest import ROOT, has_node, run_check


@pytest.mark.slow
def test_phase3_scenarios():
    """Complete scenario grid, paired seeds, CIs, weekly figures (needs run_scenarios.py output)."""
    run_check("check_phase3.py")


@pytest.mark.slow
@pytest.mark.skipif(not has_node(), reason="needs Node.js")
def test_browser_engine_matches_python_model():
    run_check("check_simcore.py")


def test_order_conservation(db):
    """Every order is shipped, staged or still in process — never lost or double-counted."""
    o = pd.read_sql("select order_status, ready_min, ship_min, ship_truck_id from orders", db)
    assert o.order_status.isin(["shipped", "staged", "in_process"]).all()
    assert ((o.order_status == "shipped") == o.ship_min.notna()).all()
    pk = pd.read_sql("select sum(packages) n from outbound_trucks", db).n[0]
    assert pk == o.ship_min.notna().sum()


def test_short_run_reproducible_and_staffing_independent():
    from fc_sim import FCConfig, FCSimulation
    a = FCSimulation(FCConfig(seed=7, measure_days=1)).run()
    b = FCSimulation(FCConfig(seed=7, measure_days=1)).run()
    assert [o["created_min"] for o in a.orders.values()] == [o["created_min"] for o in b.orders.values()]
    cfg = FCConfig(seed=7, measure_days=1); cfg.headcount = {**cfg.headcount, "stage": {"A": 3, "B": 3}}
    c = FCSimulation(cfg).run()
    assert [o["_pick_t"][0] for o in a.orders.values()] == [o["_pick_t"][0] for o in c.orders.values()]   # common random numbers


def test_dispatch_risk_projection_is_useful():
    import sys; sys.path.insert(0, str(ROOT))
    from dashboard import data
    v = data.risk_rule_validation()
    assert v["precision_critical"] > 5 * v["base_rate"], v
    assert v["recall_critical_or_warning"] >= 0.8, v


def test_realism_layer_breaks_absence_jams():
    """Breaks are taken in waves and never leave a 5-hour stretch; no-show rate and jam rate are near their assumptions."""
    import sys; sys.path.insert(0, str(ROOT))
    from fc_sim.config import FCConfig
    from fc_sim.model import FCSimulation
    from fc_sim.storage import build_tables
    cfg = FCConfig(measure_days=7, seed=7)
    t = build_tables(FCSimulation(cfg).run())
    ws, br, ev = t["worker_shifts"], t["breaks"], t["equipment_events"]
    pres = ws[ws.present == 1]
    assert (pres.break_min == 60).all() and (pres.max_stretch_min <= cfg.max_continuous_work_min).all()
    # waves: at the first break time of shift A, only wave-0 people (odd slots) are on a break
    first = br[(br["shift"] == "A") & (br.planned_start_min % 1440 == 360 + 150)]
    assert first.worker_id.str[-2:].astype(int).sub(1).mod(2).eq(0).all()
    assert 0.01 < (ws.present == 0).mean() < 0.07                        # 3.4% assumption, 1 week
    jams_per_day = len(ev) / cfg.total_days
    assert 0.8 < jams_per_day < 4.5                                         # 16 running hours / 8 h MTBF = 2 a day
    # a jam stops sorting: no sort task starts inside a jam
    tk = t["tasks"]; s = tk[tk.stage == "sort"].start_min.to_numpy()
    inside = sum(((s > a + 1e-9) & (s < b - 1e-9)).sum() for a, b in zip(ev.start_min, ev.end_min))
    assert inside == 0
    # new hires: slower on their first day than experienced workers (speed multiplier > 1)
    assert (ws[(ws.new_hire == 1) & (ws.present == 1)].speed_mult > 1).all() and (ws[ws.new_hire == 0].speed_mult == 1).all()
