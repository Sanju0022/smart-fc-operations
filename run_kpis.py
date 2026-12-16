"""Run all KPI SQL queries and save each result as a CSV in reports/kpi_csv/.

Usage:  python run_kpis.py                       (uses data/fc_baseline.db)
        python run_kpis.py --db data/other.db --out reports/other_csv
"""
import argparse

from fc_sim.kpis import export_csv, run_all_kpis


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/fc_baseline.db")
    ap.add_argument("--out", default="reports/kpi_csv")
    args = ap.parse_args()
    kpis = run_all_kpis(args.db)
    out = export_csv(kpis, args.out)
    print(f"Saved {len(kpis)} KPI tables to {out}/")
    print(kpis["kpi_summary"].T.rename(columns={0: "value"}).to_string())


if __name__ == "__main__":
    main()
