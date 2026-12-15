"""Pointer page: which control is *the* pointer or scroll speed on this desktop, and how to explain it."""

from __future__ import annotations

from dataclasses import replace

from .. import motion

DESKTOPS = {"kde-kwin": "KDE Plasma", "hyprland": "Hyprland", "sway": "Sway", "xinput": "the X11 desktop"}
#: (label, desktop setting, MouseForge multiplier)
SPEEDS = (("Pointer speed", "speed", "sensitivity"), ("Scroll speed", "scroll_factor", "scroll"))
HELP = {
    "speed": "0 is the desktop's normal speed. Lower is slower, higher is faster.",
    "scroll_factor": "1 is normal speed, 2 is twice as fast.",
    "sensitivity": "1 is normal speed, 2 is twice as fast.",
    "scroll": "1 is normal speed, 2 is twice as fast.",
}


def main_caps(ptr_caps: list) -> tuple[list, list]:
    """The pointer and scroll speed controls: (set by the desktop, set by MouseForge instead)."""
    desk, ours = {c.key: c for c in ptr_caps}, {c.key: c for c in motion.CAPS}
    by_desktop, by_us = [], []
    for label, key, mult in SPEEDS:
        if key in desk:
            by_desktop.append(replace(desk[key], label=label, help=HELP[key]))
        else:
            by_us.append(replace(ours[mult], label=label, help=HELP[mult]))
    return by_desktop, by_us


def explain(pointer, by_us: list) -> str:
    """Rich text for "How is this applied?"."""
    ours = [c.label for c in by_us]
    desk = [label for label, _k, _m in SPEEDS if label not in ours]
    parts = []
    if desk:
        shared = pointer.name == "gsettings"
        who = "your desktop" if shared else DESKTOPS.get(pointer.name, "your desktop")
        parts.append(f"<b>{' and '.join(desk)}</b> {'are' if len(desk) > 1 else 'is'} set in {who}'s own mouse "
                     f"settings, {'for every mouse at once' if shared else 'for this mouse only'}."
                     + (" Games that read the mouse directly ignore the pointer speed; for those, change the DPI "
                        "on the Performance page." if "Pointer speed" in desk else ""))
    if ours:
        parts.append(f"<b>{' and '.join(ours)}</b> {'are' if len(ours) > 1 else 'is'} applied by MouseForge's remap "
                     "service before the desktop sees the mouse, because this desktop has no setting MouseForge can "
                     "change. It works for this mouse only, in games too.")
    return "<br><br>".join(parts)


def note(mot: dict, by_us: list) -> str:
    """Mentions a multiplier that changes the speed from inside More settings ("" if none does)."""
    ours = {c.key for c in by_us}
    full = motion.full(mot)
    bits = [f"{label} is also multiplied by {full[m]:g}×" for label, _k, m in SPEEDS
            if m not in ours and abs(full[m] - 1) > 1e-6]
    return f"{'; '.join(bits)} (More settings)." if bits else ""
