"""Macro recorder: watch keyboards and mice, then turn what was pressed into macro steps.

Recording reads /dev/input directly (needs the `input` group, same as the remap service), so it
works on Wayland and X11 alike. Grabbed mice are covered through their "MouseForge: …" virtual
twin, which carries the remapped buttons.

`events_to_steps()` is the pure part: a list of (time, key name, 1=down / 0=up) becomes steps
for actions.parse_macro / format_macro. A press and release with nothing in between (or a
shortcut like Ctrl+C, where the modifiers go down first) becomes one "tap" step; anything held
longer, or overlapping other keys, keeps separate hold / release steps so it plays back the same.
"""
from __future__ import annotations

import os
import select
import threading
import time

from . import actions

TAP_MAX_S = 0.25     # a press + release shorter than this plays back as a tap
MIN_WAIT_MS = 15     # shorter gaps are noise; the player already spaces steps a little
ROUND_MS = 10
MAX_WAIT_MS = 10000


def _is_mouse(name: str) -> bool:
    return name.startswith("BTN_")


def clean_events(events: list[tuple[float, str, int]], *, include_mouse: bool = True,
                 ignore: set[str] = frozenset(), drop_last_click: bool = False) -> list[tuple[float, str, int]]:
    """Drop key repeats, ignored keys, releases of keys pressed before recording began, and
    whatever is still held at the end (that's the click or key that stopped the recording).

    drop_last_click also removes the final left click: the GUI's Stop button."""
    out: list[tuple[float, str, int]] = []
    held: set[str] = set()
    for t, name, value in events:
        if value not in (0, 1) or name in ignore or (not include_mouse and _is_mouse(name)):
            continue
        if value == 1:
            if name in held:
                continue
            held.add(name)
        else:
            if name not in held:
                continue   # its press happened before we started (e.g. the Record button)
            held.discard(name)
        out.append((t, name, value))
    if drop_last_click:
        for i in range(len(out) - 1, -1, -1):
            if out[i][1] == "BTN_LEFT" and out[i][2] == 1:
                out = out[:i] + [e for e in out[i + 1:] if e[1] != "BTN_LEFT"]
                held.discard("BTN_LEFT")
                break
    if held:   # unmatched presses at the end
        drop = set(held)
        kept = []
        for e in reversed(out):
            if e[1] in drop and e[2] == 1:
                drop.discard(e[1])
                continue
            kept.append(e)
        out = kept[::-1]
    return out


def _tap_at(events, i):
    """If events[i:] starts with keys going down then all coming back up (nothing else in
    between, short enough), return (keys in press order, index after the group)."""
    keys: list[str] = []
    j = i
    while j < len(events) and events[j][2] == 1:
        keys.append(events[j][1])
        j += 1
    if not keys:
        return None
    pending = set(keys)
    while j < len(events) and pending and events[j][2] == 0 and events[j][1] in pending:
        pending.discard(events[j][1])
        j += 1
    if pending or events[j - 1][0] - events[i][0] > TAP_MAX_S:
        return None
    if any(k not in actions._MODS for k in keys[:-1]):
        return None   # only modifiers + one key make a shortcut; rolled typing (a, b overlapping) stays literal
    return keys, j


def events_to_steps(events: list[tuple[float, str, int]], *, delays: bool = True,
                    fixed_ms: int = 0) -> tuple[list[dict], bool]:
    """Cleaned events -> (macro steps, truncated). delays=False drops the recorded timing and
    puts `fixed_ms` (if any) between steps instead."""
    groups: list[tuple[float, float, dict]] = []   # (start, end, step)
    i = 0
    while i < len(events):
        tap = _tap_at(events, i)
        if tap:
            keys, j = tap
            groups.append((events[i][0], events[j - 1][0], {"op": "tap", "keys": keys}))
            i = j
            continue
        t, name, value = events[i]
        groups.append((t, t, {"op": "down" if value else "up", "keys": [name]}))
        i += 1

    steps: list[dict] = []
    prev_end = None
    for start, end, step in groups:
        if prev_end is not None:
            if delays:
                ms = int(round((start - prev_end) * 1000 / ROUND_MS) * ROUND_MS)
                if ms >= MIN_WAIT_MS:
                    steps.append({"op": "wait", "ms": min(MAX_WAIT_MS, ms)})
            elif fixed_ms > 0:
                steps.append({"op": "wait", "ms": min(MAX_WAIT_MS, fixed_ms)})
        steps.append(step)
        prev_end = end
    truncated = len(steps) > actions.MAX_MACRO_STEPS
    if truncated:
        steps = steps[:actions.MAX_MACRO_STEPS]
        while steps and steps[-1]["op"] == "wait":
            steps.pop()
    return steps, truncated


def record_text(events, **kw) -> str:
    """Convenience for display: cleaned events -> macro text ('' if nothing yet)."""
    steps, _ = events_to_steps(events, **kw)
    return actions.format_macro(steps) if steps else ""


def input_devices():
    """Readable keyboards and mice (python-evdev InputDevice objects). Returns (devices, denied)."""
    from evdev import InputDevice, ecodes, list_devices
    devs, denied = [], 0
    for path in list_devices():
        try:
            d = InputDevice(path)
        except PermissionError:
            denied += 1
            continue
        except OSError:
            continue
        keys = set(d.capabilities().get(ecodes.EV_KEY, []))
        if ecodes.KEY_A in keys or ecodes.BTN_LEFT in keys or ecodes.BTN_SIDE in keys:
            devs.append(d)
        else:
            d.close()
    return devs, denied


class Recorder(threading.Thread):
    """Collects (time, name, value) key/button events from every keyboard and mouse until
    stop() or one of `stop_keys` is pressed. Never grabs anything: input still reaches apps."""

    def __init__(self, stop_keys=("KEY_ESC",), on_stop=None, devices=None):
        super().__init__(daemon=True, name="macro-recorder")
        self.stop_keys = set(stop_keys)
        self.on_stop = on_stop
        self.events: list[tuple[float, str, int]] = []
        self.lock = threading.Lock()
        self.halt = threading.Event()
        self.stopped_by_key = False
        self._wake_r, self._wake_w = os.pipe()
        if devices is None:
            devices, self.denied = input_devices()
        else:
            self.denied = 0
        self.devices = devices

    def snapshot(self) -> list[tuple[float, str, int]]:
        with self.lock:
            return list(self.events)

    def run(self):
        from evdev import ecodes
        from ..devices import code_name
        fds = {d.fd: d for d in self.devices}
        try:
            while not self.halt.is_set() and fds:
                ready, _, _ = select.select(list(fds) + [self._wake_r], [], [], 0.5)
                for fd in ready:
                    if fd == self._wake_r:
                        continue
                    try:
                        batch = list(fds[fd].read())
                    except OSError:
                        fds.pop(fd, None)   # unplugged
                        continue
                    for ev in batch:
                        if ev.type != ecodes.EV_KEY:
                            continue
                        name = code_name(ev.code)
                        if name.startswith(("CODE_", "BTN_0x")):
                            continue   # no name a macro could play back
                        if ev.value == 1 and name in self.stop_keys:
                            self.stopped_by_key = True
                            self.halt.set()
                            break
                        with self.lock:
                            self.events.append((time.monotonic(), name, ev.value))
        finally:
            for d in self.devices:
                try:
                    d.close()
                except OSError:
                    pass
            for fd in (self._wake_r, self._wake_w):
                try:
                    os.close(fd)
                except OSError:
                    pass
            if self.on_stop:
                self.on_stop()

    def stop(self):
        self.halt.set()
        try:
            os.write(self._wake_w, b"x")
        except OSError:
            pass
