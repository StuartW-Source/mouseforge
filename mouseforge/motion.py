"""Pointer and scroll speed applied by MouseForge's own remap service.

Works on every desktop (and in places with no pointer settings at all, such as niri, COSMIC,
Wayfire or gamescope) because the service rescales the mouse's own events before the desktop
sees them. It also gives per-mouse control on desktops whose pointer settings are global (GNOME).
Stored in a profile under "motion"; leaving everything at its default costs nothing (the mouse isn't
grabbed for it). Click lock and dwell click are accessibility aids done the same way.
"""

from __future__ import annotations

from .backends.base import Capability

DEFAULTS = {"sensitivity": 1.0, "scroll": 1.0, "click_lock": 0, "dwell": 0}

CAPS = [
    Capability("sensitivity", "Sensitivity multiplier", "float", "pointer", {"min": 0.1, "max": 4.0, "step": 0.05},
               help="Scales the mouse's movement before the desktop sees it, so it works on any desktop. "
                    "1.0 = unchanged. Uses the remap service."),
    Capability("scroll", "Scroll multiplier", "float", "pointer", {"min": 0.25, "max": 4.0, "step": 0.25},
               help="Scales wheel scrolling (smooth and notched). 1.0 = unchanged. Uses the remap service."),
    Capability("click_lock", "Click lock", "int", "pointer", {"min": 0, "max": 3000, "step": 100, "suffix": "ms",
                                                               "off": "Off"},
               help="Hold the left button this long and it stays held after you let go, so you can drag "
                    "without holding it. Click again to let go. Off = normal clicking."),
    Capability("dwell", "Dwell click", "int", "pointer", {"min": 0, "max": 3000, "step": 100, "suffix": "ms",
                                                          "off": "Off"},
               help="Left-clicks by itself when the pointer stops moving for this long. It clicks once per "
                    "stop; move again for the next click. Off = normal clicking."),
]
_BY_KEY = {c.key: c for c in CAPS}
ACCESS = ("click_lock", "dwell")   # shown in their own Accessibility box
MIN_MS = 300   # click lock / dwell shorter than this would fire by accident


def clean(values: dict | None) -> dict:
    """Valid, non-default motion settings only (an empty dict means "leave the mouse alone")."""
    out = {}
    for k, v in (values or {}).items():
        c = _BY_KEY.get(k)
        if c is None:
            continue
        try:
            if k in ACCESS and 0 < float(v) < MIN_MS:
                v = MIN_MS
            v = round(c.validate(v), 3)
        except (TypeError, ValueError):
            continue
        if abs(v - DEFAULTS[k]) > 1e-6:
            out[k] = v
    return out


def full(values: dict | None) -> dict:
    """Every motion setting, defaults filled in (for showing in the GUI)."""
    return {**DEFAULTS, **clean(values)}
