"""Another remapper (xremap etc.) holding the mouse: detection, reading its output, and the DPI drag flow."""

import os
import sys
import threading
import time
from collections import namedtuple

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import evdev  # noqa: E402
from evdev import UInput  # noqa: E402
from evdev import ecodes as e  # noqa: E402

from mouseforge import conflicts, devices, hzmeter  # noqa: E402

check = Checker()


def fake_mouse(name):
    src = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT], e.EV_REL: [e.REL_X, e.REL_Y]}, name=name)
    time.sleep(0.4)
    node = next(d for d in map(evdev.InputDevice, evdev.list_devices()) if d.name == name)
    caps = node.capabilities(); path = node.path; node.close()
    return src, devices.Mouse(vendor=0x1234, product=0x4321, name=name, bus=3, group=name,
                              events=[devices.EventNode(path, path.split("/")[-1], name, set(caps[1]), set(caps[2]))])


src, m = fake_mouse("mfconf-free")
paths, via, _note = hzmeter.read_sources(m)
check("ungrabbed mouse is read directly", via == "direct" and paths == [m.events[0].path], (via, paths))
src.close()

src, m = fake_mouse("mfconf-grabbed")
grabber = evdev.InputDevice(m.events[0].path); grabber.grab()
out = UInput({e.EV_KEY: [e.KEY_A, e.BTN_LEFT], e.EV_REL: [e.REL_X, e.REL_Y]}, name="xremap-mftest")
time.sleep(0.4)
check("grab detected", conflicts.is_grabbed(m.events[0].path))
paths, via, note = hzmeter.read_sources(m)
outs = {n: p for p, n in conflicts.remapper_outputs()}
check("reads the remapper's output device instead", via == "remapper" and outs.get("xremap-mftest") in paths,
      (via, paths))
check("note explains why", "exclusive control" in note, note)
stop = threading.Event()


def feed():   # movement only: this output device is visible to the desktop
    i, nxt = 0, time.monotonic()
    while not stop.is_set():
        out.write(e.EV_REL, e.REL_X, 1 if i % 2 else -1); out.syn(); i += 1
        nxt += 0.001
        d = nxt - time.monotonic()
        if d > 0:
            time.sleep(d)


th = threading.Thread(target=feed, daemon=True); th.start()
mon = hzmeter.HzMonitor(m); started = mon.start(); time.sleep(1.2)
snap = mon.snapshot(); mon.stop()
check(f"measures through the remapper: {snap['hz'] and round(snap['hz'])} Hz",
      started and snap["hz"] and 900 < snap["hz"] < 1100, snap)

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
from mouseforge.gui.tester import MouseTester  # noqa: E402

dlg = MouseTester(None, m, expected_dpi=800); dlg.show()
end = time.time() + 1.0
while time.time() < end:
    app.processEvents(); time.sleep(0.01)
check("tester explains it's reading via the remapper", "exclusive control" in dlg.source.text())
check("tester polling rate works through the remapper", "Hz" in dlg.rate_big.text(), dlg.rate_big.text())
stop.set(); th.join()

# DPI flows, fed straight into the monitor (no real clicks reach the desktop)
Ev = namedtuple("Ev", "type code value ts")
Ev.timestamp = lambda self: self.ts


def feed_events(evs):
    with dlg.monitor.lock:
        dlg.monitor._handle(evs)


def drag(counts):
    evs = [Ev(1, e.BTN_LEFT, 1, 0), Ev(0, 0, 0, 0)]
    for _ in range(counts // 10):
        evs += [Ev(2, e.REL_X, 10, 0), Ev(0, 0, 0, 0)]
    feed_events(evs + [Ev(1, e.BTN_LEFT, 0, 0), Ev(0, 0, 0, 0)])


dlg.tabs.setCurrentIndex(dlg.dpi_tab)
dlg.distance.setValue(30)
feed_events([Ev(2, e.REL_X, 500, 0), Ev(0, 0, 0, 0)])   # movement before arming is ignored
dlg._dpi_arm(); dlg._refresh_dpi()
check("armed state says what to do", "Hold the left button" in dlg.dpi_state.text(), dlg.dpi_state.text())
drag(9450)                                               # 800 DPI over 30 cm
dlg._refresh_dpi()
check(f"press-drag-release: {dlg.dpi_result.text()}",
      dlg.dpi_result.text().startswith("800 DPI") and "matches" in dlg.dpi_result.text())
feed_events([Ev(1, e.BTN_LEFT, 1, 0), Ev(2, e.REL_X, 900, 0), Ev(1, e.BTN_LEFT, 0, 0)])
dlg._refresh_dpi()
check("clicks after the result don't change it", dlg.dpi_result.text().startswith("800 DPI"))
space = lambda: dlg.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space,  # noqa: E731
                                            Qt.KeyboardModifier.NoModifier))
space(); feed_events([Ev(2, e.REL_X, 4725, 0), Ev(0, 0, 0, 0)]); space(); dlg._refresh_dpi()
check(f"Space start/stop: {dlg.dpi_result.text()}",
      dlg.dpi_result.text().startswith("400 DPI") and "lower than" in dlg.dpi_result.text())
dlg._dpi_arm(); feed_events([Ev(1, e.BTN_LEFT, 1, 0), Ev(1, e.BTN_LEFT, 0, 0)]); dlg._refresh_dpi()
check("a click without movement asks to try again", "try again" in dlg.dpi_result.text())
dlg.done(0)
grabber.ungrab(); grabber.close(); out.close(); src.close()
check.finish()
