"""Accessibility: click lock, dwell click and toggle precision mode, through the real remap service."""

import os
import time

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import motion  # noqa: E402
from mouseforge.remap import actions, daemon  # noqa: E402

# --- settings ---------------------------------------------------------------------------------------
check("off by default: nothing stored, mouse not grabbed",
      motion.clean({"click_lock": 0, "dwell": 0}) == {} and not daemon.wants_session({"motion": {"dwell": 0}}))
check("values kept, too-short ones raised to the minimum, too-long capped",
      motion.clean({"click_lock": 1000, "dwell": 50}) == {"click_lock": 1000, "dwell": motion.MIN_MS} and
      motion.clean({"dwell": 99999}) == {"dwell": 3000})
check("either one needs the service", daemon.wants_session({"motion": {"click_lock": 800}}))
check("precision:30 = toggling sniper", actions.parse_cli_action("precision:30") ==
      {"type": "sniper", "factor": 0.3, "toggle": True} and "toggle" not in actions.parse_cli_action("sniper:30"))
check("described as a toggle", "on/off" in actions.describe({"type": "sniper", "factor": 0.3, "toggle": True}))

# --- live -------------------------------------------------------------------------------------------
if not os.access("/dev/uinput", os.W_OK):
    print("SKIP live checks: /dev/uinput not writable")
else:
    from evdev import ecodes as e
    from remap_harness import Harness

    L = e.BTN_LEFT
    left = lambda got: [x for x in got if x[0] == "BTN_LEFT"]  # noqa: E731

    h = Harness({}, motion={"click_lock": 400})
    try:
        h.send((e.EV_KEY, L, 1)); h.send((e.EV_KEY, L, 0))
        check("click lock: a quick click is normal", left(h.drain()) == [("BTN_LEFT", 1), ("BTN_LEFT", 0)])
        h.send((e.EV_KEY, L, 1)); time.sleep(0.5); h.send((e.EV_KEY, L, 0))
        h.send((e.EV_REL, e.REL_X, 20))
        got = h.drain()
        check("click lock: a long hold stays down after letting go, the pointer still moves",
              left(got) == [("BTN_LEFT", 1)] and ("REL_X", 20) in got, got)
        h.send((e.EV_KEY, L, 1))
        check("click lock: next press is swallowed (still down)", left(h.drain()) == [])
        h.send((e.EV_KEY, L, 0))
        check("click lock: ...and its release lets go", left(h.drain()) == [("BTN_LEFT", 0)])
        h.send((e.EV_KEY, L, 1)); h.send((e.EV_KEY, L, 0))
        check("click lock: back to normal clicks", left(h.drain()) == [("BTN_LEFT", 1), ("BTN_LEFT", 0)])
    finally:
        log = h.stop()
    check("click lock: service ran cleanly", "Traceback" not in log, log[-2000:])

    h = Harness({}, motion={"dwell": 300})
    try:
        h.send((e.EV_REL, e.REL_X, 2))
        check("dwell: tiny jitter doesn't click", left(h.drain(0.5)) == [])
        for _ in range(4):
            h.send((e.EV_REL, e.REL_X, 5))
        got = h.drain(0.15)
        check("dwell: no click while it's only just stopped", left(got) == [], got)
        got = h.drain(0.6)
        check("dwell: stopping clicks once", left(got) == [("BTN_LEFT", 1), ("BTN_LEFT", 0)], got)
        check("dwell: and not again without moving", left(h.drain(0.6)) == [])
        h.send((e.EV_KEY, L, 1))
        for _ in range(4):
            h.send((e.EV_REL, e.REL_X, 5))
        got = h.drain(0.6)
        check("dwell: no click while a button is held (dragging)", left(got) == [("BTN_LEFT", 1)], got)
        h.send((e.EV_KEY, L, 0))
        check("dwell: the drag ends normally", left(h.drain(0.6)) == [("BTN_LEFT", 0)])
    finally:
        log = h.stop()
    check("dwell: service ran cleanly", "Traceback" not in log, log[-2000:])

    h = Harness({"BTN_SIDE": {"type": "sniper", "factor": 0.5, "toggle": True}})
    try:
        tap = lambda: (h.send((e.EV_KEY, e.BTN_SIDE, 1)), h.send((e.EV_KEY, e.BTN_SIDE, 0)))  # noqa: E731
        tap(); h.drain()
        h.send((e.EV_REL, e.REL_X, 40))
        got = h.drain()
        check("precision toggle: on after one press (and stays on after release)", got == [("REL_X", 20)], got)
        tap(); h.drain()
        h.send((e.EV_REL, e.REL_X, 40))
        got = h.drain()
        check("precision toggle: off after the next", got == [("REL_X", 40)], got)
    finally:
        log = h.stop()
    check("precision: service ran cleanly", "Traceback" not in log, log[-2000:])

# --- GUI widgets -------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys  # noqa: E402

from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.action_dialog import ActionDialog  # noqa: E402
from mouseforge.gui.widgets import CapWidget  # noqa: E402

cap = {c.key: c for c in motion.CAPS}["dwell"]
w = CapWidget(cap, lambda *a: None)
check("settings show Off at zero", w.w.text() == "Off" and w.get() == 0)
w.set(800)
check("and a value in ms", w.get() == 800 and w.w.text() == "800 ms")
d = ActionDialog(None, "Back", {"type": "sniper", "factor": 0.4, "toggle": True}, [], 4)
d._accept()
check("action dialog keeps the toggle", d.sniper_toggle.isChecked() and d.result_action == {"type": "sniper", "factor": 0.4,
                                                                                    "toggle": True}, d.result_action)
check.finish()
