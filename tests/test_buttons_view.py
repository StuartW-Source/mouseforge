"""The Buttons page as a drawing: what is placed where, clicking, and presses on the real mouse."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import buttonprobe, devices, profiles, settings  # noqa: E402
from mouseforge.backends import DeviceContext  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import buttons_view as V  # noqa: E402
from mouseforge.gui import press_watch as P  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

theme.apply(app)
check = Checker()


def pump(sec=0.1):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


# --- placing
STD = ["BTN_LEFT", "BTN_RIGHT", "BTN_MIDDLE", "BTN_SIDE", "BTN_EXTRA", "WHEEL_UP", "WHEEL_DOWN"]
placed, others = V.place(STD, False)
check("a standard mouse is all on the drawing", set(placed) == set(STD) and others == [], (placed, others))
placed, others = V.place(STD + ["BTN_TASK", "BTN_BACK", "BTN_0x118", "KEY_1"], False)
check("unsure buttons go to 'Other buttons'", others == ["BTN_TASK", "BTN_BACK", "BTN_0x118", "KEY_1"], others)
placed, others = V.place(["BTN_LEFT", "BTN_BACK", "BTN_FORWARD"], False)
check("back/forward are placed when there's no side/extra", set(placed) == {"BTN_LEFT", "BTN_BACK", "BTN_FORWARD"})
placed, others = V.place(STD, True)
check("thumb grid: side buttons aren't placed by guesswork", others == ["BTN_SIDE", "BTN_EXTRA"], others)
many = STD + [f"BTN_0x{c:x}" for c in range(0x118, 0x120)]
check("a mouse that only claims many buttons gets no grid", not V.has_grid("Logitech G502", many))
check("an MMO mouse does", V.has_grid("Razer Naga Trinity", STD) and V.has_grid("Corsair SCIMITAR RGB", STD))
check("...and so does one with six key buttons found", V.has_grid("X", [f"KEY_{n}" for n in range(1, 7)]))

# --- what remaps send
out = P.outputs([{"type": "keys", "keys": ["KEY_A"]}, {"type": "button", "button": "BTN_MIDDLE"},
                 {"type": "scroll", "direction": "up"}, {"type": "sniper", "factor": 0.3},
                 {"type": "taphold", "tap": {"type": "keys", "keys": ["KEY_B"]}, "hold": {"type": "layer"}},
                 {"type": "macro", "steps": [{"op": "tap", "keys": ["BTN_SIDE"]}, {"op": "wait", "ms": 5}]}])
check("outputs of remaps are known, also nested", out == {"KEY_A", "BTN_MIDDLE", "WHEEL_UP", "KEY_B", "BTN_SIDE"}, out)


# --- the page, with a simulated press listener
class FakeListener:
    made, queue = [], []

    def __init__(self, mouse, ignore=None):
        self.devs, self.lost = [1], False
        self.r, self.w = os.pipe()
        FakeListener.made.append(self)

    def fds(self):
        return [self.r]

    def read(self):
        os.read(self.r, 1)
        return FakeListener.queue.pop(0)

    def close(self):
        if self.devs:
            os.close(self.r); os.close(self.w)
        self.devs = []

    def send(self, *events):
        FakeListener.queue.append(list(events))
        os.write(self.w, b"x")


buttonprobe.Listener = FakeListener
live = lambda: [x for x in FakeListener.made if x.devs]  # noqa: E731


class Mouse(devices.Mouse):
    @property
    def buttons(self):
        return [(c, devices.code_label(c)) for c in STD + ["BTN_TASK"]]


m = Mouse(vendor=0x1234, product=0x1, name="Draw mouse", bus=3, group="draw")
devices.detect = lambda include_keyboards=False: [m]
A.context_for = lambda mm: DeviceContext(mouse=mm)
A.remap_service_state = lambda: "active"
profiles.save(m.id, "P", buttons={"BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]},
                                  "BTN_TASK": {"type": "button", "button": "BTN_MIDDLE"}})
profiles.set_active(m.id, "P")
asked = []


class FakeDialog:
    result_action = None

    def __init__(self, parent, title, current, *a, **k):
        asked.append((title, current))

    def exec(self):
        return 0


A.ActionDialog = FakeDialog
w = A.MainWindow()
w.resize(1060, 900); w.show(); w.activateWindow(); pump()
tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
check("nothing listens on other pages", not live())
w.tabs.setCurrentIndex(tabs.index("Buttons")); pump()
v = w.buttons_view
check("the drawing is shown first, not the table", v.isVisible() and not w.btn_table.isVisible())
check("labels say what each button does", "Ctrl+C" in v.callouts["BTN_SIDE"].accessibleName() and
      "Default" in v.callouts["BTN_LEFT"].accessibleName(), v.callouts["BTN_SIDE"].accessibleName())
check("'Other buttons' has the rest", "BTN_TASK" in v.others and "BTN_TASK" not in v.mouse.anchors())
QTest.mouseClick(v.callouts["BTN_SIDE"], Qt.MouseButton.LeftButton)
check("clicking a label opens its dialog", asked == [("Side button (back)", {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]})], asked)
asked.clear()
QTest.mouseClick(v.mouse, Qt.MouseButton.LeftButton, pos=v.mouse.anchors()["BTN_EXTRA"].toPoint())
check("so does clicking the button on the drawing", [t for t, _ in asked] == ["Side button (forward)"], asked)
asked.clear()
QTest.mouseClick(v.mouse, Qt.MouseButton.LeftButton, pos=QPoint(v.mouse.width() // 2, 4))
check("clicking beside the mouse does nothing", not asked)
for width in (860, 1060, 1600):
    w.resize(width, 900); pump()
    body = v.mouse.body_rect()
    rects = [c.geometry() for c in v.placed.values()]
    ok = all(v.mouse.rect().contains(r) and not body.intersects(r) for r in rects) and \
        not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    check(f"{width} px wide: labels don't overlap the mouse or each other", ok, (body, rects))

# --- presses
check("the page listens", len(live()) == 1, len(live()))
live()[0].send(("BTN_EXTRA", False)); pump(0.05)
check("a press flashes on the drawing", v.mouse.lit == "BTN_EXTRA")
pump(0.5)
check("...and opens its dialog", [t for t, _ in asked] == ["Side button (forward)"], asked)
check("...and the flash ends", v.mouse.lit is None)
asked.clear()
for code in ("BTN_LEFT", "BTN_RIGHT", "WHEEL_UP"):
    live()[0].send((code, False)); pump(0.05)
    check(f"{code}: flashes", v.mouse.lit == code, v.mouse.lit)
pump(0.5)
check("left, right and wheel don't open anything", not asked, asked)
live()[0].send(("BTN_MIDDLE", True)); pump(0.4)
check("what a remap sends isn't taken for that button", not asked and v.mouse.lit is None, asked)
live()[0].send(("BTN_EXTRA", True)); pump(0.4)
check("an unchanged button is recognised through the service", [t for t, _ in asked] == ["Side button (forward)"], asked)
asked.clear()
live()[0].send(("KEY_Q", False)); pump(0.4)
check("typing on a keyboard that shares the receiver does nothing", not asked and v.mouse.lit is None)
dlg = QDialog(w); dlg.setModal(True); dlg.show(); pump()
check("nothing listens under a dialog", not live())
dlg.close(); w.activateWindow(); pump()
check("...and it listens again after", len(live()) == 1, len(live()))
w._poll_hotplug(); w._last_nodes = None; old = live()[0]; w._poll_hotplug(); pump()
check("devices changed (the service took the mouse): listens afresh", len(live()) == 1 and live()[0] is not old)
live()[0].lost = True; live()[0].send(); pump()
check("a device that went away isn't read again", not live())
w._watch_presses()
w.tabs.setCurrentIndex(0); pump()
check("leaving the page stops listening", not live())
w.tabs.setCurrentIndex(tabs.index("Buttons")); pump()

# --- layers and the list
w.buttons_map["BTN_EXTRA"] = {"type": "layer"}; w._set_layer_view(True)
check("shift view: the shift button can't be changed there", not v.callouts["BTN_EXTRA"].isEnabled())
w._set_layer_view(False)
w.view_list.click(); pump()
check("List shows the table", w.btn_table.isVisible() and not v.isVisible())
n = sum(b.isVisible() and b.text() == "Change" for b in w.btn_table.findChildren(A.QPushButton))
check("one Change button per row", n == w.btn_table.rowCount(), n)
w2 = A.MainWindow(); w2.show(); pump()
w2.tabs.setCurrentIndex(tabs.index("Buttons")); pump()
check("List is remembered", w2.btn_table.isVisible() and settings.load()["ui"]["buttons_view"] == "list")
w2.close(); w.view_mouse.click(); w.close(); pump()
check("closing stops listening", not live())

# --- the real listener, on a virtual mouse only this test can read
import importlib  # noqa: E402

importlib.reload(buttonprobe)
try:
    import evdev
    from evdev import ecodes as e
    ui = evdev.UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_SIDE], e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL]},
                      name="mf-press-test")
    time.sleep(0.4)
    real = devices.Mouse(vendor=1, product=1, name="mf-press-test", bus=3, group="x", events=[
        devices.EventNode(path=ui.device.path, sysname="", name="", keys=set(), rels=set())])
    lst = buttonprobe.Listener(real, ignore=set())
    if not lst.devs:
        raise OSError("can't read the virtual mouse")
except Exception as ex:
    print(f"(skipped the virtual-mouse checks: {ex})")
else:
    import select
    lst.devs[0].grab()      # nothing reaches the desktop
    ready = lambda: bool(select.select(lst.fds(), [], [], 0.15)[0])  # noqa: E731
    ui.write(e.EV_REL, e.REL_X, 1); ui.syn(); ui.write(e.EV_REL, e.REL_X, -1); ui.syn()
    check("movement doesn't wake the app", not ready())
    ui.write(e.EV_KEY, e.BTN_SIDE, 1); ui.syn(); ui.write(e.EV_KEY, e.BTN_SIDE, 0); ui.syn()
    check("a button does", ready() and lst.read() == [("BTN_SIDE", False)])
    ui.write(e.EV_REL, e.REL_WHEEL, -1); ui.write(e.EV_REL, e.REL_HWHEEL, 1); ui.syn()
    check("so does the wheel", ready() and lst.read() == [("WHEEL_DOWN", False), ("WHEEL_RIGHT", False)])
    ui.close(); time.sleep(0.2); lst.read()
    check("unplugging is noticed", lst.lost)
    lst.close()
check.finish()
