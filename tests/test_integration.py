"""Integration tests: dashboard numbers vs reports, 3D file vs database, every Streamlit page renders."""
import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT, run_check

PAGES = ["start", "ops_checks", "academy", "learn_flow", "learn_order", "learn_bottleneck", "benchmarks", "overview", "service", "backlog", "labour", "quality",
         "eda", "scenarios", "optimiser", "forecast", "data_methods", "twin_page", "control_room", "people"]


def test_phase4_dashboard_numbers():
    run_check("check_phase4.py")


def test_3d_dashboard_numbers():
    if not (ROOT / "Smart_FC_3D_Dashboard.html").exists():
        pytest.skip("build the 3D dashboard first")
    run_check("check_3d_dashboard.py")


def test_game_rules_and_coach_plans():
    if not (ROOT / "html_dashboard" / "game_reference.json").exists():
        pytest.skip("build the 3D dashboard first (it computes the coach's plans)")
    run_check("check_game.py")


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exception(page):
    code = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from dashboard.views import {page} as P
P.render()
"""
    at = AppTest.from_string(code, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
