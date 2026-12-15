"""Switch health: click-test results kept over time, and a warning when a switch starts to double-click.

A worn switch "chatters": one press registers as two, with a tiny gap between a release and the next
press. Each click test (Test mouse → Click test, or `mouseforge clicks test`) is saved per mouse in
~/.local/state/mouseforge/clicks/<vendor-product>.jsonl, one line per test:
  {"t": time, "ms": threshold, "b": {"BTN_LEFT": [clicks, suspicious, shortest gap in ms or null]}}
Only buttons clicked enough times to say anything are kept.
"""

from __future__ import annotations

import json
import os
import time

from . import devices, paths

DIR = paths.STATE_DIR / "clicks"
MIN_CLICKS = 20        # fewer clicks than this on a button says nothing about it
KEEP = 200             # tests kept per mouse
WATCH_RATE = 0.005     # suspicious presses per click: from here, keep an eye on it
WORN_RATE = 0.02       # ...and from here (with WORN_MIN of them) the switch is wearing out
WORN_MIN = 2
LEVELS = {"ok": "Healthy", "watch": "Occasional double clicks", "worn": "Double-clicking: switch wearing out"}
SHORT = {"ok": "Healthy", "watch": "Keep an eye on it", "worn": "Wearing out"}


class ClickMeter:
    """Counts clicks per button and flags presses that come suspiciously soon after a release."""

    def __init__(self, threshold_ms: int = 60):
        self.threshold = threshold_ms / 1000
        self.reset()

    def reset(self):
        self.stats: dict[int, dict] = {}
        self.last_release: dict[int, float] = {}

    def key(self, code: int, value: int, ts: float):
        st = self.stats.setdefault(code, {"clicks": 0, "chatter": 0, "min_gap": None})
        if value == 1:
            st["clicks"] += 1
            rel = self.last_release.get(code)
            if rel is not None:
                gap = ts - rel
                st["min_gap"] = gap if st["min_gap"] is None else min(st["min_gap"], gap)
                if gap < self.threshold:
                    st["chatter"] += 1
        elif value == 0:
            self.last_release[code] = ts


def _file(device_id: str):
    return DIR / f"{device_id.replace(':', '-')}.jsonl"


def load(device_id: str) -> list[dict]:
    try:
        lines = _file(device_id).read_text().splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("b"), dict) and isinstance(d.get("t"), (int, float)):
            out.append(d)
    return out[-KEEP:]


def record(device_id: str, stats: dict, threshold_ms: int, now: float | None = None) -> dict | None:
    """Save one test. stats = {button code or name: {"clicks", "chatter", "min_gap" (seconds or None)}}.
    Returns the saved entry, or None if no button was clicked enough."""
    b = {}
    for key, st in stats.items():
        name = devices.code_name(key) if isinstance(key, int) else str(key)
        if int(st.get("clicks", 0)) < MIN_CLICKS:
            continue
        gap = st.get("min_gap")
        b[name] = [int(st["clicks"]), int(st.get("chatter", 0)), None if gap is None else round(gap * 1000, 1)]
    if not b:
        return None
    entry = {"t": round(now if now is not None else time.time()), "ms": int(threshold_ms), "b": b}
    DIR.mkdir(parents=True, exist_ok=True)
    path = _file(device_id)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(entry, separators=(",", ":")) + "\n").encode())
    finally:
        os.close(fd)
    try:
        lines = path.read_text().count("\n")
    except OSError:
        lines = 0
    if lines >= KEEP + 20:   # trim now and then, not on every save
        path.write_text("".join(json.dumps(h, separators=(",", ":")) + "\n" for h in load(device_id)))
    return entry


def level(clicks: int, chatter: int) -> str:
    if clicks <= 0 or chatter <= 0:
        return "ok"
    rate = chatter / clicks
    if rate >= WORN_RATE and chatter >= WORN_MIN:
        return "worn"
    if rate >= WATCH_RATE:
        return "watch"
    return "ok"


def assess(history: list[dict]) -> dict[str, dict]:
    """Per button: its latest result, level, how many tests, and whether it got worse recently.
    {"BTN_LEFT": {"level", "clicks", "chatter", "rate", "tests", "since" (time it stopped being ok, or None),
                  "was_ok" (an earlier test was fine)}}"""
    out: dict[str, dict] = {}
    for h in sorted(history, key=lambda h: h["t"]):
        for name, (clicks, chatter, _gap) in h["b"].items():
            lv = level(clicks, chatter)
            cur = out.setdefault(name, {"tests": 0, "since": None, "was_ok": False})
            if cur["tests"] and cur["level"] == "ok":
                cur["was_ok"] = True
            if lv == "ok":
                cur["since"] = None
            elif cur["since"] is None:
                cur["since"] = h["t"]
            cur.update(level=lv, clicks=clicks, chatter=chatter, rate=chatter / clicks if clicks else 0.0,
                       tests=cur["tests"] + 1, at=h["t"])
    return out


def warnings(device_id: str) -> list[str]:
    """One line per button that's double-clicking in its latest test."""
    lines = []
    for name, a in sorted(assess(load(device_id)).items()):
        if a["level"] == "ok":
            continue
        what = devices.code_label(name)
        rate = f"{a['chatter']} of {a['clicks']} clicks doubled ({a['rate'] * 100:.1f}%)"
        new = " It was fine in earlier tests, so this is new." if a["was_ok"] else ""
        if a["level"] == "worn":
            lines.append(f"{what}: {rate}. The switch is likely wearing out.{new} Raising the click debounce "
                         "(Performance → More settings, where supported) hides it; replacing the switch fixes it.")
        else:
            lines.append(f"{what}: {rate}. Occasional double clicks.{new} Test again in a while to see if it's "
                         "getting worse.")
    return lines


def when(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
