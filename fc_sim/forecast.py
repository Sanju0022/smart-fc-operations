"""
Smart FC — demand forecasting (Phase 6).

Data
  * Weeks -2 … 0 (Mon 19 Oct – Sun 8 Nov 2026) = the hourly orders actually placed in the 3-week baseline simulation.
  * Weeks -12 … -3 (from Mon 10 Aug) = simulated history from the same demand process, with
    a slow growth trend up to the baseline level, week-to-week noise and a promotion calendar
    (all documented assumptions). The baseline weeks have no promotions.
  * Week +1 (Mon 9 – Sun 15 Nov, includes the 11.11 sale) = what we forecast. Its "actual" demand is
    produced later by running the full FC simulation with the true (hidden) week factor.

Models compared on a rolling backtest (each of the last 4 weeks predicted from the weeks before it):
  1. Seasonal naive          — same hour last week
  2. 4-week seasonal average — mean of the same hour over the last 4 weeks
  3. Poisson regression      — weekday×hour effects + promotion type + trend (counts model)
  4. Gradient boosting       — hour, weekday, promotion type, trend, last week's value, 4-week mean
The model with the lowest average WAPE (weighted absolute % error) is chosen automatically.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import PoissonRegressor

from .config import FCConfig

ROOT = Path(__file__).resolve().parents[1]
WEEK0_MONDAY = dt.date(2026, 11, 2)

# Promotion calendar (assumption): type and true demand lift used to generate history / actual demand
PROMOS = {
    "2026-08-27": ("sale", 1.30), "2026-08-28": ("sale_tail", 1.10),        # back-to-school sale
    "2026-08-29": ("payday", 1.12), "2026-09-26": ("payday", 1.12),       # (no payday promo in the baseline weeks)
    "2026-10-08": ("sale", 1.30), "2026-10-09": ("sale_tail", 1.10),        # mid-season sale
    "2026-11-11": ("sale", 1.35), "2026-11-12": ("sale_tail", 1.10),        # 11.11 sale (next week)
}
PROMO_TYPES = ["none", "payday", "sale", "sale_tail"]


@dataclass
class HistoryAssumptions:
    weeks: int = 12
    growth_per_week: float = 0.004          # demand grows 0.4% a week
    week_noise_sd: float = 0.03             # week-to-week level noise (lognormal)
    seed: int = 2026
    next_week_noise: float = field(default=None)  # filled by make_history (true factor, hidden from models)


def _hour_means(cfg: FCConfig) -> np.ndarray:
    w = np.array(cfg.hourly_weights, float)
    return w / w.sum()


def promo_of(day: dt.date):
    return PROMOS.get(day.isoformat(), ("none", 1.0))


def actual_weeks(db: Path = ROOT / "data" / "fc_baseline.db") -> np.ndarray:
    """Hourly orders placed in the measured baseline weeks (oldest first; 168 values per week)."""
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    o = pd.read_sql("select created_min from orders where is_measured = 1", con)
    days = int(pd.read_sql("select json_extract(config_json, '$.measure_days') d from run_meta", con).d[0])
    h = ((o.created_min - 1440) // 60).astype(int)
    return np.bincount(h, minlength=days * 24)[:days * 24]


def actual_week0(db: Path = ROOT / "data" / "fc_baseline.db") -> np.ndarray:
    """Hourly orders in the last baseline week (Mon 2 – Sun 8 Nov)."""
    return actual_weeks(db)[-168:]


def make_history(a: HistoryAssumptions = HistoryAssumptions(), cfg: FCConfig = FCConfig()) -> tuple[pd.DataFrame, dict]:
    """Hourly order history: weeks -12 … 0 (the last baseline weeks are real simulation data)."""
    rng = np.random.default_rng(a.seed)
    hw = _hour_means(cfg)
    rows = []
    noise = np.exp(rng.normal(0, a.week_noise_sd, a.weeks + 1))
    truth = {}
    real = actual_weeks()
    n_real = len(real) // 168
    for wk in range(-a.weeks, 1 - n_real):
        # growth trend that reaches the baseline level in the first real week
        factor = (1 + a.growth_per_week) ** (wk + n_real - 1) * noise[wk + a.weeks]
        truth[wk] = factor
        monday = WEEK0_MONDAY + dt.timedelta(weeks=wk)
        for d in range(7):
            day = monday + dt.timedelta(days=d)
            ptype, lift = promo_of(day)
            mean_day = cfg.base_orders_per_day * cfg.weekday_multiplier[day.weekday()] * factor * lift
            counts = rng.poisson(mean_day * hw)
            for h in range(24):
                rows.append((wk, day, d, h, ptype, int(counts[h])))
    for j in range(n_real):
        wk = j - n_real + 1
        monday = WEEK0_MONDAY + dt.timedelta(weeks=wk)
        for d in range(7):
            day = monday + dt.timedelta(days=d)
            for h in range(24):
                rows.append((wk, day, d, h, promo_of(day)[0], int(real[j * 168 + d * 24 + h])))
        truth[wk] = 1.0
    truth[1] = (1 + a.growth_per_week) * noise[-1]          # true level of next week (hidden from models)
    df = pd.DataFrame(rows, columns=["week", "date", "weekday", "hour", "promo", "orders"])
    df["t"] = (df.week - df.week.min()) * 168 + df.weekday * 24 + df.hour
    return df.sort_values("t").reset_index(drop=True), truth


def future_frame(next_week: int = 1) -> pd.DataFrame:
    monday = WEEK0_MONDAY + dt.timedelta(weeks=next_week)
    rows = [(next_week, monday + dt.timedelta(days=d), d, h, promo_of(monday + dt.timedelta(days=d))[0])
            for d in range(7) for h in range(24)]
    return pd.DataFrame(rows, columns=["week", "date", "weekday", "hour", "promo"])


# ------------------------------------------------------------------ features + models
def _lags(train: pd.DataFrame, target: pd.DataFrame) -> pd.DataFrame:
    """Add last-week value and 4-week mean for the same weekday/hour (only uses weeks before the target week)."""
    piv = train.pivot_table(index=["weekday", "hour"], columns="week", values="orders")
    out = target.copy()
    wk = int(target.week.iloc[0])
    prev = [w for w in piv.columns if w < wk]
    out["lag_week"] = [piv.loc[(d, h), prev[-1]] for d, h in zip(out.weekday, out.hour)]
    out["mean_4w"] = [piv.loc[(d, h), prev[-4:]].mean() for d, h in zip(out.weekday, out.hour)]
    return out


def _with_lags(df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    weeks = sorted(df.week.unique())
    for w in weeks[4:]:
        parts.append(_lags(df[df.week < w], df[df.week == w]))
    return pd.concat(parts, ignore_index=True)


def _onehot_promo(df):
    return np.column_stack([(df.promo == p).astype(float) for p in PROMO_TYPES[1:]])


class SeasonalNaive:
    name = "Seasonal naive (last week)"
    def fit(self, hist): return self
    def predict(self, hist, fut): return _lags(hist, fut).lag_week.to_numpy(float)


class FourWeekMean:
    name = "4-week seasonal average"
    def fit(self, hist): return self
    def predict(self, hist, fut): return _lags(hist, fut).mean_4w.to_numpy(float)


class PoissonGLM:
    name = "Poisson regression"
    def _X(self, df):
        slot = (df.weekday * 24 + df.hour).to_numpy()
        S = np.zeros((len(df), 168)); S[np.arange(len(df)), slot] = 1
        return np.column_stack([S, _onehot_promo(df), df.week.to_numpy(float) / 10])
    def fit(self, hist):
        self.m = PoissonRegressor(alpha=1e-4, max_iter=3000).fit(self._X(hist), hist.orders); return self
    def predict(self, hist, fut): return self.m.predict(self._X(fut))


class GradientBoosting:
    name = "Gradient boosting"
    cols = ["hour", "weekday", "week", "lag_week", "mean_4w"]
    def _X(self, df): return np.column_stack([df[self.cols].to_numpy(float), _onehot_promo(df)])
    def fit(self, hist):
        tr = _with_lags(hist)
        self.m = HistGradientBoostingRegressor(loss="poisson", max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                               min_samples_leaf=10, random_state=0).fit(self._X(tr), tr.orders)
        return self
    def predict(self, hist, fut): return self.m.predict(self._X(_lags(hist, fut)))


MODELS = [SeasonalNaive, FourWeekMean, PoissonGLM, GradientBoosting]


def metrics(y, p) -> dict:
    y, p = np.asarray(y, float), np.asarray(p, float)
    return {"wape": float(np.abs(y - p).sum() / y.sum()), "mae": float(np.abs(y - p).mean()),
            "bias": float((p.sum() - y.sum()) / y.sum()),
            "daily_wape": float(np.abs(y.reshape(-1, 24).sum(1) - p.reshape(-1, 24).sum(1)).sum() / y.sum())}


def backtest(df: pd.DataFrame, test_weeks=(-3, -2, -1, 0)) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, preds = [], []
    for w in test_weeks:
        hist, fut = df[df.week < w], df[df.week == w].reset_index(drop=True)
        for M in MODELS:
            m = M().fit(hist)
            p = np.clip(m.predict(hist, fut.drop(columns="orders")), 0, None)
            rows.append({"model": M.name, "test_week": w, **metrics(fut.orders, p)})
            preds.append(pd.DataFrame({"model": M.name, "week": w, "weekday": fut.weekday, "hour": fut.hour,
                                       "date": fut.date, "actual": fut.orders, "forecast": p}))
    return pd.DataFrame(rows), pd.concat(preds, ignore_index=True)


def forecast_next_week(df: pd.DataFrame, best: str, bt_preds: pd.DataFrame, coverage: float = 0.9) -> pd.DataFrame:
    """Point forecast for week +1 with the chosen model, plus an upper band from backtest errors
    (90th percentile of actual/forecast on daily totals — a simple conformal band)."""
    M = next(M for M in MODELS if M.name == best)
    fut = future_frame(1)
    p = np.clip(M().fit(df).predict(df, fut), 0, None)
    b = bt_preds[bt_preds.model == best].groupby(["week", "weekday"])[["actual", "forecast"]].sum()
    ratio = (b.actual / b.forecast).to_numpy()
    up = float(np.quantile(ratio, coverage)); lo = float(np.quantile(ratio, 1 - coverage))
    fut["forecast"] = p
    fut["upper"] = p * max(1.0, up)
    fut["lower"] = p * min(1.0, lo)
    fut.attrs.update(upper_ratio=up, lower_ratio=lo, coverage=coverage)
    return fut


def next_week_day_multipliers(truth_factor: float) -> tuple:
    """True demand multipliers for the next-week simulation (sim day 0 = Sun 8 Nov warm-up)."""
    days = [WEEK0_MONDAY + dt.timedelta(days=6)] + [WEEK0_MONDAY + dt.timedelta(days=7 + d) for d in range(7)]
    mult = [1.0] + [truth_factor * promo_of(d)[1] for d in days[1:]]
    return tuple(mult + [1.0, 1.0])
