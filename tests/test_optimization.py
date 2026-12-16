"""Optimisation tests: MILP constraints, roster applied in simulation, sensitivity outputs."""
import json

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT, run_check


@pytest.mark.slow
def test_phase6_forecast_and_optimiser():
    run_check("check_phase6.py")


def test_milp_meets_every_deadline_window():
    from fc_sim import forecast as F
    from fc_sim import optimiser as O
    S = json.loads((ROOT / "data" / "forecast_optimise_summary.json").read_text())
    fut = pd.read_csv(ROOT / "data" / "forecast_next_week.csv")
    demand = np.concatenate([F.actual_week0()[6 * 24:], fut.upper.to_numpy()])
    plan = O.optimise(demand, S["minutes_per_order"], S["final_target_utilisation"], time_limit=30)
    assert plan.counts is not None
    cfg = O.FCConfig()
    D, cut = O.demand_matrix(demand, cfg)
    H = len(demand) + 48
    show = 1 - cfg.absence_rate                                           # expected show-up rate
    avail = {s: O.break_availability(cfg, st_, en) for s, (st_, en, _) in O.TEMPLATES.items()}   # share of each hour not on a break
    for r in O.ROLES:
        rate = 60 * S["final_target_utilisation"] / S["minutes_per_order"][r]
        cap = np.zeros(H)
        for s, (st_, en, _) in O.TEMPLATES.items():
            for d in range(O.N_DAYS):
                for h in range(H):
                    if d * 1440 + st_ <= h * 60 < d * 1440 + en:
                        cap[h] += plan.counts[r][s][d] * rate * show * avail[s][h - d * 24]
        cum = D[::-1].cumsum(0)[::-1]
        for j, c in enumerate(cut):
            dl = int((c - O.BUFFER[r]) // 60)
            if dl <= 0 or dl > H:
                continue
            for a in range(min(dl, len(demand))):
                need = cum[a, :j + 1].sum()
                if need >= 0.5:
                    assert cap[a:dl].sum() >= need - 1e-6, (r, a, c)
        for h in range(H):   # physical limit + flow balance (downstream keeps up with the pickers on duty) + N - 1 cover
            def on(role, w=False):
                return sum(plan.counts[role][s][d] * (show * avail[s][h - d * 24] if w else 1)
                           for s, (st_, en, _) in O.TEMPLATES.items() for d in range(O.N_DAYS) if d * 1440 + st_ <= h * 60 < d * 1440 + en)
            assert on(r) <= O.MAX_CONCURRENT[r]
            if r != "pick":
                k = S["minutes_per_order"][r] / S["minutes_per_order"]["pick"]
                assert on(r, True) >= on("pick", True) * k - 1e-6, (r, h)
                if O.REDUNDANCY.get(r) and O.OPERATING_HOURS[0] <= h % 24 < O.OPERATING_HOURS[1] and h // 24 in O.PLAN_DAYS:
                    assert on(r) - O.REDUNDANCY[r] >= on("pick") * k - 1e-6, ("N-1", r, h)


def test_sensitivity_outputs_consistent():
    p = ROOT / "data" / "optimiser_sensitivity.csv"
    if not p.exists():
        pytest.skip("run run_sensitivity.py first")
    s = pd.read_csv(p)
    s["value"] = pd.to_numeric(s["value"], errors="coerce")
    base = s[s.parameter == "base"].iloc[0]
    s = s[s.feasible.astype(bool)]                                           # infeasible cases (e.g. +30% demand: pack benches) have no cost
    up = s[(s.parameter == "demand") & (s.value > 1)].sort_values("value")
    assert (up.model_cost_week_aed.diff().dropna() >= -1e-6).all()          # more demand never cheaper
    assert (up.model_cost_week_aed >= base.model_cost_week_aed - 1e-6).all()
    # more safety margin (lower rho) never cheaper — allowing for HiGHS's reported optimality gap (solves are time-limited)
    rho = s[s.parameter == "target_utilisation"].sort_values("value")
    tol = (rho.model_cost_week_aed * rho.mip_gap.fillna(0)).max() if "mip_gap" in rho else 0
    assert (rho.model_cost_week_aed.diff().dropna() <= tol + 1e-6).all()
    assert (rho.model_cost_week_aed >= base.model_cost_week_aed - tol - 1e-6).all()
    fr = pd.read_csv(ROOT / "data" / "cost_service_frontier.csv").sort_values("penalty_per_late_order_aed")
    assert (fr.best_on_time.diff().dropna() >= -1e-9).all()                   # higher penalty never buys less service
