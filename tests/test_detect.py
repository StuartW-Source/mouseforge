"""Detect a button: every press is named with what it does; changing it is a separate, deliberate click."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import buttonprobe, devices, profiles  # noqa: E402
from mouseforge.backends import DeviceContext  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import detect as D  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

theme.apply(app)
check = Checker()


def pump(sec=0.05):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class FakeListener:
    made, queue = [], []

    def __init__(self, mouse, ignore=None):
        self.ignore = {buttonprobe.BTN_LEFT} if ignore is None else ignore
        self.devs, self.lost = [1], False
        self.r, self.w = os.pipe()
        FakeListener.made.append(self)

    def fds(self):
        return [self.r]

    def read(self):
        os.read(self.r, 1)
        return [e for e in FakeListener.queue.pop(0) if not (e[0] == "BTN_LEFT" and self.ignore)]

    def poll(self):
        return [n for n, _t in self.read() if not n.startswith("WHEEL_")]

    def close(self):
        if self.devs:
            os.close(self.r); os.close(self.w)
        self.devs = []


buttonprobe.Listener = FakeListener


def send(*events):
    lst = FakeListener.made[-1]
    FakeListener.queue.append(list(events))
    os.write(lst.w, b"x")
    pump()


# --- which button was it?
maps = {"BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]}, "BTN_TASK": {"type": "button", "button": "BTN_MIDDLE"},
        "BTN_EXTRA": {"type": "taphold", "tap": {"type": "default"}, "hold": {"type": "keys", "keys": ["KEY_V"]}}}
who = lambda name, twin: D.pressed(name, twin, maps)  # noqa: E731
check("straight from the mouse: taken at its word", who("BTN_MIDDLE", False) == ["BTN_MIDDLE"])
check("through the service, unchanged", who("BTN_RIGHT", True) == ["BTN_RIGHT"])
check("a changed button is found by what it sends", who("KEY_C", True) == ["BTN_SIDE"], who("KEY_C", True))
check("could be two: both named", who("BTN_MIDDLE", True) == ["BTN_MIDDLE", "BTN_TASK"], who("BTN_MIDDLE", True))
check("tap still doing the button's own job", who("BTN_EXTRA", True) == ["BTN_EXTRA"], who("BTN_EXTRA", True))


# --- the window, opened from the Buttons page
class Mouse(devices.Mouse):
    @property
    def buttons(self):
        return [(c, devices.code_label(c)) for c in
                ("BTN_LEFT", "BTN_RIGHT", "BTN_MIDDLE", "BTN_SIDE", "BTN_EXTRA", "BTN_TASK", "WHEEL_UP", "WHEEL_DOWN")]


m = Mouse(vendor=0x1234, product=0x1, name="Detect mouse", bus=3, group="det")
devices.detect = lambda include_keyboards=False: [m]
A.context_for = lambda mm: DeviceContext(mouse=mm)
A.remap_service_state = lambda: "active"
profiles.save(m.id, "P", buttons=maps)
profiles.set_active(m.id, "P")
w = A.MainWindow(); w.resize(1000, 900); w.show(); w.activateWindow(); pump()
w.tabs.setCurrentIndex([w.tabs.tabText(i) for i in range(w.tabs.count())].index("Buttons")); pump()
edited = []
w._edit_code = edited.append


def during(steps):
    """Open Detect by clicking its button, run steps(dialog) inside it."""
    err = []

    def go():
        d = QApplication.activeModalWidget()
        try:
            steps(d)
        except Exception as e:   # noqa: BLE001
            err.append(repr(e))
        if d.isVisible():
            d.reject()
    QTimer.singleShot(100, go)
    b = next(b for b in w.findChildren(QPushButton) if b.text().startswith("Detect a button"))
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    pump()
    check("no error inside the window", not err, err)


def look(d):
    check("nothing to change before a press", not d.change.isEnabled())
    send(("BTN_LEFT", False))
    check("left click is detected", "Left" in d.name.text(), d.name.text())
    pump(0.8)
    check("the window stays open", d.isVisible() and not edited)
    send(("BTN_SIDE", False))
    check("next press replaces it, with what it does", "Side" in d.name.text() and "Ctrl+C" in d.does.text(), d.does.text())
    send(("KEY_LEFTCTRL", True), ("KEY_C", True))
    check("changed button, through the service", "Side" in d.name.text() and "Ctrl+C" in d.does.text(), d.name.text())
    send(("BTN_RIGHT", True))
    check("unchanged button: says so", "Right" in d.name.text() and "normal" in d.does.text(), d.does.text())
    send(("WHEEL_UP", True))
    check("the wheel too", "up" in d.name.text().lower(), d.name.text())
    send(("BTN_MIDDLE", True))
    check("can't tell: names both, nothing to change", "Middle" in d.name.text() and " or " in d.name.text()
          and not d.change.isEnabled(), d.name.text())
    send(("BTN_EXTRA", False))
    d.change.underMouse = lambda: True
    send(("BTN_LEFT", False))
    check("clicking the window's own buttons isn't taken as a press", "forward" in d.name.text(), d.name.text())
    check("no button reacts to Enter from a side panel", not any(b.autoDefault() or b.isDefault() or b.hasFocus()
                                                               for b in d.findChildren(QPushButton)))


during(look)
check("closing changes nothing", not edited and not w.learned_buttons, (edited, w.learned_buttons))


def change(d):
    send(("KEY_1", False))
    check("a button that isn't on the page yet", d.change.isEnabled() and "1" in d.name.text(), d.name.text())
    QTest.mouseClick(d.change, Qt.MouseButton.LeftButton)


during(change)
check("Change opens the remap window for it", edited == ["KEY_1"] and w.learned_buttons == ["KEY_1"], edited)


def unplug(d):
    FakeListener.made[-1].lost = True
    send()
    check("unplugged: says so", "disconnected" in d.name.text(), d.name.text())


during(unplug)
w.close()
check.finish()
