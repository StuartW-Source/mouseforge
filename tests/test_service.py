"""Service lifecycle: hotplug, config reaction time, idle wakeups, signals."""

import json
import os
import signal
import time

import evdev
from _common import Checker
from evdev import UInput
from evdev import ecodes as e
from remap_harness import Harness

check = Checker()
K = e.EV_KEY


def find_twin(timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        for path in evdev.list_devices():
            d = evdev.InputDevice(path)
            if d.name == "MouseForge: mfbench":
                return d
            d.close()
        time.sleep(0.05)
    return None


def wakeups(pid):
    total = 0
    for t in os.listdir(f"/proc/{pid}/task"):
        for line in open(f"/proc/{pid}/task/{t}/status"):
            if line.startswith("voluntary_ctxt_switches"):
                total += int(line.split()[1])
    return total


h = Harness({"BTN_SIDE": {"type": "keys", "keys": ["KEY_A"]}})
try:
    pid = h.proc.pid
    time.sleep(1.0)
    w0 = wakeups(pid); time.sleep(5); w1 = wakeups(pid)
    check(f"idle with a grabbed mouse: {w1 - w0} wakeups in 5 s", w1 - w0 <= 3, w1 - w0)

    # config change takes effect quickly (inotify, not polling)
    t0 = time.monotonic()
    h.write_profile({"BTN_SIDE": {"type": "keys", "keys": ["KEY_B"]}})
    got, latency = [], None
    while time.monotonic() - t0 < 2:
        h.send((K, e.BTN_SIDE, 1)); h.send((K, e.BTN_SIDE, 0))
        got = h.drain(0.02)
        if ("KEY_B", 1) in got:
            latency = time.monotonic() - t0
            break
    check(f"profile change applied in {latency and round(latency * 1000)} ms", latency is not None and latency < 0.5,
          got)

    # unplug: the service lets go cleanly, the twin disappears
    h.out.close()
    h.src.close()
    time.sleep(1.5)
    check("unplug: virtual twin removed", find_twin(0.3) is None)
    check("unplug: service still running", h.proc.poll() is None)

    # replug: noticed through inotify on /dev/input, re-grabbed without any polling
    t0 = time.monotonic()
    h.src = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.BTN_SIDE, e.BTN_EXTRA],
                    e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_WHEEL_HI_RES]}, name="mfbench-src")
    h.out = find_twin()
    check(f"replug: re-grabbed in {round(time.monotonic() - t0, 2)} s", h.out is not None)
    if h.out:
        h.out.grab()
        time.sleep(0.2)
        h.send((K, e.BTN_SIDE, 1)); h.send((K, e.BTN_SIDE, 0))
        check("replug: remap works again", h.drain() == [("KEY_B", 1), ("KEY_B", 0)])

    # SIGHUP forces a reload
    json.dump({"1234:5678": "nonexistent"}, open(h.cfg + "/active.json", "w"))
    time.sleep(0.5)
    check("active profile gone: mouse released", find_twin(0.5) is None)
    json.dump({"1234:5678": "B"}, open(h.cfg + "/active.json", "w"))
    os.kill(pid, signal.SIGHUP)
    h.out = find_twin()
    check("SIGHUP / config restore: grabbed again", h.out is not None)

    # SIGTERM while asleep: must exit promptly and release everything
    time.sleep(0.5)
    t0 = time.monotonic()
    os.kill(pid, signal.SIGTERM)
    try:
        h.proc.wait(timeout=3)
    except Exception:
        pass
    check(f"SIGTERM exits in {round(time.monotonic() - t0, 2)} s", h.proc.poll() is not None)
    check("SIGTERM: virtual twin removed", find_twin(0.5) is None)
finally:
    log = h.stop()
check("no errors in the service log", "Traceback" not in log and "ERROR" not in log, log[-1500:])
check.finish()
