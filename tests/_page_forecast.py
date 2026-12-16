"""Helper for tests/check_phase4.py: renders only the Forecast & staffing page (used by Streamlit AppTest)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import ui  # noqa: E402
from dashboard.views import forecast  # noqa: E402

ui.inject_css()
forecast.render()
