"""Builds the self-contained 3D digital-twin page (Three.js bundled locally, no CDN)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .ui import STATUS, TOKENS

HERE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def _three() -> str:
    js = (HERE / "vendor" / "three.min.js").read_text(encoding="utf-8")
    return js.replace("</script", "<\\/script")


@lru_cache(maxsize=1)
def _template() -> str:
    return (HERE / "assets" / "twin.html").read_text(encoding="utf-8")


def _css_vars(mode: str) -> str:
    t = TOKENS[mode]
    dark = mode == "dark"
    v = {
        "--surface": t["surface"], "--ink": t["ink"], "--ink2": t["ink2"], "--muted": t["muted"],
        "--border": t["border"], "--glow": t["glow"], "--accent": t["series"][0],
        "--chip": "rgba(26,26,25,0.86)" if dark else "rgba(252,252,251,0.9)",
        "--s-low": t["series"][0], "--s-good": STATUS["good"], "--s-warn": STATUS["warning"], "--s-crit": STATUS["critical"],
        "--box": "#c98500" if dark else "#d9a441", "--worker": "#f0efec" if dark else "#3a3a38",
        "--floor": "#151514" if dark else "#efeee9", "--gridA": "#2c2c2a" if dark else "#d6d5ce",
        "--gridB": "#222221" if dark else "#e4e3dd", "--desk": "#3a3a37" if dark else "#c9c8c1",
        "--rack": "#55554f" if dark else "#9a9992", "--stock": "#199e70" if dark else "#1baf7a",
        "--truck": "#d8d7d2" if dark else "#f4f3ef",
    }
    return " ".join(f"{k}:{val};" for k, val in v.items())


def build_html(payload: dict, mode: str, motion: bool, height: int = 600, start_hour: int = 0,
               autoplay: bool = False, cam: str = "overview", per_box: int = 10, force_2d: bool = False) -> str:
    cfg = {"motion": motion, "dark": mode == "dark", "startHour": start_hour, "autoplay": autoplay,
           "cam": cam, "perBox": per_box, "force2d": force_2d}
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return (_template()
            .replace("__CSSVARS__", _css_vars(mode))
            .replace("__HEIGHT__", str(height))
            .replace("__PER_BOX__", str(per_box))
            .replace("__CFG__", json.dumps(cfg))
            .replace("__DATA__", data)
            .replace("__THREE__", _three()))
