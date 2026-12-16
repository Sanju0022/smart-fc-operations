"""Shared look-and-feel: theme tokens, CSS, KPI cards, notes, badges, Plotly layout."""
from __future__ import annotations

import html
import json

import streamlit as st

# Palette: validated reference palette (dataviz skill). Status colours are reserved.
TOKENS = {
    "light": {
        "surface": "#fcfcfb", "page": "#f9f9f7", "ink": "#0b0b0b", "ink2": "#52514e", "muted": "#898781",
        "grid": "#e1e0d9", "axis": "#c3c2b7", "border": "rgba(11,11,11,0.10)",
        "series": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
        "seq": ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"],
        "glow": "rgba(42,120,214,0.10)",
    },
    "dark": {
        "surface": "#1a1a19", "page": "#0d0d0d", "ink": "#f0efec", "ink2": "#c3c2b7", "muted": "#898781",
        "grid": "#2c2c2a", "axis": "#383835", "border": "rgba(255,255,255,0.10)",
        "series": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"],
        "seq": ["#184f95", "#1c5cab", "#256abf", "#2a78d6", "#3987e5", "#6da7ec", "#9ec5f4"],
        "glow": "rgba(57,135,229,0.16)",
    },
}
STATUS = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#d03b3b"}
STATUS_ICON = {"good": "✔", "warning": "▲", "serious": "◆", "critical": "✖"}


def mode() -> str:
    try:
        t = st.context.theme.type
    except Exception:  # noqa: BLE001
        t = None
    return t if t in ("light", "dark") else "dark"


def tok() -> dict:
    return TOKENS[mode()]


def motion_on() -> bool:
    return bool(st.session_state.get("motion", True))


def inject_css():
    t = tok()
    anim = "" if motion_on() else "*{animation:none!important;transition:none!important}"
    st.html(f"""
<style>
:root {{ --fc-surface:{t['surface']}; --fc-ink:{t['ink']}; --fc-ink2:{t['ink2']}; --fc-muted:{t['muted']};
        --fc-border:{t['border']}; --fc-accent:{t['series'][0]}; --fc-glow:{t['glow']}; }}
.block-container {{ padding-top: 1.6rem; max-width: 1400px; }}
h1, h2, h3 {{ letter-spacing: -0.01em; }}
.fc-hero {{ border:1px solid var(--fc-border); border-radius:14px; padding:18px 20px 14px;
           background: radial-gradient(1200px 200px at 0% 0%, var(--fc-glow), transparent 60%), var(--fc-surface);
           margin-bottom: 10px; animation: fcUp .5s ease both; }}
.fc-hero h1 {{ font-size: clamp(1.35rem, 2.6vw, 2rem); margin: 0 0 4px 0; padding:0; }}
.fc-hero p {{ color: var(--fc-ink2); margin: 0; font-size: .95rem; }}
.fc-badges {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }}
.fc-badge {{ font-size:.72rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; padding:3px 8px;
            border-radius:999px; border:1px solid var(--fc-border); color:var(--fc-ink2); white-space:nowrap; }}
.fc-badge.sim {{ border-color: {STATUS['warning']}; }}
.fc-badge.calc {{ border-color: var(--fc-accent); }}
.fc-note {{ border-left:3px solid var(--fc-accent); background: var(--fc-surface); border-radius: 8px;
           padding:10px 14px; margin: 4px 0 18px 0; color: var(--fc-ink2); font-size:.92rem; line-height:1.45; }}
.fc-note b {{ color: var(--fc-ink); }}
.fc-alert {{ display:flex; gap:10px; align-items:flex-start; padding:8px 10px; border-radius:8px;
            border:1px solid var(--fc-border); margin-bottom:6px; background: var(--fc-surface); font-size:.86rem; }}
.fc-alert .i {{ font-weight:700; width:1.1em; text-align:center; }}
.fc-alert .d {{ color: var(--fc-ink2); font-size:.8rem; }}
@keyframes fcUp {{ from {{ opacity:0; transform: translateY(6px); }} to {{ opacity:1; transform:none; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ animation:none!important; transition:none!important; }} }}
{anim}
</style>""")


def hero(title: str, subtitle: str, badges: list[tuple[str, str]] | None = None):
    b = "".join(f'<span class="fc-badge {cls}">{html.escape(txt)}</span>' for txt, cls in (badges or []))
    st.html(f'<div class="fc-hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p>'
            f'<div class="fc-badges">{b}</div></div>')


