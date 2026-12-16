"""Interactive / animated Plotly building blocks shared by pages: time-lapse, 3D landscape, 3D scenario space."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from dashboard import data, ui

QCOLS = [("pick_queue", "Pick"), ("pack_queue", "Pack"), ("sort_queue", "Sort"), ("stage_queue", "Stage"),
         ("staged_orders", "In truck lanes"), ("receive_queue", "Receive"), ("stow_queue", "Stow")]


def _play_controls(n_frames: int, labels: list[str], duration: int = 450):
    t = ui.tok()
    btn = dict(type="buttons", showactive=False, x=0, y=-0.18, xanchor="left", yanchor="top", direction="left",
               bgcolor=t["surface"], bordercolor=t["axis"], font=dict(color=t["ink"]),
               buttons=[dict(label="▶ Play", method="animate",
                             args=[None, dict(frame=dict(duration=duration, redraw=True), fromcurrent=True, transition=dict(duration=duration * 0.8, easing="cubic-in-out"))]),
                        dict(label="❚❚ Pause", method="animate", args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")])])
    slider = dict(active=0, x=0.16, len=0.84, y=-0.12, xanchor="left", pad=dict(t=30), currentvalue=dict(prefix="", font=dict(color=t["ink"])),
                  font=dict(color=t["muted"]), bgcolor=t["grid"], activebgcolor=t["series"][0], bordercolor=t["axis"],
                  steps=[dict(label=lab, method="animate", args=[[lab], dict(mode="immediate", frame=dict(duration=0, redraw=True), transition=dict(duration=200))])
                         for lab in labels])
    return [btn], [slider]


def day_timelapse(day: str, height: int = 430) -> go.Figure:
    """Queues at every station, hour by hour through one day, with Play / slider (frames = hours)."""
    t = ui.tok()
    hb = data.kpis()["hourly_backlog"]
    d = hb[hb.hour_ts.str.startswith(day)].reset_index(drop=True)
    names = [n for _, n in QCOLS]
    ymax = max(10, float(d[[c for c, _ in QCOLS]].max().max()) * 1.1)
    def bars(r):
        vals = [r[c] for c, _ in QCOLS]
        cols = [ui.STATUS["critical"] if v > 500 else ui.STATUS["warning"] if v > 100 else t["series"][0] for v in vals]
        return go.Bar(x=names, y=vals, marker_color=cols, marker_cornerradius=4, text=[f"{v:,}" for v in vals], textposition="outside",
                      textfont=dict(color=t["ink"]), hovertemplate="%{x}: %{y:,} waiting<extra></extra>")
    labels = [h[11:16] for h in d.hour_ts]
    fig = go.Figure(data=[bars(d.iloc[0])], frames=[go.Frame(data=[bars(r)], name=lab) for (_, r), lab in zip(d.iterrows(), labels)])
    menus, sliders = _play_controls(len(d), labels)
    fig.update_layout(updatemenus=menus, sliders=sliders)
    fig.update_yaxes(range=[0, ymax], title="waiting at the start of the hour")
    ui.plot_layout(fig, height=height, legend=False)
    fig.update_layout(margin=dict(l=10, r=10, t=20, b=110))
    return fig


def backlog_landscape(height: int = 520) -> go.Figure:
    """3D surface: day (x) × hour of day (y) × open orders (z). Drag to rotate."""
    t = ui.tok()
    hb = data.kpis()["hourly_backlog"].copy()
    hb["ts"] = pd.to_datetime(hb.hour_ts)
    hb["day"] = hb.ts.dt.strftime("%a %d %b"); hb["hour"] = hb.ts.dt.hour
    days = list(dict.fromkeys(hb.day))
    z = hb.pivot_table(index="hour", columns="day", values="open_orders")[days].to_numpy()
    seq = [[0, t["seq"][0]], [0.5, ui.STATUS["warning"]], [1, ui.STATUS["critical"]]]
    fig = go.Figure(go.Surface(z=z, x=list(range(len(days))), y=list(range(24)), colorscale=seq, showscale=True,
                               colorbar=dict(title=dict(text="open orders", font=dict(color=t["ink2"])), tickfont=dict(color=t["muted"])),
                               customdata=np.array([[d for d in days]] * 24),
                               hovertemplate="%{customdata} %{y:02d}:00<br>%{z:,.0f} open orders<extra></extra>",
                               contours=dict(z=dict(show=True, usecolormap=True, project=dict(z=True), width=1))))
    ax = dict(gridcolor=t["grid"], color=t["ink2"], backgroundcolor="rgba(0,0,0,0)", showbackground=False)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=10, b=0), paper_bgcolor="rgba(0,0,0,0)", font=dict(color=t["ink2"]),
                      scene=dict(xaxis=dict(title="day", tickvals=list(range(0, len(days), 3)), ticktext=[days[i][:6] for i in range(0, len(days), 3)], **ax),
                                 yaxis=dict(title="hour", tickvals=[0, 6, 12, 18, 23], **ax), zaxis=dict(title="open orders", **ax),
                                 camera=dict(eye=dict(x=1.6, y=-1.5, z=0.9)), aspectratio=dict(x=1.6, y=1, z=0.6)))
    return fig


def scenario_space(sc: pd.DataFrame, height: int = 560) -> go.Figure:
    """3D scatter of every scenario: extra cost × late orders × pick utilisation, colour = on-time."""
    t = ui.tok()
    sc = sc.copy()
    sc["is_demand"] = sc.question.isin(["Q5", "Q6"])
    fig = go.Figure()
    for flag, sym, name in [(False, "circle", "Today's demand"), (True, "diamond", "Higher demand")]:
        g = sc[sc.is_demand == flag]
        fig.add_scatter3d(x=g.delta_cost_aed, y=g.late_orders + 1, z=g.util_pick * 100, mode="markers+text", name=name, text=g.scenario,
                          textfont=dict(color=t["ink2"], size=10),
                          marker=dict(size=7, symbol=sym, color=g.on_time_rate * 100, cmin=0, cmax=100, line=dict(width=1, color=t["surface"]),
                                      colorscale=[[0, ui.STATUS["critical"]], [0.9, ui.STATUS["warning"]], [0.98, ui.STATUS["good"]], [1, ui.STATUS["good"]]],
                                      colorbar=dict(title=dict(text="on-time %", font=dict(color=t["ink2"])), tickfont=dict(color=t["muted"]), x=1.02) if not flag else None,
                                      showscale=not flag),
                          customdata=np.stack([g.name, g.on_time_rate * 100, g.change, g.late_orders], axis=1),
                          hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[2]}<br>on-time %{customdata[1]:.2f}%<br>"
                                        "extra AED %{x:,.0f}/wk · %{customdata[3]:,.0f} late/wk · pick %{z:.1f}% busy<extra></extra>")
    ax = dict(gridcolor=t["grid"], color=t["ink2"], showbackground=False)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=10, b=0), paper_bgcolor="rgba(0,0,0,0)", font=dict(color=t["ink2"]),
                      legend=dict(orientation="h", y=1.02, x=0, font=dict(color=t["ink2"])),
                      scene=dict(xaxis=dict(title="extra labour AED/week", **ax), yaxis=dict(title="late orders/week + 1 (log)", type="log", **ax),
                                 zaxis=dict(title="pick utilisation %", **ax), camera=dict(eye=dict(x=1.7, y=1.5, z=0.8))))
    return fig
