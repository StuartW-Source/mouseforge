"""Pointer and scroll speed applied by MouseForge's own remap service.

Works on every desktop (and in places with no pointer settings at all, such as niri, COSMIC,
Wayfire or gamescope) because the service rescales the mouse's own events before the desktop
sees them. It also gives per-mouse control on desktops whose pointer settings are global (GNOME).
Stored in a profile under "motion"; leaving both at 1.0 costs nothing (the mouse isn't grabbed for it).
"""

from __future__ import annotations

from .backends.base import Capability

DEFAULTS = {"sensitivity": 1.0, "scroll": 1.0}

CAPS = [
    Capability("sensitivity", "Sensitivity multiplier", "float", "pointer", {"min": 0.1, "max": 4.0, "step": 0.05},
               help="Scales the mouse's movement before the desktop sees it, so it works on any desktop. "
                    "1.0 = unchanged. Uses the remap service."),
    Capability("scroll", "Scroll multiplier", "float", "pointer", {"min": 0.25, "max": 4.0, "step": 0.25},
               help="Scales wheel scrolling (smooth and notched). 1.0 = unchanged. Uses the remap service."),
]
_BY_KEY = {c.key: c for c in CAPS}


def clean(values: dict | None) -> dict:
    """Valid, non-default motion settings only (an empty dict means "leave the mouse alone")."""
    out = {}
    for k, v in (values or {}).items():
        c = _BY_KEY.get(k)
        if c is None:
            continue
        try:
            v = round(c.validate(v), 3)
        except (TypeError, ValueError):
            continue
        if abs(v - DEFAULTS[k]) > 1e-6:
            out[k] = v
    return out


def full(values: dict | None) -> dict:
    """Every motion setting, defaults filled in (for showing in the GUI)."""
    return {**DEFAULTS, **clean(values)}
