"""
Smart FC — simulation configuration.

Every number here is an ASSUMPTION for a simulated fulfillment center.
None of it is real Amazon (or any company's) data. Each value is documented
in docs/ASSUMPTIONS.md. Scenarios in Phase 3 will change these values and
compare results against this baseline.
"""
from dataclasses import dataclass, field, asdict
import json
from pathlib import Path


@dataclass(frozen=True)
class Shift:
    name: str
    start_min: int  # minutes after midnight
    end_min: int    # may be > 1440 for a shift that ends after midnight (e.g. 22:00-06:00 = 1320-1800)


_PROFILE = Path(__file__).resolve().parents[1] / "data" / "reference" / "olist_demand_profile.json"


def _olist():
    """Order-arrival SHAPE from the public Olist e-commerce orders (tools/olist_demand_profile.py).
    Volumes stay synthetic (base_orders_per_day)."""
    return json.loads(_PROFILE.read_text(encoding="utf-8"))


def _hourly_weights():
    # Relative order intake by hour of day (00:00 ... 23:00): share of Olist purchases per hour x 24 (mean 1.0)
    return tuple(_olist()["hourly_weights"])


def _weekday_multiplier():
    # Python weekday(): 0 = Monday ... 6 = Sunday; Olist average purchases per weekday / overall daily average
    return {int(k): float(v) for k, v in _olist()["weekday_multiplier"].items()}


def _headcount():
    # Workers per role per shift (A = 06:00-14:00, B = 14:00-22:00)
    return {
        "pick":    {"A": 12, "B": 11},
        "pack":    {"A": 6,  "B": 6},
        "sort":    {"A": 2,  "B": 2},
        "stage":   {"A": 2,  "B": 2},   # dispatch associates: move sorted packages into the truck lane (staging)
        "receive": {"A": 3,  "B": 3},
        "stow":    {"A": 4,  "B": 4},
    }


