"""Facts behind the decision memo (README, reports/DECISION_MEMO.md, Start page). One source, so they cannot disagree."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import opscheck as O

ROOT = Path(__file__).resolve().parents[1]
OPTIONS = [("S00", "Today's team"), ("S01", "+1 evening picker"), ("S02", "+1 morning picker"), ("S03", "+2 pickers (one each shift)"),
           ("S09", "Move 1 receiver to picking"), ("S19", "+2 sorters (one each shift)")]


@lru_cache(maxsize=1)
def facts() -> dict:
    s = pd.read_csv(ROOT / "reports" / "scenario_summary.csv").set_index("scenario")
    k = pd.read_csv(ROOT / "reports" / "kpi_csv" / "kpi_summary.csv").iloc[0]
    bn = pd.read_csv(ROOT / "reports" / "kpi_csv" / "bottleneck.csv").iloc[0]
    st = pd.read_csv(ROOT / "reports" / "kpi_csv" / "stage_times.csv").set_index("stage")
    weeks = lambda x: int(round(s.loc[x, "share_weeks_meeting_target"] * 30))  # noqa: E731
    late = O.late_orders()
    p, c = O.pareto_trucks(late), O.pareto_causes(late)
    o = pd.DataFrame([{"scenario": i, "label": n, "on_time": s.loc[i, "on_time_rate"], "ci95": s.loc[i, "on_time_ci95"], "weeks": weeks(i),
                       "late": s.loc[i, "late_orders"], "cost": s.loc[i, "delta_total_cost_aed"], "dock": s.loc[i, "avg_dock_to_stock_h"]}
                      for i, n in OPTIONS])
    b, one, two = s.loc["S00"], s.loc["S01"], s.loc["S03"]
    return {"options": o, "base": b.on_time_rate, "base_weeks": weeks("S00"), "base_late": b.late_orders,
            "one": one.on_time_rate, "one_ci": one.on_time_ci95, "one_weeks": weeks("S01"), "one_cost": one.delta_total_cost_aed,
            "one_cost_pct": one.delta_total_cost_aed / b.total_cost_week_aed, "one_late_avoided": -one.delta_late_orders,
            "cost_per_late": one.delta_total_cost_aed / -one.delta_late_orders, "two": two.on_time_rate, "two_weeks": weeks("S03"),
            "two_cost": two.delta_total_cost_aed, "rec_orders": int(k.orders), "rec_late": int(k.late_orders), "rec_rate": k.on_time_rate,
            "pick_util": bn.utilization, "bottleneck": bn.stage, "pick_wait": st.loc["pick", "avg_wait_min"],
            "next_wait": st.loc[["pack", "sort", "stage"], "avg_wait_min"].max(), "trucks": p["trucks"], "trucks80": p["trucks_for_80pct"],
            "trucks80_share": p["share_covered"], "cause1": c.share.iloc[0], "cause2": c.share.iloc[1],
            "base_dock": b.avg_dock_to_stock_h, "move_dock": s.loc["S09", "avg_dock_to_stock_h"], "demand10": s.loc["S16", "on_time_rate"]}
