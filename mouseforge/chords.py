"""Chorded buttons: press two buttons together for a separate action (e.g. back + forward = mute).

Stored in the profile as "chords": [{"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": {...}}].

How it plays: pressing a button that's part of a chord holds its own action back for CHORD_MS
(60 ms). If the partner goes down in that time, the chord's action runs instead and neither button
does its own thing until both are released. Otherwise the button acts normally, just that much later
(released early = a normal click). Buttons in no chord are never delayed.
"""

from __future__ import annotations

CHORD_MS = 60
MIN_MS, MAX_MS = 20, 250
NOT_FOR_CHORDS = {"layer", "gesture", "taphold", "default"}   # need a single button of their own


def key(buttons) -> tuple[str, str]:
    return tuple(sorted(buttons))


def clean(chords) -> list[dict]:
    """Valid chords only: two different buttons, a usable action, no duplicate pairs (first wins)."""
    out, seen = [], set()
    for c in chords or []:
        if not isinstance(c, dict):
            continue
        b = [str(x) for x in (c.get("buttons") or []) if x]
        a = c.get("action")
        if len(b) != 2 or b[0] == b[1] or any(x.startswith("WHEEL_") for x in b):
            continue
        if not isinstance(a, dict) or not a.get("type") or a["type"] in NOT_FOR_CHORDS:
            continue
        k = key(b)
        if k in seen:
            continue
        seen.add(k)
        entry = {"buttons": list(k), "action": a}
        if c.get("ms") and str(c["ms"]).isdigit():
            entry["ms"] = max(MIN_MS, min(MAX_MS, int(c["ms"])))
        out.append(entry)
    return out


def names(chords) -> set[str]:
    return {b for c in clean(chords) for b in c["buttons"]}


def label(chord: dict) -> str:
    from .devices import code_label
    return " + ".join(code_label(b) for b in chord["buttons"])
