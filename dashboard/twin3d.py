"""Two-way 3D digital twin for Streamlit.

The standalone 3D dashboard (Smart_FC_3D_Dashboard.html) is served as a Streamlit *component*
(dashboard/components/fc_twin/index.html, written by build_3d_dashboard.py). Streamlit serves it as a static
page (cached by the browser), and the page talks to Python through the component protocol:

  Python -> 3D : twin3d(cmd={...}) with cmd = {"nonce": n, "t": sim minute, "view": camera, "overlay": mode,
                 "speed": x, "play": bool, "select": zone}. A new nonce is applied once.
  3D -> Python : the return value {"event": "select"|"pause"|"seek"|"ready", "kind", "id", "worker", "t", "state"}
                 every time the user clicks a station / person / truck, pauses, or releases the timeline.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

DIR = Path(__file__).resolve().parent / "components" / "fc_twin"
_component = components.declare_component("fc_twin", path=str(DIR))

VIEWS = {"overview": "Overview", "inbound": "Inbound docks", "storage": "Storage racks", "pick": "Pick & pack",
         "outbound": "Sort & shipping", "plan": "Floor plan"}
OVERLAYS = {"none": "Off", "util": "Worker utilisation", "capacity": "Processing capacity", "queue": "Queue congestion",
            "backlog": "Backlog growth", "risk": "Dispatch risk"}
SPEEDS = {1: "1× (1 sim-min/s)", 0.5: "0.5×", 2: "2×", 4: "4×", 10: "10×", 60: "60× (1 sim-hour/s)"}   # first = default
ZONE_ROLE = {"receive": "receive", "stow": "stow", "storage": "stow", "pick": "pick", "pack": "pack", "sort": "sort", "ship": "stage", "stage": "stage"}


def available() -> bool:
    return (DIR / "index.html").exists()


def send(_sync: bool = True, **cmd):
    """Queue a command for the 3D twin (applied on the next render).
    _sync=False when the command comes from the Control Room's own selectboxes (they already show the value)."""
    n = st.session_state.get("_twin_nonce", 0) + 1
    st.session_state["_twin_nonce"] = n
    st.session_state["_twin_cmd"] = {"nonce": n, **cmd}
    # let the Control Room's Streamlit controls show what the 3D now shows (applied before its widgets are created)
    sync = {k: cmd[k] for k in ("overlay", "view", "speed") if cmd.get(k) is not None}
    if sync and _sync:
        st.session_state["_twin_sync"] = {**st.session_state.get("_twin_sync", {}), **sync}


def twin3d(height: int = 760, key: str = "fc_twin", compact: bool = False):
    """Render the twin; returns the last event dict from the 3D page (or None).
    compact=True folds the 3D side panels (the Streamlit page shows the details instead)."""
    return _component(cmd=st.session_state.get("_twin_cmd", {}), height=height, compact=compact, key=key, default=None)
