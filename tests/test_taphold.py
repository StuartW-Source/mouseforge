"""Tap vs hold on one button, through the real remap service, plus parsing and the dialog."""

import os
import sys
import time

from _common import Checker
from evdev import ecodes as e
from remap_harness import Harness

from mouseforge.remap import actions

K, R = e.EV_KEY, e.EV_REL
check = Checker()

th = actions.parse_cli_action("taphold:tap=keys:f13; hold=layer")
check("CLI form parses", th == {"type": "taphold", "tap": {"type": "keys", "keys": ["KEY_F13"]},
                                "hold": {"type": "layer"}}, th)
check("hold = shift layer makes it the shift button", actions.is_layer(th))
check("description", actions.describe(th) == "Tap: F13 · Hold: Shift layer", actions.describe(th))

h = Harness({"BTN_SIDE": th,
             "BTN_EXTRA": {"type": "taphold", "hold": {"type": "keys", "keys": ["KEY_F14"]}, "ms": 150},
             "BTN_MIDDLE": {"type": "taphold", "tap": {"type": "keys", "keys": ["KEY_F15"]},
                            "hold": {"type": "sniper", "factor": 0.25}}},
            shift={"BTN_RIGHT": {"type": "keys", "keys": ["KEY_ESC"]}}, source_name="mfth-src")
try:
    send, drain = h.send, h.drain
    send((K, e.BTN_SIDE, 1)); time.sleep(0.05); send((K, e.BTN_SIDE, 0)); g = drain()
    check("quick press -> tap action", g == [("KEY_F13", 1), ("KEY_F13", 0)], g)

    send((K, e.BTN_SIDE, 1)); time.sleep(0.03)
    send((K, e.BTN_RIGHT, 1)); send((K, e.BTN_RIGHT, 0)); g = drain()
    check("another button while held -> hold at once (shift layer: right = Esc)",
          g == [("KEY_ESC", 1), ("KEY_ESC", 0)], g)
    send((K, e.BTN_SIDE, 0)); g = drain()
    check("releasing after a hold sends no tap", g == [], g)
    send((K, e.BTN_RIGHT, 1)); send((K, e.BTN_RIGHT, 0)); g = drain()
    check("shift layer off again", g == [("BTN_RIGHT", 1), ("BTN_RIGHT", 0)], g)

    send((K, e.BTN_SIDE, 1)); time.sleep(0.35); send((K, e.BTN_SIDE, 0)); g = drain()
    check("long press alone: hold, no tap", g == [], g)

    send((K, e.BTN_EXTRA, 1)); time.sleep(0.04); send((K, e.BTN_EXTRA, 0)); g = drain()
    check("no tap action -> the button's normal click", g == [("BTN_EXTRA", 1), ("BTN_EXTRA", 0)], g)
    send((K, e.BTN_EXTRA, 1)); g1 = drain(0.3)
    check("hold starts while still held (custom 150 ms)", g1 == [("KEY_F14", 1)], g1)
    send((K, e.BTN_EXTRA, 0)); g2 = drain()
    check("hold ends on release", g2 == [("KEY_F14", 0)], g2)

    send((K, e.BTN_MIDDLE, 1)); time.sleep(0.3); drain()
    for _ in range(8):
        send((R, e.REL_X, 4)); time.sleep(0.002)
    g = drain()
    check("hold = sniper slows the pointer", sum(v for n, v in g if n == "REL_X") == 8, g)
    send((K, e.BTN_MIDDLE, 0)); drain()
    send((R, e.REL_X, 4)); g = drain()
    check("full speed after release", g == [("REL_X", 4)], g)
finally:
    log = h.stop()
check("service logged no errors", "Traceback" not in log, log[-1500:])

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.action_dialog import ActionDialog  # noqa: E402

dlg = ActionDialog(None, "Back", th, [], 4)
check("dialog loads tap/hold", dlg.type.currentData() == "taphold" and dlg.taphold_labels["tap"].text() == "F13")
dlg.taphold_ms.setValue(300); dlg._accept()
check("dialog saves it with its time", dlg.result_action == {**th, "ms": 300}, dlg.result_action)
hold = ActionDialog(None, "Hold", None, [], 4, nested="hold")
types = {hold.type.itemData(i) for i in range(hold.type.count())}
check("hold half allows sniper and shift, not gestures", {"sniper", "layer"} <= types and
      not {"gesture", "taphold"} & types, types)
check.finish()
