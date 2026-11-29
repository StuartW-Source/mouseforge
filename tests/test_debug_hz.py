"""Expected-rate logic, the live Hz monitor, and the in-window debug readout's lifecycle."""

import json
import os
import sys
import threading
import time

from _common import Checker, isolate

_cfg, st = isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import evdev  # noqa: E402
from evdev import UInput  # noqa: E402
from evdev import ecodes as e  # noqa: E402

from mouseforge import devices, hzmeter, settings  # noqa: E402
from mouseforge.backends import glorious_core2  # noqa: E402

check = Checker()

# expected rate with a simulated Glorious receiver (state file in the temp state dir)
desc = bytes.fromhex("06ffff0900a10109001500250175089540b102c0")
glorious = devices.Mouse(vendor=0x258A, product=0x2036, name="Glorious test", bus=3, group="gl",
                         hidraws=[{"path": "/dev/null", "sysname": "x", "interface": 2, "descriptor": desc}])
hw = glorious_core2.GloriousCore2.probe(glorious)
ctx = type("Ctx", (), {"hardware": hw})()
os.makedirs(st + "/mouseforge/hardware", exist_ok=True)
for set_hz, want in ((1000, 1000), (4000, 4000), (8000, 4000)):
    json.dump({"polling_rate": set_hz}, open(st + "/mouseforge/hardware/glorious-core2-258a-2036.json", "w"))
    exp, note = hzmeter.expected_rate(ctx)
    check(f"receiver set {set_hz} -> expect {want} ({note})", exp == want, exp)
check("verdict ok within 10%", hzmeter.verdict(3880, 4000)[0] == "ok")
check("verdict low, with advice", hzmeter.verdict(1000, 4000)[0] == "low" and "USB" in hzmeter.verdict(1000, 4000)[1])
check("verdict high", hzmeter.verdict(8000, 4000)[0] == "high")
check("no hardware driver -> unknown", hzmeter.expected_rate(type("C", (), {"hardware": None})())[0] is None)

src = UInput({e.EV_KEY: [e.BTN_LEFT], e.EV_REL: [e.REL_X, e.REL_Y]}, name="mfhz-src")
time.sleep(0.5)
node = next(d for d in map(evdev.InputDevice, evdev.list_devices()) if d.name == "mfhz-src")
caps = node.capabilities(); path = node.path; node.close()
fake = devices.Mouse(vendor=0x1234, product=0x7777, name="mfhz-src", bus=3, group="hz",
                     events=[devices.EventNode(path, path.split("/")[-1], "mfhz-src", set(caps[1]), set(caps[2]))])
stop = threading.Event()


def feed():
    i, nxt = 0, time.monotonic()
    while not stop.is_set():
        src.write(e.EV_REL, e.REL_X, 1 if i % 2 else -1); src.syn(); i += 1
        nxt += 0.001
        d = nxt - time.monotonic()
        if d > 0:
            time.sleep(d)


th = threading.Thread(target=feed, daemon=True); th.start()
mon = hzmeter.HzMonitor(fake); mon.start(); time.sleep(1.2)
snap = mon.snapshot(); mon.stop()
check(f"HzMonitor measures the virtual mouse: {snap['hz'] and round(snap['hz'])} Hz",
      snap["hz"] and 900 < snap["hz"] < 1100, snap)

from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
devices.detect = lambda include_keyboards=False: [fake]
c = settings.load(); c["debug"]["live_hz"] = True; settings.save(c)
from mouseforge.gui import theme  # noqa: E402
from mouseforge.gui.app import MainWindow  # noqa: E402

theme.apply(app)
w = MainWindow(); w.show()
end = time.time() + 2
while time.time() < end:
    app.processEvents(); time.sleep(0.01)
txt = w.debug_label.text()
check(f"window readout visible: {txt[:40]}", w.debug_label.isVisible() and " Hz" in txt, txt)
check("activity log has a [debug] polling line", "[debug] polling" in w.log.toPlainText())
w.hide(); app.processEvents()
check("reader stops while the window is hidden (tray)", w.hz_monitor is None)
w.show(); app.processEvents()
check("and restarts when shown again", w.hz_monitor is not None)
w.show_tester(); app.processEvents()
check("tester takes over the reader", w.hz_monitor is None and w._tester.monitor.thread.is_alive())
w._tester.done(0); app.processEvents()
check("readout comes back after the tester closes", w.hz_monitor is not None)
w.hide(); app.processEvents()
stop.set(); th.join(); src.close()
check.finish()