def note(text_html: str, title: str = "What this tells you"):
    st.html(f'<div class="fc-note"><b>{html.escape(title)}:</b> {text_html}</div>')


def status_of(value: float, target: float, higher_is_better: bool = True, near: float = 0.002) -> str:
    if higher_is_better:
        return "good" if value >= target else ("warning" if value >= target - near else "critical")
    return "good" if value <= target else ("warning" if value <= target + near else "critical")


def kpi_cards(cards: list[dict], key: str):
    """Count-up KPI cards. Each card: label, value (float), fmt ('pct','int','dec1','dec2','aed'),
    sub (str), status (good/warning/serious/critical/None), kind ('Calculated'/'Simulated')."""
    t = tok()
    items = []
    for c in cards:
        s = c.get("status")
        col = STATUS.get(s, t["border"])
        badge = (f'<span class="st" style="color:{col}">{STATUS_ICON[s]} {s.capitalize() if s != "good" else "On target"}</span>'
                 if s else "")
        items.append(
            f'<div class="card" style="--edge:{col}">'
            f'<div class="lab">{html.escape(c["label"])}</div>'
            f'<div class="val" data-v="{c["value"]}" data-f="{c.get("fmt", "int")}">–</div>'
            f'<div class="sub">{html.escape(c.get("sub", ""))}</div>'
            f'<div class="foot">{badge}<span class="kind">{html.escape(c.get("kind", "Calculated"))}</span></div></div>')
    animate = "true" if motion_on() else "false"
    st.html(f"""
<div class="fc-kpis" id="kp-{key}">{''.join(items)}</div>
<style>
#kp-{key} {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap:10px; margin: 6px 0 14px; }}
#kp-{key} .card {{ background:{t['surface']}; border:1px solid {t['border']}; border-top:3px solid var(--edge);
   border-radius:12px; padding:12px 14px 10px; min-width:0; animation: fcUp .45s ease both; }}
#kp-{key} .lab {{ color:{t['ink2']}; font-size:.78rem; font-weight:600; text-transform:uppercase; letter-spacing:.04em; }}
#kp-{key} .val {{ color:{t['ink']}; font-size:clamp(1.35rem, 2.4vw, 1.75rem); font-weight:700; margin:4px 0 2px;
   white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
#kp-{key} .sub {{ color:{t['ink2']}; font-size:.8rem; min-height:1.1em; }}
#kp-{key} .foot {{ display:flex; justify-content:space-between; gap:6px; margin-top:6px; font-size:.72rem; }}
#kp-{key} .st {{ font-weight:700; }}
#kp-{key} .kind {{ color:{t['muted']}; text-transform:uppercase; letter-spacing:.05em; }}
</style>
<script>
(function(){{
  const root = document.getElementById("kp-{key}"); if(!root) return;
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const animate = {animate} && !reduce;
  const f = (v, k) => {{
    if (k === "pct") return (v*100).toFixed(2) + "%";
    if (k === "pct1") return (v*100).toFixed(1) + "%";
    if (k === "dec1") return v.toLocaleString("en-US", {{minimumFractionDigits:1, maximumFractionDigits:1}});
    if (k === "dec2") return v.toLocaleString("en-US", {{minimumFractionDigits:2, maximumFractionDigits:2}});
    if (k === "aed") return "AED " + Math.round(v).toLocaleString("en-US");
    if (k === "aed2") return "AED " + v.toFixed(2);
    if (k === "h") return v.toFixed(2) + " h";
    return Math.round(v).toLocaleString("en-US");
  }};
  root.querySelectorAll(".val").forEach(el => {{
    const target = parseFloat(el.dataset.v), k = el.dataset.f;
    if (!animate || !isFinite(target)) {{ el.textContent = f(target, k); return; }}
    const t0 = performance.now(), dur = 900;
    const step = now => {{
      const p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      el.textContent = f(target * e, k);
      if (p < 1) requestAnimationFrame(step); else el.textContent = f(target, k);
    }};
    requestAnimationFrame(step);
  }});
}})();
</script>""", unsafe_allow_javascript=True)


