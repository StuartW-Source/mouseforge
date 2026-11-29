"""Mouse tester: rate/click meters with synthetic timings, then a live 1 kHz virtual mouse."""

import os
import sys
import threading
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import evdev  # noqa: E402
from evdev import UInput  # noqa: E402
from evdev import ecodes as e  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from mouseforge import devices  # noqa: E402
from mouseforge.gui.tester import ClickMeter, MouseTester  # noqa: E402
from mouseforge.hzmeter import RateMeter, nearest_rate  # noqa: E402

check = Checker()
for hz in (125, 1000, 4000, 8000):
    r = RateMeter(); t = 100.0
    for i in range(3000):
        t += (1 / hz) * (1 + (0.03 if i % 2 else -0.03)); r.report(t)
    got = r.current()
    check(f"rate meter {hz} Hz (jittered) -> {got:.0f}", got and abs(got - hz) / hz < 0.05 and nearest_rate(got) == hz)
r = RateMeter(); t = 0.0
for _ in range(5):
    for _ in range(200):
        t += 0.001; r.report(t)
    t += 0.3
check("pauses in movement don't drag the rate down", abs(r.current() - 1000) < 30, r.current())
c = ClickMeter(60)
for press, release in [(0, 0.08), (0.5, 0.58), (0.60, 0.65), (1.5, 1.6)]:
    c.key(0x110, 1, press); c.key(0x110, 0, release)
st = c.stats[0x110]
check("click meter: 4 clicks, 1 chatter (20 ms gap)", st["clicks"] == 4 and st["chatter"] == 1, st)

app = QApplication(sys.argv)
src = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_TASK], e.EV_REL: [e.REL_X, e.REL_Y]}, name="mftester-src")
time.sleep(0.5)
node = next(d for d in map(evdev.InputDevice, evdev.list_devices()) if d.name == "mftester-src")
caps = node.capabilities(); path = node.path; node.close()
m = devices.Mouse(vendor=0x1234, product=0x9999, name="mftester-src", bus=3, group="t",
                  events=[devices.EventNode(path, path.split("/")[-1], "mftester-src", set(caps[1]), set(caps[2]))])
dlg = MouseTester(None, m, expected_dpi=1600)
dlg.show()


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents(); time.sleep(0.0005)


try:
    pump(0.2)
    stop = threading.Event()

    def feed():   # 1 kHz back-and-forth wiggle so the cursor stays put
        i, nxt = 0, time.monotonic()
        while not stop.is_set():
            src.write(e.EV_REL, e.REL_X, 1 if i % 2 else -1); src.syn(); i += 1
            nxt += 0.001
            d = nxt - time.monotonic()
            if d > 0:
                time.sleep(d)
    th = threading.Thread(target=feed, daemon=True); th.start()
    pump(1.5); stop.set(); th.join(); pump(0.3)
    hz = dlg.rate.current()
    check(f"live 1 kHz virtual mouse measured at {hz and round(hz)} Hz", hz and 900 < hz < 1100)
    check("reads on a background thread", dlg.reader.is_alive())
    dlg._dpi_toggle()   # Space-style start
    nxt = time.monotonic()
    for _ in range(630):   # 6300 counts over 10 cm = 1600 DPI, sent at 8 kHz
        src.write(e.EV_REL, e.REL_X, 10); src.syn()
        nxt += 1 / 8000
        while time.monotonic() < nxt:
            app.processEvents()
    pump(0.3); dlg._dpi_toggle(); dlg._refresh_dpi()
    check(f"DPI check: {dlg.dpi_result.text()}", dlg.dpi_result.text().startswith(("1,600 DPI", "1,601 DPI")))
    for _ in range(630):   # move the cursor back
        src.write(e.EV_REL, e.REL_X, -10); src.syn(); time.sleep(0.0002)
    for gap in (0.2, 0.015, 0.2):   # 15 ms between a release and the next press = chatter
        src.write(e.EV_KEY, e.BTN_TASK, 1); src.syn(); pump(0.03)
        src.write(e.EV_KEY, e.BTN_TASK, 0); src.syn(); pump(gap)
    pump(0.5)
    check("no events dropped at a realistic pace", dlg.dropped == 0, dlg.dropped)
    st = dlg.clicks.stats.get(e.BTN_TASK, {})
    check("live click test: 3 clicks, 1 suspicious", st.get("clicks") == 3 and st.get("chatter") == 1, st)
finally:
    dlg.done(0); src.close()
check.finish()
