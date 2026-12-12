"""Gestures (hold a button and swipe) through the real remap service, plus parsing and the dialog."""

import time

from _common import Checker
from evdev import ecodes as e
from remap_harness import Harness

from mouseforge.remap import actions

K, R = e.EV_KEY, e.EV_REL
check = Checker()

# --- direction logic and parsing ----------------------------------------------------------------
gd = actions.gesture_direction
check("swipes: dominant axis wins, screen Y grows downward",
      (gd(100, 10), gd(-100, 30), gd(5, -90), gd(-20, 80)) == ("right", "left", "up", "down"))
check("small movement is a tap", gd(30, -40) is None and gd(0, 0) is None)
g = actions.parse_cli_action("gesture:up=keys:meta+w; tap=button:middle")
check("CLI form parses", g == {"type": "gesture", "up": {"type": "keys", "keys": ["KEY_LEFTMETA", "KEY_W"]},
                               "tap": {"type": "button", "button": "BTN_MIDDLE"}}, g)
check("presets parse", set(actions.parse_cli_action("gesture:media")) >= {"up", "down", "left", "right", "tap"})
check("description lists the directions", "↑ Super+W" in actions.describe(g) and "click Middle" in actions.describe(g),
      actions.describe(g))

# --- through the service -----------------------------------------------------------------------------
h = Harness({"BTN_SIDE": {"type": "gesture", "up": {"type": "keys", "keys": ["KEY_F15"]},
                          "right": {"type": "keys", "keys": ["KEY_F16"]},
                          "left": {"type": "dpi", "target": "next"}},
             "BTN_EXTRA": {"type": "gesture", "tap": {"type": "keys", "keys": ["KEY_F17"]},
                           "down": {"type": "macro", "mode": "once",
                                    "steps": [{"op": "tap", "keys": ["KEY_A"]}]}}},
            source_name="mfgest-src")
try:
    send, drain = h.send, h.drain

    def swipe(code, dx, dy, steps=10):
        send((K, code, 1))
        for _ in range(steps):
            send((R, e.REL_X, dx // steps), (R, e.REL_Y, dy // steps))
            time.sleep(0.002)
        send((K, code, 0))
        return drain(0.25)

    got = swipe(e.BTN_SIDE, 5, -120)
    check("swipe up -> its shortcut, pointer didn't move", got == [("KEY_F15", 1), ("KEY_F15", 0)], got)
    got = swipe(e.BTN_SIDE, 150, 20)
    check("swipe right -> its shortcut", got == [("KEY_F16", 1), ("KEY_F16", 0)], got)
    got = swipe(e.BTN_SIDE, 0, 100)
    check("direction with nothing set does nothing", got == [], got)
    got = swipe(e.BTN_SIDE, 10, 10)
    check("tap without a tap action = the button's normal click", got == [("BTN_SIDE", 1), ("BTN_SIDE", 0)], got)
    got = swipe(e.BTN_EXTRA, 0, 0, steps=1)
    check("tap action runs on a still press", got == [("KEY_F17", 1), ("KEY_F17", 0)], got)
    got = swipe(e.BTN_EXTRA, 0, 200)
    check("a macro can be a gesture", got == [("KEY_A", 1), ("KEY_A", 0)], got)
    send((R, e.REL_X, 7)); got = drain()
    check("pointer moves again after the gesture", got == [("REL_X", 7)], got)
    send((K, e.BTN_LEFT, 1)); send((K, e.BTN_LEFT, 0)); got = drain()
    check("other buttons unaffected", got == [("BTN_LEFT", 1), ("BTN_LEFT", 0)], got)
finally:
    log = h.stop()
check("service logged no errors", "Traceback" not in log, log[-1500:])

# --- dialog --------------------------------------------------------------------------------------
import os  # noqa: E402
import sys  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.action_dialog import ActionDialog  # noqa: E402

dlg = ActionDialog(None, "Back", g, [], 4)
check("dialog loads a gesture", dlg.type.currentData() == "gesture" and dlg.gesture_labels["up"].text() == "Super+W")
dlg.gesture_preset.setCurrentIndex(2); dlg._apply_gesture_preset(2); dlg._accept()
check("preset applied and saved", dlg.result_action == {"type": "gesture", **actions.GESTURE_PRESETS["media"]},
      dlg.result_action)
wheel = ActionDialog(None, "Wheel up", None, [], 4, holdable=False)
types = [wheel.type.itemData(i) for i in range(wheel.type.count())]
check("wheel directions can't be gestures, sniper or shift", not {"gesture", "sniper", "layer"} & set(types), types)
nested = ActionDialog(None, "Swipe up", None, [], 4, nested=True)
types = [nested.type.itemData(i) for i in range(nested.type.count())]
check("a gesture's parts can't be gestures", "gesture" not in types and "layer" not in types, types)
check.finish()
