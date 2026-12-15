"""First-run walkthrough: when it shows, live detection, the driver and service steps, the starter profile."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["XDG_CURRENT_DESKTOP"] = "KDE"
from PyQt6.QtWidgets import QApplication, QDialog, QPushButton  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import devices, doctor, profiles, settings, sharing  # noqa: E402
from mouseforge.backends import DeviceContext  # noqa: E402
from mouseforge.backends.base import Backend, Capability  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import theme, welcome  # noqa: E402

check = Checker()


class Hw(Backend):
    name = "glorious-core2"

    def capabilities(self):
        return [Capability("debounce", "Click debounce", "int", "advanced", {"min": 4, "max": 16, "step": 2})]


m = devices.Mouse(vendor=0x1532, product=0xABCE, name="Razer Test <b>", bus=3, group="wel")
plugged, driver, nodes = [], [None], [0]
devices.detect = lambda include_keyboards=False: list(plugged)
TOOL = doctor.Check(doctor.WARN, "Razer mouse: hardware settings need OpenRazer", "OpenRazer is a driver.",
                    "sudo pacman -S openrazer-daemon\nsudo gpasswd -a $USER openrazer")
real_hardware_check = doctor.hardware_check
doctor.hardware_check = lambda mouse, ctx: real_hardware_check(mouse, ctx) if ctx.hardware else TOOL
A.context_for = lambda x: DeviceContext(mouse=x, hardware=driver[0] and driver[0](x),
                                        advice=None if driver[0] else {"vendor": "Razer", "tools": [], "note": ""})
A.MainWindow._node_sig = lambda self: (nodes[0],)
service, started, fail = ["inactive"], [], [""]
doctor.service_state = lambda: service[0]
A.remap_service_state = lambda: service[0]
doctor.input_checks = lambda: [doctor.Check(doctor.OK, "Can read mouse input"), doctor.Check(doctor.OK, "uinput")]


def start():
    started.append(1)
    if not fail[0]:
        service[0] = "active"
    return fail[0]


welcome.start_service = start


def no_network(*a, **k):
    raise AssertionError("went online")


sharing.fetch = no_network
theme.apply(app)


def pump(sec=0.1):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


# --- when
check("shown on a first launch", welcome.needed())
profiles.save("1532:abce", "Mine", buttons={})
check("not for someone with profiles", not welcome.needed())
profiles.delete("1532:abce", "Mine")
check("shown again without any", welcome.needed())

# --- the steps
w = A.MainWindow(); w.resize(980, 760); w.show(); pump()
d = welcome.Welcome(w); d.show(); pump()
text = lambda: " ".join(x.text() for x in d.findChildren(A.QLabel) if x.isVisible())  # noqa: E731
check("no mouse: asks to plug one in, can't go on", "Plug in" in text() and not d.next.isEnabled(), text())
plugged.append(m); nodes[0] += 1; d.poll(); pump()
check("plugged in: found by itself", "Razer Test &lt;b&gt;" in text() and d.next.isEnabled(), text())
check("...and the window behind has it too", w.ctx is not None)
d.next.click(); pump()
check("driver missing: says what to install", "OpenRazer" in text() and "pacman" in text(), text())
copy = [b for b in d.findChildren(QPushButton) if b.isVisible() and b.text() == "Copy"]
copy[0].click()
check("command copied, not run", app.clipboard().text() == TOOL.fix, app.clipboard().text())
driver[0] = Hw; d.again.click(); pump()
check("Check again finds the new driver", "Glorious driver" in text() and "Click debounce" in text(), text())
d.next.click(); pump()
check("remapping: off, with a button", "off" in text() and d.turn_on.isVisible() and not started, text())
fail[0] = "Unit not found."; d.turn_on.click(); pump()
check("can't start: shows why", "Unit not found." in text() and d.turn_on.isVisible(), text())
fail[0] = ""; d.turn_on.click(); pump()
check("started on request", "is on" in text() and not d.turn_on.isVisible(), text())
doctor.input_checks = lambda: [doctor.Check(doctor.FAIL, "Not in the 'input' group", "Can't read the mouse.",
                                            "sudo usermod -aG input $USER   # then log out and back in")]
d.back.click(); d.next.click(); pump()
check("on but can't read the mouse: shows the fix", "usermod" in text(), text())
d.next.click(); pump()
check("starter profiles, blank first", d.list.count() >= 5 and d.list.currentRow() == 0 and "blank" in d.list.item(0).text())
rects = [d.list.visualItemRect(d.list.item(i)) for i in range(d.list.count())]
check("cards fit the list's width", all(0 < r.width() and r.right() <= d.list.viewport().width() for r in rects), rects)
names = [d.list.item(i).text() for i in range(d.list.count())]
d.list.setCurrentRow(next(i for i, n in enumerate(names) if n.startswith("Copy and paste")))
d.next.click(); pump(0.3)
check("picked profile is in use", profiles.get_active(m.id) == "Copy and paste", profiles.get_active(m.id))
check("...and shown in the window", "BTN_EXTRA" in w.buttons_map, w.buttons_map)
d.back.click(); d.next.click(); pump(0.2)
check("going back and forth imports it once", profiles.list_profiles(m.id) == ["Copy and paste"], profiles.list_profiles(m.id))
check("last step: Finish, no Skip", d.next.text() == "Finish" and not d.skip.isVisible())
check("not marked done yet", not settings.load()["ui"]["welcomed"])
d.next.click(); pump()
check("finished: never again", not d.isVisible() and settings.load()["ui"]["welcomed"] and not welcome.needed())

# --- unplugged halfway, skipping
d = welcome.Welcome(w); d.show(); pump()
d.next.click(); d.next.click(); pump()
plugged.clear(); nodes[0] += 1; d.poll(); pump()
check("unplugged halfway: back to the first step", "Plug in" in text() and "1 of" in d.step.text(), text())
plugged.append(m); nodes[0] += 1; d.poll(); pump()
for _ in range(3):
    d.next.click()
pump()
check("someone with profiles can keep them", "Keep" in d.list.item(0).text(), d.list.item(0).text())
c = settings.load(); c["ui"]["welcomed"] = False; settings.save(c)
d.reject(); pump()
check("Esc counts as skipped", settings.load()["ui"]["welcomed"] and profiles.list_profiles(m.id) == ["Copy and paste"])

# --- from Setup check
opened = []
A.MainWindow.show_welcome = lambda self: opened.append(1)
doctor.run_all = lambda: [("System", [])]


def click():
    dlg = next(x for x in app.topLevelWidgets() if isinstance(x, QDialog) and x.isVisible())
    next(b for b in dlg.findChildren(QPushButton) if "walkthrough" in b.text()).click()


A.QTimer.singleShot(200, click)
w.show_doctor(); pump()
check("Setup check can open it", opened == [1])
w.close()
check.finish()
