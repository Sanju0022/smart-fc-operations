"""Write reports/EDA_REPORT.md and reports/eda_figures/*.png from the baseline database.

Usage:  python reports/make_eda_report.py
Every number and every finding sentence comes from fc_sim/eda.py (computed from data/fc_baseline.db).
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fc_sim import eda as E  # noqa: E402

FIG = ROOT / "reports" / "eda_figures"
OUT = ROOT / "reports" / "EDA_REPORT.md"
# validated light-mode palette (same as dashboard/ui.py TOKENS["light"])
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
SEQ = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
GOOD, CRIT = "#0ca30c", "#d03b3b"


def style():
    plt.rcParams.update({"figure.dpi": 130, "font.size": 9.5, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                         "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 11, "axes.titleweight": "bold",
                         "axes.titlecolor": INK, "figure.facecolor": "white", "axes.facecolor": "white", "legend.frameon": False})


def save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / f"{name}.png")
    plt.close(fig)
    return f"eda_figures/{name}.png"


def main():
    style()
    e = E.load()
    figs = {}

    # 1 heatmap of arrivals
    hm = E.hourly_heatmap(e)
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    im = ax.imshow(hm.T.values, aspect="auto", cmap=cmap)
    ax.set_yticks(range(7), hm.columns); ax.set_xticks(range(0, 24, 2), [f"{h:02d}" for h in range(0, 24, 2)])
    ax.grid(False); ax.set_xlabel("Hour of day"); ax.set_title("Average orders per hour, by weekday")
    ax.axvspan(-0.5, 5.5, color="none", ec=INK2, ls="--", lw=1); ax.axvspan(21.5, 23.5, color="none", ec=INK2, ls="--", lw=1)
    ax.text(2.5, 6.35, "no shift on the floor", ha="center", fontsize=8, color=INK)
    fig.colorbar(im, ax=ax, label="orders / hour", shrink=0.85)
    figs["heatmap"] = save(fig, "01_arrivals_heatmap")

    # 2 daily demand and on-time
    dd = E.daily_demand(e)
    fig, axs = plt.subplots(2, 1, figsize=(8, 4.8), sharex=True)
    x = np.arange(len(dd))
    axs[0].bar(x, dd.orders, color=SERIES[0], width=0.7); axs[0].set_ylabel("orders"); axs[0].set_title("Daily orders (top) and on-time dispatch (bottom)")
    cols = [GOOD if v >= 0.98 else CRIT for v in dd.on_time_rate]
    axs[1].bar(x, dd.on_time_rate * 100, color=cols, width=0.7); axs[1].axhline(98, ls="--", color=INK2, lw=1)
    axs[1].set_ylim(max(0, dd.on_time_rate.min() * 100 - 4), 100.5); axs[1].set_ylabel("on-time %")
    axs[1].set_xticks(x, [f"{w}\n{d[8:]}" for w, d in zip(dd.weekday, dd.date)], fontsize=7)
    axs[1].text(len(dd) - 0.5, 98.2, "98% target", ha="right", fontsize=8, color=INK2)
    figs["daily"] = save(fig, "02_daily_demand_service")

    # 3 order profile
    op = E.order_profile(e)
    fig, axs = plt.subplots(1, 3, figsize=(9, 3))
    axs[0].bar(op["units"].index, op["units"].values, color=SERIES[0]); axs[0].set_title("Units per order"); axs[0].set_xlabel("units")
    axs[1].bar(op["lines"].index, op["lines"].values, color=SERIES[0]); axs[1].set_title("Lines (SKUs) per order"); axs[1].set_xlabel("lines")
    axs[2].hist(np.log10(op["weight"].clip(lower=0.01)), bins=40, color=SERIES[0]); axs[2].set_title("Order weight"); axs[2].set_xlabel("kg (log10 scale)")
    axs[2].set_xticks([-1, 0, 1, 2], ["0.1", "1", "10", "100"])
    figs["profile"] = save(fig, "03_order_profile")

    # 4 box plots of touch and wait times
    smp = E.sample_tasks(e)
    order = [s for s in E.STAGES if s in set(smp.stage)]
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.6))
    axs[0].boxplot([smp[smp.stage == s].duration_min for s in order], tick_labels=[E.STAGE_LABEL[s] for s in order], showfliers=False,
                   patch_artist=True, boxprops=dict(facecolor=SEQ[1], edgecolor=INK2), medianprops=dict(color=INK))
    axs[0].set_title("Processing (touch) time per task"); axs[0].set_ylabel("minutes")
    axs[1].boxplot([smp[smp.stage == s].wait_min + 0.01 for s in order], tick_labels=[E.STAGE_LABEL[s] for s in order], showfliers=False,
                   patch_artist=True, boxprops=dict(facecolor=SEQ[1], edgecolor=INK2), medianprops=dict(color=INK))
    axs[1].set_yscale("log"); axs[1].set_title("Waiting time before the task (log scale)"); axs[1].set_ylabel("minutes")
    figs["stage_box"] = save(fig, "04_stage_times_boxplots")

    # 5 queue by hour of day
    hb = E.backlog_by_hour_of_day(e)
    fig, ax = plt.subplots(figsize=(8, 3.4))
    for i, (c, lab) in enumerate([("pick_queue", "Waiting to pick"), ("staged_orders", "In truck lanes"), ("pack_queue", "Waiting to pack")]):
        ax.plot(hb.hour, hb[c], lw=2, color=SERIES[i], label=lab)
        ax.text(23.3, hb[c].iloc[-1], lab, color=INK2, fontsize=8, va="center")
    ax.set_xlim(0, 26.5); ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("Hour of day"); ax.set_ylabel("orders (average)")
    ax.set_title("Average queue by hour of day")
    figs["queue_by_hour"] = save(fig, "05_queue_by_hour")

    # 6 backlog vs on-time scatter
    db = E.daily_backlog(e)
    fig, ax = plt.subplots(figsize=(5.8, 3.8))
    ax.scatter(db.open_at_0600, db.on_time_rate * 100, s=46, color=SERIES[0], edgecolor="white", lw=1.5, zorder=3)
    for r in db.itertuples():
        if r.on_time_rate < 0.95:
            ax.annotate(pd.Timestamp(r.date).strftime("%a %d"), (r.open_at_0600, r.on_time_rate * 100), xytext=(5, 2), textcoords="offset points", fontsize=7.5, color=INK2)
    ax.axhline(98, ls="--", color=INK2, lw=1)
    ax.set_xlabel("Open orders at 06:00"); ax.set_ylabel("On-time % (orders placed that day)"); ax.set_title("Morning backlog vs that day's service")
    figs["scatter_backlog"] = save(fig, "06_backlog_vs_ontime")

    # 7 cycle time
    cy = E.cycle_time(e)
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.3))
    axs[0].hist(e.orders.click_to_ship_h.dropna(), bins=60, color=SERIES[0])
    for q, lab in [(cy["p50"], "P50"), (cy["p90"], "P90")]:
        axs[0].axvline(q, color=INK2, ls="--", lw=1); axs[0].text(q, axs[0].get_ylim()[1] * 0.92, f" {lab} {q:.1f} h", fontsize=8, color=INK2)
    axs[0].set_xlabel("hours"); axs[0].set_title("Click-to-ship time")
    bh = cy["by_hour"]
    axs[1].bar(bh.hour, bh.avg_click_to_ship_h, color=SERIES[0]); axs[1].set_xlabel("Hour the order was placed"); axs[1].set_ylabel("avg hours")
    axs[1].set_title("Click-to-ship by order hour")
    figs["cycle_hist"] = save(fig, "07_cycle_time")

    # 8 utilisation histograms
    wu = E.worker_utilisation(e)
    roles = [r for r in E.STAGES if r in set(wu.role)]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.boxplot([wu[wu.role == r].utilization * 100 for r in roles], tick_labels=[E.STAGE_LABEL[r] for r in roles], patch_artist=True,
               boxprops=dict(facecolor=SEQ[1], edgecolor=INK2), medianprops=dict(color=INK), flierprops=dict(markersize=3, markeredgecolor=MUTED))
    ax.axhspan(75, 90, color=GOOD, alpha=0.08); ax.text(0.55, 82, "healthy 75–90%", fontsize=8, color=INK2)
    ax.set_ylabel("utilisation % per worker-shift"); ax.set_title("How busy each worker-shift was, by station")
    figs["util_hist"] = save(fig, "08_worker_utilisation")

    # 9 quality
    qs = E.quality_by_size(e)
    fig, ax = plt.subplots(figsize=(5.8, 3.2))
    w = 0.38; x = np.arange(len(qs))
    ax.bar(x - w / 2, qs.pick_error_rate * 100, w, color=SERIES[0], label="Pick error")
    ax.bar(x + w / 2, qs.pack_defect_rate * 100, w, color=SERIES[1], label="Pack defect")
    ax.set_xticks(x, qs["size"]); ax.set_xlabel("Units in the order"); ax.set_ylabel("% of orders"); ax.legend(); ax.set_title("Error rates by order size")
    figs["quality"] = save(fig, "09_quality_by_size")

    # 10 correlation
    corr = E.daily_correlation(e)
    from matplotlib.colors import LinearSegmentedColormap as LSC
    div = LSC.from_list("div", ["#2a78d6", "#f0efec", "#eb6834"])
    fig, ax = plt.subplots(figsize=(6.6, 5))
    im = ax.imshow(corr.values, cmap=div, vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)), corr.columns, rotation=35, ha="right"); ax.set_yticks(range(len(corr)), corr.index); ax.grid(False)
    for i in range(len(corr)):
        for j in range(len(corr)):
            ax.text(j, i, f"{corr.values[i, j]:+.2f}", ha="center", va="center", fontsize=8, color=INK)
    ax.set_title("Daily correlations (Spearman, 21 days)"); fig.colorbar(im, ax=ax, shrink=0.8)
    figs["corr"] = save(fig, "10_correlation")

    # 11 priority
    pr = e.orders.groupby("order_priority").on_time.mean()
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    ax.barh(pr.index, pr.values * 100, color=[GOOD if v >= 0.98 else CRIT for v in pr.values], height=0.5)
    for i, v in enumerate(pr.values):
        ax.text(v * 100 - 0.3, i, f"{v:.2%}", va="center", ha="right", color="white", fontsize=9, fontweight="bold")
    ax.set_xlim(max(0, pr.min() * 100 - 5), 100); ax.set_title("On-time by order priority"); ax.set_xlabel("%")
    figs["priority"] = save(fig, "11_priority")

    # ------------------------------------------------------------------ markdown
    sz = E.size_summary(e); st = E.stage_stats(e); prof = E.data_profile(e); F = E.findings(e)
    L = ["# Smart FC — Exploratory Data Analysis (EDA) report", "",
         "> **All data is simulated** (synthetic orders from the Smart FC discrete-event model, seed 42). It is not data from any real company. "
         "Generated by `reports/make_eda_report.py` from `data/fc_baseline.db`; every number below is computed, none typed in.", "",
         "## 1. What was analysed", "",
         f"| Item | Value |", "|---|---|",
         f"| Measured window | {sz['from']} → {sz['to']} ({sz['days']} days, 3 weeks) |",
         f"| Orders / order lines / units | {sz['orders']:,} / {sz['order_lines']:,} / {sz['units']:,} |",
         f"| Worker tasks (incl. rework) | {sz['tasks']:,} |", f"| Worker-shifts | {sz['worker_shifts']:,} |", f"| Inbound cartons | {sz['cartons']:,} |", "",
         "**Missing values** (measured window; everything else is complete):", "", "| Table | Column | Missing | Why |", "|---|---|---|---|"]
    if prof.empty:
        L.append("| — | — | 0 | no missing values |")
    for r in prof.itertuples():
        L.append(f"| {r.table} | {r.column} | {r.missing:,} ({r.missing_pct:.2%}) | {E.MISSING_REASON.get(r.column, 'see data dictionary')} |")
    L += ["", "## 2. Station processing and waiting times", "",
          "| Station | Tasks | Touch mean | Touch P50 / P90 / P99 | Touch CV | Wait mean | Wait P50 / P90 / P99 | Share of time waiting |",
          "|---|---|---|---|---|---|---|---|"]
    for r in st.itertuples():
        L.append(f"| {E.STAGE_LABEL[r.stage]} | {r.tasks:,} | {r.touch_mean:.2f} min | {r.touch_p50:.2f} / {r.touch_p90:.2f} / {r.touch_p99:.2f} | {r.touch_cv:.2f} | "
                 f"{r.wait_mean:.1f} min | {r.wait_p50:.1f} / {r.wait_p90:.1f} / {r.wait_p99:.1f} | {r.wait_share:.0%} |")
    L += ["", "Touch times follow the assumed lognormal distributions (docs/ASSUMPTIONS.md); the CV column confirms the variability the model was given. "
          "Waiting times are an *output* of the simulation and are where the stations differ.", "",
          f"![Stage times]({figs['stage_box']})", "", "## 3. Charts", "",
          f"![Arrivals heatmap]({figs['heatmap']})", "", f"![Daily demand and service]({figs['daily']})", "", f"![Order profile]({figs['profile']})", "",
          f"![Queue by hour]({figs['queue_by_hour']})", "", f"![Backlog vs on-time]({figs['scatter_backlog']})", "", f"![Cycle time]({figs['cycle_hist']})", "",
          f"![Worker utilisation]({figs['util_hist']})", "", f"![Quality]({figs['quality']})", "", f"![Correlation]({figs['corr']})", "", f"![Priority]({figs['priority']})", "",
          "## 4. Findings", "", "Each finding: what the data shows → the operational issue → the process affected → possible contributing factors → what could be investigated. "
          "Correlations are descriptive; they are not proof of cause.", ""]
    for f in F:
        L += [f"### {f['id']}. {f['title']}", "", f"- **What the data shows:** {f['data']}", f"- **Operational issue:** {f['issue']}",
              f"- **Process affected:** {f['process']}", f"- **Possible contributing factors:** {f['factors']}", f"- **What to investigate:** {f['action']}", ""]
    L += ["## 5. Limits of this EDA", "",
          "- The data is synthetic: patterns in quality and processing times are the model's assumptions coming back out, not discoveries about a real FC.",
          "- 21 days is a small sample for daily correlations; a few busy days drive them.",
          "- Waiting-time and backlog patterns *are* genuine outputs of the simulation (they depend on how the parts interact) and are what the scenarios and optimiser act on.", ""]
    OUT.write_text("\n".join(L), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} and {len(figs)} figures in {FIG.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