def plot_layout(fig, height=360, legend=True, **kw):
    t = tok()
    fig.update_layout(
        height=height, margin=dict(l=10, r=12, t=40, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family='system-ui, -apple-system, "Segoe UI", sans-serif', color=t["ink2"], size=12),
        title_font=dict(color=t["ink"], size=14),
        hoverlabel=dict(bgcolor=t["surface"], bordercolor=t["axis"], font=dict(color=t["ink"])),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(color=t["ink2"])),
        bargap=0.25, **kw,
    )
    if legend and fig.layout.title and fig.layout.title.text:      # title on top -> legend goes below the plot so they never overlap
        fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.3, xanchor="left", x=0), margin=dict(b=70))
    fig.update_xaxes(gridcolor=t["grid"], linecolor=t["axis"], zerolinecolor=t["axis"], tickfont=dict(color=t["muted"]),
                     title_font=dict(color=t["ink2"]), automargin=True)
    fig.update_yaxes(gridcolor=t["grid"], linecolor=t["axis"], zerolinecolor=t["axis"], tickfont=dict(color=t["muted"]),
                     title_font=dict(color=t["ink2"]), automargin=True)
    return fig


PLOT_CONFIG = {"displaylogo": False, "responsive": True,
               "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"]}


def show(fig, key=None, **kw):
    return st.plotly_chart(fig, theme=None, config=PLOT_CONFIG, key=key, width="stretch", **kw)


def to_json(obj) -> str:
    return json.dumps(obj, separators=(",", ":"))


# --------------------------------------------------------------------- beginner layer: plain words, XP and badges, glossary
GLOSSARY = {
    "Fulfillment center (FC)": "A big warehouse that stores products and ships customer orders. Orders come in online; parcels go out on trucks.",
    "SKU": "Stock-keeping unit — one specific product (e.g. 'blue mug, 350 ml'). This FC stocks 5,000 SKUs.",
    "Order line / unit": "An order of 2 mugs and 1 book has 2 lines (2 different SKUs) and 3 units (items).",
    "Order release (wave)": "The warehouse computer (WMS) hands new orders to the floor in batches every 15 minutes.",
    "Pick": "A picker walks to the shelf, takes the items of an order and puts them in a tote (plastic box).",
    "Pack": "A packer checks the items, puts them in a box, seals and labels it. Wrong items are caught here.",
    "Sort": "The sorter sends each parcel down the chute of the truck it will leave on.",
    "Stage": "A dispatch associate moves the parcel from the chute into its truck's lane (onto a cage/pallet).",
    "Dispatch / carrier cut-off": "Carrier trucks leave at fixed times (10:00, 14:00, 18:00, 21:30). A parcel not staged in time waits for the next truck.",
    "On-time dispatch": "The share of orders that left on the truck they were promised to. Industry best-in-class is about 99.5%.",
    "Backlog": "Orders that have been placed but are not yet ready in a truck lane.",
    "Bottleneck": "The slowest step. Like the narrowest part of a funnel, it limits how much the whole FC can ship.",
    "Utilisation": "How much of their shift people spend working. 75–90% is healthy; near 100% means queues explode.",
    "Queue / waiting time": "Work that is waiting for a free person. Waiting, not working, is where most time goes.",
    "Touch time": "Hands-on time for one task (e.g. 2.7 minutes to pick an order).",
    "Click-to-ship": "Hours from the customer pressing 'buy' to the parcel leaving on a truck.",
    "Dock-to-stock": "Hours from a supplier truck arriving to its goods being on the shelf, ready to sell.",
    "Express order": "A customer paid for faster delivery: tighter promise (1.5 h lead time) and it is worked first.",
    "Shift": "A block of working hours. Here A = 06:00–14:00 and B = 14:00–22:00; nobody works 22:00–06:00 by default.",
    "Cross-training": "Teaching a worker a second job (e.g. a receiver who can also pick) so labour can move to where it's needed.",
    "Simulation": "A computer model that plays out every order, worker and truck minute by minute — a safe place to test ideas.",
    "Seed / replication": "A seed fixes the random numbers. Running 10 seeds = 10 different but realistic versions of the same weeks.",
    "Confidence interval (95%)": "The range the true average very likely lies in. Narrow = trustworthy result.",
    "P90": "90% of values are at or below this. Shows the bad-but-common case, not the average.",
    "Optimiser (MILP)": "Maths that searches all possible rosters for the cheapest one that still meets every truck deadline.",
    "Break (5-hour rule)": "UAE law: nobody works more than 5 hours in a row without breaks that add up to at least 1 hour. Here: 2 × 30 min per shift, taken in waves.",
    "No-show (absence)": "A rostered person who does not come in that day (illness, emergency). Here 3.4% of worker-days, the US average for warehouse and transport jobs.",
    "Learning curve": "New people are slower and make more mistakes at first, and get faster with every hour on the floor.",
    "Equipment availability": "Share of planned running time a machine actually runs. A sorter jam stops sorting until it is cleared.",
    "Benchmark (WERC best-in-class)": "Performance of the top 20% of warehouses in the WERC industry survey — a reference, not an exact target.",
}

