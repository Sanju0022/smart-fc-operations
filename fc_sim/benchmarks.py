"""
Industry reference values ("current standards") used to judge the simulated FC.

Source: WERC (Warehousing Education and Research Council) DC Measures reports, as summarised in public
white papers / infographics. "Best-in-class" in WERC = the top 20% of survey respondents. WERC respondents are
mostly distribution centres and 3PL warehouses (largely North America), not only e-commerce fulfillment centres,
so every comparison here is a reference point, not a like-for-like target. Definitions also differ in places
(noted per metric). Nothing here is data from any specific company.

Each entry: our metric (how it is computed from the simulation), the benchmark value, direction, year, source.
"""
from __future__ import annotations

SOURCES = {
    "werc2026": {"title": "Yale Materials Handling — Improving DC metrics (WERC 2026 DC Measures update)",
                 "url": "https://www.yale.com/4a4034/globalassets/coms/yale/north-america/documents/white-papers/yal-1558_werc2026updates_improvingdcmetricswhitepaper.pdf"},
    "werc2025": {"title": "Yale — WERC 2025 DC metrics infographic (top 12 metrics, best-in-class)",
                 "url": "https://www.yale.com/globalassets/coms/yale/north-america/documents/white-papers/snack-drawer/YALE-1520_WERC-DC-Metrics-infographic.pdf"},
    "werc2025b": {"title": "Extensiv — 3PL fulfillment KPIs, formulas and benchmarks (citing the 2025 WERC DC Measures Report)",
                  "url": "https://www.extensiv.com/blog/3pl-fulfillment-kpis-formulas-benchmarks"},
    "werc2024": {"title": "Yale — WERC DC metrics infographic (2024 report values)",
                 "url": "https://www.yale.com/globalassets/coms/yale/north-america/documents/white-papers/snack-drawer/yale-1520_werc-dc-metrics-infographic_072924.pdf"},
    "werc2023": {"title": "Yale — Benchmarking and improving DC metrics (WERC 2023; defines best-in-class as top 20%)",
                 "url": "https://www.yale.com/globalassets/coms/yale/north-america/documents/white-papers/0000ybc0wp001_e_en-us_benchmarking-and-improving-dc-metrics.pdf"},
}

# value: the best-in-class threshold; higher=True means "at least", False means "less than"
BENCHMARKS = [
    {"id": "on_time", "metric": "On-time shipments", "plain": "Orders that leave on the truck they were promised to",
     "ours": "on_time_rate", "fmt": "pct", "value": 0.995, "higher": True, "year": 2026, "source": "werc2026",
     "note": "WERC: share of orders shipped on schedule. Ours: share of orders loaded on (or before) their promised carrier truck."},
    {"id": "pick_accuracy", "metric": "Order-picking accuracy", "plain": "Orders picked with no wrong item",
     "ours": "pick_accuracy", "fmt": "pct", "value": 0.997, "higher": True, "year": 2026, "source": "werc2026",
     "note": "Percent by order. Ours: orders whose first pick had no error (errors are caught at pack and re-picked)."},
    {"id": "dock_to_stock", "metric": "Dock-to-stock cycle time", "plain": "Hours from a supplier truck arriving to its goods being on the shelf",
     "ours": "avg_dock_to_stock_h", "fmt": "h", "value": 3.1, "higher": False, "year": 2026, "source": "werc2026",
     "note": "Ours: average hours from truck arrival to carton stowed (good cartons)."},
    {"id": "internal_cycle", "metric": "Internal order cycle time", "plain": "Hours from the customer clicking 'buy' to the order leaving the building",
     "ours": "avg_click_to_ship_h", "fmt": "h", "value": 3.36, "higher": False, "year": 2025, "source": "werc2025",
     "note": "Ours includes the wait in the lane for a scheduled truck (4 departures a day); see 'ready time' below for the part inside our control."},
    {"id": "ready_cycle", "metric": "Internal order cycle time — to 'ready to ship'", "plain": "Hours from click to the parcel sitting in its truck lane",
     "ours": "avg_click_to_ready_h", "fmt": "h", "value": 3.36, "higher": False, "year": 2025, "source": "werc2025",
     "note": "Same benchmark compared with the time until the order is staged (excludes waiting for the scheduled truck). Our own split, not a WERC metric."},
    {"id": "lines_per_hour", "metric": "Lines picked and shipped per person-hour", "plain": "Order lines handled per hour of outbound labour",
     "ours": "lines_per_outbound_hour", "fmt": "dec1", "value": 70.0, "higher": True, "year": 2025, "source": "werc2025b",
     "note": "Ours: order lines shipped ÷ paid hours of pick + pack + sort + stage. Best-in-class sites are often more automated than our manual model."},
    {"id": "receipts_damage_free", "metric": "Supplier receipts damage free", "plain": "Inbound goods that arrive undamaged",
     "ours": "carton_damage_free", "fmt": "pct", "value": 0.9907, "higher": True, "year": 2025, "source": "werc2025",
     "note": "WERC counts supplier ORDERS; ours counts CARTONS (2% damage is a model assumption), so this is only a rough comparison."},
]


def ours_values(kpi_summary_row, extra: dict) -> dict:
    s = kpi_summary_row
    v = {k: float(s[k]) for k in ("on_time_rate", "pick_accuracy", "avg_dock_to_stock_h", "avg_click_to_ship_h", "avg_click_to_ready_h")}
    v["carton_damage_free"] = 1 - float(s["carton_damage_rate"])
    v.update(extra)
    return v


def status(b: dict, x: float, near: float = 0.10) -> str:
    """good = meets best-in-class; warning = within 10% (relative gap); critical = further away."""
    if x != x:
        return "info"
    if b["higher"]:
        if x >= b["value"]:
            return "good"
        gap = (b["value"] - x) / (1 - b["value"]) if b["fmt"] == "pct" else (b["value"] - x) / b["value"]
        return "warning" if (gap <= 1.0 if b["fmt"] == "pct" else gap <= near) else "critical"
    if x < b["value"]:
        return "good"
    return "warning" if (x - b["value"]) / b["value"] <= near else "critical"
