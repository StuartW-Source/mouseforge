"""Live polling-rate measurement, shared by the tester, the debug readout and `mouseforge debug hz`.

The rate comes from the kernel's timestamps on motion reports, so it measures what the mouse really
sends, not what it was told. Reading happens on a background thread: at 8 kHz the kernel only buffers
a few milliseconds of events per reader.
"""

from __future__ import annotations

import select
import statistics
import threading
from collections import deque

from . import devices

EV_SYN, EV_KEY, EV_REL = 0, 1, 2
BTN_LEFT = 0x110
REL_X, REL_Y = 0, 1
SYN_REPORT, SYN_DROPPED = 0, 3
STANDARD_RATES = [125, 250, 500, 1000, 2000, 4000, 8000]
TOLERANCE = 0.10   # within 10% of the setting counts as a match


def nearest_rate(hz: float) -> int:
    return min(STANDARD_RATES, key=lambda r: abs(r - hz))


class RateMeter:
    """Polling rate from the kernel timestamps of motion reports."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.stamps: deque[float] = deque(maxlen=20000)
        self.peak = 0.0

    def report(self, ts: float):
        self.stamps.append(ts)

    def current(self) -> float | None:
        """Rate from the median gap between consecutive reports in the last half second of movement."""
        if len(self.stamps) < 20:
            return None
        recent = [t for t in self.stamps if t >= self.stamps[-1] - 0.5]
        gaps = [b - a for a, b in zip(recent, recent[1:]) if 0 < b - a < 0.02]   # ignore pauses in movement
        if len(gaps) < 15:
            return None
        hz = 1.0 / statistics.median(gaps)
        self.peak = max(self.peak, hz)
        return hz


def read_sources(mouse) -> tuple[list[str], str, str]:
    """Where to read this mouse's events: (event paths, "direct"|"twin"|"remapper"|"blocked", note).

    A program holding an exclusive grab (EVIOCGRAB) hides the mouse from every other reader; its
    events only reappear on that program's virtual device:
      - MouseForge's own remap service -> read its "MouseForge: <name>" twin
      - another remapper (xremap, input-remapper, keyd...) -> read that program's virtual device
    """
    from . import conflicts
    twin = "MouseForge: " + mouse.name
    for ev in sorted(devices.SYS_INPUT.glob("event*")):
        try:
            if (ev / "device" / "name").read_text().strip() == twin:
                return ([f"/dev/input/{ev.name}"], "twin",
                        "Reading through MouseForge's virtual mouse because button remaps are active. The rate "
                        "may read a little low; use a profile without remaps for the most accurate figure.")
        except OSError:
            continue
    direct = [e.path for e in mouse.events if e.is_pointer or e.mouse_buttons]
    if not any(conflicts.is_grabbed(p) for p in direct if p in {e.path for e in mouse.pointer_nodes}):
        return direct, "direct", "Reading the mouse directly."
    who = conflicts.grabber_of(mouse) or "another program"
    outs = conflicts.remapper_outputs()
    if outs:
        names = ", ".join(n for _p, n in outs)
        return ([p for p, _n in outs], "remapper",
                f"{who} has exclusive control of this mouse, so reading its virtual device ({names}) instead. "
                "Other devices it handles (e.g. a keyboard) are included, and its own processing can make the "
                "rate read a little low. Stop it for the most accurate figure.")
    return [], "blocked", (f"{who} has exclusive control of this mouse and its output device couldn't be found, "
                           "so nothing else can read it. Stop it to measure.")


def expected_rate(ctx) -> tuple[int | None, str]:
    """(rate the mouse should be reporting at, explanation) from the hardware settings, if known."""
    hw = ctx.hardware
    if not hw or "polling_rate" not in hw.cap_map():
        return None, "this mouse's polling rate isn't managed by MouseForge"
    try:
        set_hz = int(hw.read().get("polling_rate"))
    except (TypeError, ValueError):
        return None, "polling rate unknown"
    cap = getattr(hw, "wireless_max_hz", None)
    if cap and set_hz > cap:
        return cap, f"set to {set_hz} Hz; the wireless link tops out at {cap} Hz"
    return set_hz, f"set to {set_hz} Hz"


def verdict(measured: float | None, expected: int | None) -> tuple[str, str]:
    """('ok'|'low'|'high'|'unknown', message) comparing a measured peak with the expected rate."""
    if measured is None:
        return "unknown", "move the mouse quickly to measure"
    if expected is None:
        return "unknown", f"measuring ~{nearest_rate(measured)} Hz"
    ratio = measured / expected
    if abs(ratio - 1) <= TOLERANCE:
        return "ok", "matches the setting"
    if ratio < 1:
        return "low", (f"{(1 - ratio) * 100:.0f}% below the setting: move faster, try a USB port directly on "
                       "the PC (not a hub), close heavy apps, or re-apply the setting")
    return "high", f"{(ratio - 1) * 100:.0f}% above the setting: the mouse may not have taken the new rate"


class HzMonitor:
    """Reads a mouse's events on a thread and keeps a RateMeter up to date."""

    def __init__(self, mouse, on_key=None):
        self.mouse = mouse
        self.on_key = on_key            # optional callback(code, value, timestamp), called on the thread
        self.rate = RateMeter()
        self.lock = threading.Lock()
        self.dropped = 0
        self.counts_x = None            # set to 0 to start counting REL_X (DPI check)
        self.devs = []
        self.errors: list[str] = []
        self.via = "direct"
        self.note = ""
        # DPI check: "armed" waits for the left button; counts REL_X while it's held; "done" when released
        self.dpi_state = None
        self.dpi_result_counts = None
        self._stop = threading.Event()
        self._motion = False
        self.thread = None

    def start(self) -> bool:
        try:
            import evdev
        except ImportError:
            self.errors.append("python-evdev isn't installed")
            return False
        paths, self.via, self.note = read_sources(self.mouse)
        if not paths:
            self.errors.append(self.note)
            return False
        for p in paths:
            try:
                self.devs.append(evdev.InputDevice(p))
            except OSError as e:
                self.errors.append(f"{p}: {e}")
        if not self.devs:
            return False
        self.thread = threading.Thread(target=self._loop, daemon=True, name="hz-monitor")
        self.thread.start()
        return True

    def _loop(self):
        fds = {d.fd: d for d in self.devs}
        while not self._stop.is_set():
            try:
                ready, _, _ = select.select(list(fds), [], [], 0.2)
            except (OSError, ValueError):
                return
            for fd in ready:
                try:
                    events = list(fds[fd].read())
                except (BlockingIOError, OSError):
                    continue
                with self.lock:
                    self._handle(events)

    def arm_dpi(self):
        """Next left-button press starts a DPI measurement; its release ends it."""
        with self.lock:
            self.dpi_state, self.counts_x, self.dpi_result_counts = "armed", None, None

    def toggle_dpi_manual(self):
        """Keyboard alternative: start counting now, or stop and record."""
        with self.lock:
            if self.dpi_state == "measuring":
                self.dpi_state, self.dpi_result_counts, self.counts_x = "done", abs(self.counts_x or 0), None
            else:
                self.dpi_state, self.counts_x, self.dpi_result_counts = "measuring", 0, None

    def _handle(self, events):
        for ev in events:
            if ev.type == EV_KEY and ev.code == BTN_LEFT and self.dpi_state in ("armed", "measuring"):
                if ev.value == 1 and self.dpi_state == "armed":
                    self.dpi_state, self.counts_x = "measuring", 0
                elif ev.value == 0 and self.dpi_state == "measuring" and self.counts_x is not None:
                    self.dpi_state, self.dpi_result_counts, self.counts_x = "done", abs(self.counts_x), None
            if ev.type == EV_REL and ev.code in (REL_X, REL_Y):
                self._motion = True
                if ev.code == REL_X and self.counts_x is not None:
                    self.counts_x += ev.value
            elif ev.type == EV_SYN and ev.code == SYN_DROPPED:
                self.dropped += 1
                self._motion = False
            elif ev.type == EV_SYN and ev.code == SYN_REPORT:
                if self._motion:
                    self.rate.report(ev.timestamp())
                self._motion = False
            elif ev.type == EV_KEY and self.on_key:
                self.on_key(ev.code, ev.value, ev.timestamp())

    def snapshot(self) -> dict:
        with self.lock:
            hz = self.rate.current()
            return {"hz": hz, "peak": self.rate.peak or None, "dropped": self.dropped,
                    "last": self.rate.stamps[-1] if self.rate.stamps else None}

    def reset(self):
        with self.lock:
            self.rate.reset()
            self.dropped = 0

    def stop(self):
        self._stop.set()
        if self.thread:
            self.thread.join(timeout=1)
        for d in self.devs:
            try:
                d.close()
            except OSError:
                pass
        self.devs = []