STATUS_WORD = {"good": "On track", "warning": "Watch", "serious": "At risk", "critical": "Problem", "info": "Info"}


def plain(text_html: str, title: str = "In plain words"):
    """A friendly explainer box for people new to warehouses."""
    st.html(f'<div class="fc-plain"><span class="ic">💡</span><div><b>{html.escape(title)}</b><br>{text_html}</div></div>'
            "<style>.fc-plain{display:flex;gap:12px;align-items:flex-start;border:1px solid var(--fc-border);border-radius:12px;"
            "padding:12px 14px;margin:2px 0 14px;background:linear-gradient(90deg,var(--fc-glow),transparent 70%),var(--fc-surface);"
            "color:var(--fc-ink2);font-size:.95rem;line-height:1.5}.fc-plain b{color:var(--fc-ink)}.fc-plain .ic{font-size:1.4rem;line-height:1}</style>")


LEVELS = [
    ("L1", "How an FC works", "Meet the 7 steps every order goes through", 100),
    ("L2", "Follow one order", "Ride along with a real (simulated) order", 100),
    ("L3", "Find the bottleneck", "Spot the slowest step from the data", 150),
    ("L4", "Mission: fix the FC", "Change the staffing and run the simulation", 300),
    ("L5", "Beat the benchmark", "Compare the FC with industry best-in-class", 100),
]
BADGES = {
    "explorer": ("🧭", "Explorer", "Opened every station in Level 1"),
    "rider": ("📦", "Order rider", "Followed an order from click to truck"),
    "detective": ("🔎", "Bottleneck detective", "Found the bottleneck"),
    "strategist": ("🧠", "Strategist", "Picked the cheapest fix"),
    "rescuer": ("🚚", "Truck rescuer", "Got a mission to 98% on time"),
    "best": ("🏆", "Best-in-class", "Hit 99.5% on time within budget"),
    "analyst": ("📊", "Analyst", "Read the benchmark scorecard"),
}


def _game():
    g = st.session_state.setdefault("game", {"xp": 0, "levels": set(), "badges": set(), "visited": set(), "missions": []})
    return g


def award(level: str | None = None, badge: str | None = None, xp: int = 0, toast: bool = True):
    g = _game()
    new = False
    if level and level not in g["levels"]:
        g["levels"].add(level); g["xp"] += next((x for l_, *_r, x in LEVELS if l_ == level), 0); new = True
    if badge and badge not in g["badges"]:
        g["badges"].add(badge); g["xp"] += xp; new = True
        if toast:
            e, n, d = BADGES[badge]
            st.toast(f"{e} Badge unlocked: **{n}** — {d}")
    return new


def progress_widget():
    g = _game()
    total = sum(x for *_r, x in LEVELS)
    done = len(g["levels"])
    st.markdown(f"**🎮 FC Academy** · level {min(done + 1, len(LEVELS))} of {len(LEVELS)}")
    st.progress(min(1.0, done / len(LEVELS)), text=f"{g['xp']} XP · {done}/{len(LEVELS)} levels")
    if g["badges"]:
        st.caption(" ".join(BADGES[b][0] for b in BADGES if b in g["badges"]) + "  badges earned")


def glossary_popover():
    with st.popover("📖 Jargon buster", use_container_width=True):
        q = st.text_input("Search a word", placeholder="e.g. backlog", key="gloss_q", label_visibility="collapsed")
        for term, mean in GLOSSARY.items():
            if not q or q.lower() in term.lower() or q.lower() in mean.lower():
                st.markdown(f"**{term}** — {mean}")


def status_chip(level: str, text: str | None = None) -> str:
    col = STATUS.get(level, tok()["muted"])
    return (f'<span style="display:inline-flex;gap:5px;align-items:center;padding:2px 9px;border-radius:999px;'
            f'border:1px solid {col};color:{col};font-weight:700;font-size:.78rem">{STATUS_ICON.get(level, "●")} '
            f'{html.escape(text or STATUS_WORD.get(level, level))}</span>')
