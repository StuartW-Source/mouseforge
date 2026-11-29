"""Remap service CPU use with a simulated ~8 kHz mouse and one remapped button (not pass/fail)."""

import os
import select
import time

from evdev import ecodes as e
from remap_harness import Harness

h = Harness({"BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]}})


def cpu(pid):
    """CPU seconds of every thread in the process, in nanosecond resolution (schedstat)."""
    total = 0
    for t in os.listdir(f"/proc/{pid}/task"):
        try:
            total += int(open(f"/proc/{pid}/task/{t}/schedstat").read().split()[0])
        except OSError:
            pass
    return total / 1e9


try:
    time.sleep(0.5)
    c0, t0 = cpu(h.proc.pid), time.monotonic()
    n, nxt, got = 0, time.monotonic(), 0
    while time.monotonic() < t0 + 8:
        h.src.write(e.EV_REL, e.REL_X, 1 if n % 2 else -1); h.src.write(e.EV_REL, e.REL_Y, 1); h.src.syn(); n += 1
        while select.select([h.out.fd], [], [], 0)[0]:
            got += sum(1 for _ in h.out.read())
        nxt += 1 / 8000
        d = nxt - time.monotonic()
        if d > 0:
            time.sleep(d)
    time.sleep(0.3)
    while select.select([h.out.fd], [], [], 0.05)[0]:
        got += sum(1 for _ in h.out.read())
    dt = time.monotonic() - t0
    used = cpu(h.proc.pid) - c0
    print(f"{n / dt:.0f} reports/s for {dt:.1f}s: service CPU {100 * used / dt:.2f}% of one core "
          f"({used / n * 1e6:.1f} µs per report); events delivered {got} of {n * 3}")
finally:
    h.stop()
