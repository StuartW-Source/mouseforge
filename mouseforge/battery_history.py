"""Battery history per mouse and an estimate of the time left.

Samples live in ~/.local/state/mouseforge/battery/<vendor-product>.jsonl, one {"t", "p", "c"} line each
(time, percent, charging). Both the service and the app record; each append is a single small write
(atomic with O_APPEND), and a sample is skipped when the last one is recent and the same.
"""

from __future__ import annotations

import json
import os
import time

from . import paths

DIR = paths.STATE_DIR / "battery"
KEEP_DAYS = 30
MIN_GAP = 300            # seconds between samples when nothing changed
SAME_GAP = 1800          # ...and between identical readings
FIT_MIN_SPAN = 2 * 3600  # an estimate needs this much of the current discharge...
FIT_MIN_DROP = 3         # ...and this many percent of drop
FIT_WINDOW = 3 * 86400   # only the most recent part of a long discharge
UNSEEN_CHARGE = 5        # a rise this big between "not charging" readings = a charge we didn't see


def _file(device_id: str):
    return DIR / f"{device_id.replace(':', '-')}.jsonl"


def load(device_id: str, days: float = KEEP_DAYS) -> list[dict]:
    since = time.time() - days * 86400
    out = []
    try:
        with open(_file(device_id), encoding="utf-8") as f:
            for line in f:
                try:
                    s = json.loads(line)
                    if s["t"] >= since and 0 <= s["p"] <= 100:
                        out.append(s)
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return []
    out.sort(key=lambda s: s["t"])
    return out


def record(device_id: str, battery: dict | None, now: float | None = None) -> bool:
    """Add a reading (a backend battery dict). Returns True if it was stored."""
    if not battery or battery.get("percent") is None or battery.get("stale"):
        return False
    now = time.time() if now is None else now
    p, c = int(battery["percent"]), bool(battery.get("charging"))
    hist = load(device_id, days=1)
    if hist:
        last = hist[-1]
        gap = now - last["t"]
        if gap < 0:
            return False
        changed = last["c"] != c
        if not changed and (gap < MIN_GAP or (last["p"] == p and gap < SAME_GAP)):
            return False
    DIR.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"t": round(now), "p": p, "c": c}, separators=(",", ":")) + "\n"
    fd = os.open(_file(device_id), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, line.encode())
    finally:
        os.close(fd)
    _maybe_prune(device_id, now)
    return True


def _maybe_prune(device_id: str, now: float):
    f = _file(device_id)
    try:
        if f.stat().st_size < 256 * 1024:
            return
    except OSError:
        return
    keep = load(device_id, KEEP_DAYS)
    tmp = f.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(s, separators=(",", ":")) + "\n" for s in keep))
    os.replace(tmp, f)


def _segment(hist: list[dict], charging: bool) -> list[dict]:
    """The most recent unbroken run of samples with this charging state."""
    seg = []
    for s in reversed(hist):
        if s["c"] != charging:
            break
        if seg and not charging and s["p"] <= seg[-1]["p"] - UNSEEN_CHARGE:
            break   # it rose while "not charging": charged while we weren't looking (e.g. computer off)
        seg.append(s)
    seg.reverse()
    return seg


def _slope(points: list[dict]) -> float:
    """Least-squares percent per second."""
    n = len(points)
    mt = sum(s["t"] for s in points) / n
    mp = sum(s["p"] for s in points) / n
    den = sum((s["t"] - mt) ** 2 for s in points)
    return sum((s["t"] - mt) * (s["p"] - mp) for s in points) / den if den else 0.0


def estimate(hist: list[dict], now: float | None = None) -> dict | None:
    """{"charging", "seconds", "rate_per_day"}: time to empty (or to full while charging), from the
    current run of readings. None until there's enough data."""
    if not hist:
        return None
    now = time.time() if now is None else now
    charging = hist[-1]["c"]
    seg = _segment(hist, charging)
    seg = [s for s in seg if s["t"] >= seg[-1]["t"] - FIT_WINDOW]
    if len(seg) < 3 or seg[-1]["t"] - seg[0]["t"] < FIT_MIN_SPAN / (4 if charging else 1):
        return None
    if abs(seg[-1]["p"] - seg[0]["p"]) < FIT_MIN_DROP:
        return None
    rate = _slope(seg)   # %/s
    if (charging and rate <= 0) or (not charging and rate >= 0):
        return None
    left = (100 - seg[-1]["p"]) / rate if charging else seg[-1]["p"] / -rate
    left -= now - seg[-1]["t"]
    return {"charging": charging, "seconds": max(0, int(left)), "rate_per_day": round(rate * 86400, 1)}


def describe_estimate(est: dict | None) -> str:
    if not est:
        return ""
    s = est["seconds"]
    if s < 3600:
        t = f"{max(1, round(s / 60))} min"
    elif s < 2 * 86400:
        t = f"{round(s / 3600)} h"
    else:
        t = f"{round(s / 86400)} days"
    return f"about {t} to full" if est["charging"] else f"about {t} left"