@dataclass
class FCConfig:
    # ---- run control -------------------------------------------------------
    seed: int = 42
    start_date: str = "2026-10-18"      # Sunday = warm-up day (excluded from KPIs)
    warmup_days: int = 1
    measure_days: int = 21              # KPI window: 2026-10-19 (Mon) to 2026-11-08 (Sun), 3 weeks
    drain_days: int = 2                 # no new orders/trucks; lets work in progress finish

    # ---- outbound demand ---------------------------------------------------
    base_orders_per_day: float = 3050.0    # synthetic volume (calibrated so picking is the bottleneck, as before)
    hourly_weights: tuple = field(default_factory=_hourly_weights)
    weekday_multiplier: dict = field(default_factory=_weekday_multiplier)
    units_geometric_p: float = 0.55     # units per order ~ Geometric(p): mean = 1/p ≈ 1.82
    max_units_per_order: int = 10

    # ---- order attributes (Phase 8) ----------------------------------------
    express_share: float = 0.15         # share of orders paid for express delivery
    express_lead_time_min: int = 90     # express: first truck >= order time + 1.5 h (standard: 2.5 h)
    release_interval_min: int = 15      # the WMS releases new orders to the floor in waves every 15 min (0 = at once)
    n_skus: int = 5000                  # catalogue size
    sku_popularity_s: float = 0.8       # SKU demand ~ 1 / rank^s (~6% of SKUs make half the demand)
    lines_extra_p: float = 0.4          # each unit after the first starts a new order line with this probability
    sku_weight_kg_mean: float = 1.1     # item weight per SKU: lognormal mean / CV
    sku_weight_cv: float = 1.0
    # storage layout (matches the 3D warehouse): aisles 1-8, pick faces left/right, 12 bays, 4 levels
    n_aisles: int = 8
    n_bays: int = 12
    n_levels: int = 4
    zone_of_aisle: tuple = ("A", "A", "B", "B", "C", "C", "D", "D")

    # ---- carrier cut-offs and promise rule ---------------------------------
    cutoffs_min: tuple = (600, 840, 1080, 1290)  # 10:00, 14:00, 18:00, 21:30 carrier trucks
    min_lead_time_min: int = 150            # promised truck = first cut-off >= order time + 2.5 h
    task_priority: str = "cutoff"           # "cutoff" (earliest promise first, express first on ties) or "fifo"

    # ---- labour ------------------------------------------------------------
    shifts: tuple = (Shift("A", 360, 840), Shift("B", 840, 1320))
    headcount: dict = field(default_factory=_headcount)
    hourly_rate_aed: float = 30.0           # illustrative loaded labour cost per worker-hour
    headcount_by_day: dict | None = None    # optional {role: {shift: [workers on sim day 0, 1, ...]}} — overrides headcount
    day_multiplier: tuple | None = None     # optional extra demand factor per sim day (forecast weeks, promotions)

    # ---- outbound process times (minutes; lognormal with mean and CV) ------
    pick_base_min: float = 2.0
    pick_per_unit_min: float = 0.4
    pick_cv: float = 0.35
    pack_base_min: float = 1.0
    pack_per_unit_min: float = 0.15
    pack_cv: float = 0.30
    sort_mean_min: float = 0.30
    sort_cv: float = 0.25
    stage_mean_min: float = 0.35        # staging: scan the package, carry it to its truck lane, place it on the pallet
    stage_cv: float = 0.30

    # ---- outbound quality --------------------------------------------------
    pick_error_rate: float = 0.010      # wrong item picked (experienced picker), caught at pack -> re-pick
    pick_error_check_min: float = 0.5   # pack-station time to find and reject the error
    pack_defect_rate: float = 0.005     # bad pack caught at pack QC -> repack

    # ---- safety: breaks (UAE Federal Decree-Law No. 33 of 2021, Art. 17-18) ----
    # no more than 5 consecutive working hours; breaks of at least 1 hour in total per day, not counted as working time.
    # Policy: two 30-min breaks, at 2.5 h and 5 h into the shift (longest stretch 2.5-3 h). Teams take them in waves
    # (worker k is in wave k % break_waves, each wave 30 min later) so a station never empties. A task in hand is
    # finished before the break starts. Breaks are paid by this (fictional) employer, so a shift still costs 8 h.
    break_plan: tuple = ((150, 30), (300, 30))   # (minutes after shift start, minutes long); () = no breaks
    break_waves: int = 2
    break_wave_offset_min: int = 30
    max_continuous_work_min: int = 300           # legal limit used by the compliance KPI

    # ---- people: absence and new hires --------------------------------------
    # absence: each rostered worker-day is a no-show with this probability (BLS CPS 2025, table 47:
    # absence rate of full-time transportation & material moving workers = 3.4%). Absent days are paid (sick leave).
    absence_rate: float = 0.034
    # new hires (illustrative learning curve): a share of positions is filled by people in their first weeks.
    # Their task times are x speed_mult = 1 + (new_hire_start_mult - 1) * exp(-hours_on_floor / learning_tau_h),
    # and their pick-error rate is multiplied the same way by new_hire_error_mult. Updated once per day worked.
    # Steady staff turnover: a new-hire position is always held by someone in their first new_hire_cycle_h hours on the floor
    # (when that person has learned, they move on and a new person starts), and on day 0 the holder already has
    # U(0, new_hire_start_hours_max) hours, so the slowdown is the same in every week. A peak-hiring scenario sets
    # new_hire_start_hours_max = 0 and new_hire_cycle_h = 0 (everybody starts the same day and nobody is replaced).
    new_hire_share: float = 0.10
    new_hire_start_hours_max: float = 70.0
    new_hire_cycle_h: float = 70.0
    new_hire_start_mult: float = 1.5
    new_hire_error_mult: float = 2.0
    learning_tau_h: float = 30.0

    # ---- equipment: sorter jams ----------------------------------------------
    # the sorter runs 06:00-22:00; jams arrive at random (exponential time between jams, counted in running time)
    # and take a lognormal time to clear. During a jam no sort task can start; work already inducted finishes.
    sorter_hours: tuple = (360, 1320)
    sorter_mtbf_h: float = 8.0                   # mean running hours between jams (~2 jams a day)
    sorter_mttr_min: float = 12.0                # mean minutes to clear a jam
    sorter_mttr_cv: float = 0.6
    extra_cost_aed_per_day: float = 0.0          # non-labour cost of a scenario (e.g. preventive maintenance)

    # ---- inbound -----------------------------------------------------------
    inbound_trucks_per_day: int = 7       # (8 before Phase 11; scaled down with the outbound volume so stowing keeps ~15% slack after breaks)
    inbound_window_min: tuple = (360, 1080)   # scheduled arrivals spread 06:00-18:00
    truck_lateness_sd_min: float = 30.0
    cartons_per_truck: tuple = (120, 200)     # uniform integer range
    dock_doors: int = 3
    unload_min_per_carton: float = 0.25
    unload_cv: float = 0.20
    receive_mean_min: float = 1.5
    receive_cv: float = 0.30
    damage_rate: float = 0.02                 # damaged cartons set aside at receive
    stow_mean_min: float = 2.5
    stow_cv: float = 0.35

    # ------------------------------------------------------------------------
    @property
    def total_days(self) -> int:
        return self.warmup_days + self.measure_days + self.drain_days

    @property
    def arrival_days(self) -> int:
        """Days on which orders and inbound trucks arrive (warm-up + measured)."""
        return self.warmup_days + self.measure_days

    def to_json(self) -> str:
        d = asdict(self)
        d["weekday_multiplier"] = {str(k): v for k, v in self.weekday_multiplier.items()}
        return json.dumps(d, indent=2)
