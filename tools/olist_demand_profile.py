"""Derive the order-arrival SHAPE (hour of day, day of week) from the public Olist e-commerce orders file.

Only the shape is taken from real data; order VOLUMES in the simulation stay synthetic.

Source : Brazilian E-Commerce Public Dataset by Olist, file olist_orders_dataset.csv
         https://github.com/olist/work-at-olist-data/tree/master/datasets  (MIT licence, (c) 2019 Olist)
         same data on Kaggle: https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce (CC BY-NC-SA 4.0)
Usage  : python -I tools/olist_demand_profile.py /path/to/olist_orders_dataset.csv
Output : data/reference/olist_demand_profile.json  (24 hourly weights + 7 weekday multipliers + provenance)

The raw file is NOT shipped with this project (17 MB); the 31 numbers it produces are.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "reference" / "olist_demand_profile.json"
WINDOW = ("2017-01-01", "2018-08-31")              # full months only: 2016 and Sep-Oct 2018 are sparse in the file
PROMO_DAYS = ("2017-11-23", "2017-11-27")          # Black Friday 2017 spike: excluded so one promotion does not shape a normal week
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def profile(csv_path: Path) -> dict:
    raw = csv_path.read_bytes()
    df = pd.read_csv(csv_path, usecols=["order_id", "order_status", "order_purchase_timestamp"],
                     parse_dates=["order_purchase_timestamp"])
    n_file = len(df)
    ts = df["order_purchase_timestamp"]
    keep = (ts >= WINDOW[0]) & (ts < pd.Timestamp(WINDOW[1]) + pd.Timedelta(days=1))
    promo = (ts >= PROMO_DAYS[0]) & (ts < pd.Timestamp(PROMO_DAYS[1]) + pd.Timedelta(days=1))
    ts = ts[keep & ~promo]
    # hour of day: share of all purchases (local Brazilian time as recorded in the file)
    hour_share = ts.dt.hour.value_counts(normalize=True).reindex(range(24), fill_value=0.0)
    # day of week: average purchases per calendar date of that weekday, normalised to mean 1
    per_date = ts.dt.normalize().value_counts()
    all_dates = pd.date_range(WINDOW[0], WINDOW[1], freq="D")
    all_dates = all_dates[(all_dates < PROMO_DAYS[0]) | (all_dates > PROMO_DAYS[1])]
    per_date = per_date.reindex(all_dates, fill_value=0)
    wd_mean = per_date.groupby(per_date.index.weekday).mean()
    wd_mult = wd_mean / wd_mean.mean()
    # growth over the window would bias weekdays only if dates were unbalanced; each weekday appears 86-87 times here
    return {
        "source": "Brazilian E-Commerce Public Dataset by Olist - olist_orders_dataset.csv",
        "source_url": "https://github.com/olist/work-at-olist-data/tree/master/datasets",
        "source_licence": "MIT (c) 2019 Olist (GitHub copy); the Kaggle copy is CC BY-NC-SA 4.0",
        "file_sha256": hashlib.sha256(raw).hexdigest(),
        "rows_in_file": int(n_file),
        "rows_used": int(len(ts)),
        "window": list(WINDOW),
        "excluded_promotion_days": list(PROMO_DAYS),
        "timestamp_column": "order_purchase_timestamp (Brazil local time)",
        "hourly_weights": [round(float(x) * 24, 4) for x in hour_share.values],      # mean 1.0 per hour
        "hourly_share": [round(float(x), 5) for x in hour_share.values],
        "weekday_multiplier": {str(i): round(float(wd_mult.loc[i]), 4) for i in range(7)},   # 0 = Monday (Python weekday())
        "weekday_names": WEEKDAYS,
        "note": "Shape only. Volumes in the simulation are synthetic. Brazilian shopping hours are used as a proxy "
                "for a UAE fulfilment centre's order intake - an assumption, documented in docs/ASSUMPTIONS.md.",
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    p = profile(Path(sys.argv[1]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(p, indent=2), encoding="utf-8")
    print(f"rows used {p['rows_used']:,} of {p['rows_in_file']:,}")
    print("hourly share :", " ".join(f"{h:02d}:{s:.3f}" for h, s in enumerate(p["hourly_share"])))
    print("weekday mult :", {WEEKDAYS[int(k)][:3]: v for k, v in p["weekday_multiplier"].items()})
    print(f"wrote {OUT.relative_to(ROOT)}")
