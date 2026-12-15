"""Device page: the plain-words summary, its battery line, problems linking to Setup check, technical details."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import devices, settings  # noqa: E402
from mouseforge.backends import DeviceContext  # noqa: E402
from mouseforge.backends.base import Backend  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import device_page as D  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

check = Checker()


class Hw(Backend):
    name, trouble, connection = "glorious-core2", [], "2.4 GHz receiver"

    def problems(self):
        return list(Hw.trouble)

    def info(self):
        return {"Firmware": "1.2.3"}


class Ptr(Backend):
    role, name = "pointer", "kde-kwin"


def mouse(**kw):
    return devices.Mouse(**{"vendor": 0x1234, "product": 0xABCF, "name": "Dev <b>mouse", "bus": 3, "group": "dev", **kw})


# --- wording
class Wired:
    connection = "wired USB"


c = D.connection
check("Bluetooth", c(mouse(bus=5), None) == "Connected by Bluetooth")
check("receiver, from the driver", c(mouse(), Hw(None)) == "Connected by USB receiver")
check("cable, from the driver", c(mouse(), Wired()) == "Connected by USB cable")
check("Logitech receiver, from the device tree", c(mouse(group="/sys/devices/usb1/0003:046D:C539.0003/0003:046D:407F.0006"),
                                                  None) == "Connected by USB receiver")
check("can't tell: just USB", c(mouse(name="Wireless mouse", group="/sys/devices/pci0000:00/usb1/1-3"), None) == "Connected by USB")
ctx = DeviceContext(mouse=mouse(), hardware=Hw(None), pointer=Ptr(None))


def said(battery=None, est="", service="active", problems=(), ctx=ctx):
    return D.lines(ctx, battery, est, service, list(problems))


def has(rows, kind, text):
    return any(k == kind and text in t for k, t in rows)


check("no battery: no battery line", not any("attery" in t for _k, t in said()), said())
check("battery with estimate", has(said({"percent": 82}, "about 5 days left"), "ok", "Battery 82%, about 5 days left"))
check("charging", has(said({"percent": 40, "charging": True}), "ok", "Battery 40%, charging"))
check("asleep isn't a fault", has(said({"percent": None, "status": "asleep"}), "info", "asleep"))
check("unknown level", has(said({"percent": None}), "info", "unknown"))
check("all fine: no warnings", {k for k, _t in said({"percent": 82})} == {"ok"}, said())
bad = said(problems=["No permission"])
check("driver named in a sentence", has(said(), "ok", "with the Glorious driver"))
check("a driver that can't reach the mouse gets no ✓", has(bad, "warn", "Glorious driver") and not has(bad, "ok", "Glorious"), bad)
check("service off: says so, links to Setup check", has(said(service="inactive"), "warn", "href='check'"))
check("no driver", has(said(ctx=DeviceContext(mouse=mouse())), "info", "can't be changed from here"))

# --- the page
m = mouse()
devices.detect = lambda include_keyboards=False: [m]
A.context_for = lambda x: DeviceContext(mouse=x, hardware=Hw(x), pointer=Ptr(x))
A.remap_service_state = lambda: "active"
opened = []
A.MainWindow.show_doctor = lambda self: opened.append(1)
theme.apply(app)


def window():
    w = A.MainWindow()
    w.resize(980, 760); w.show(); pump()
    names = [w.tabs.tabText(i) for i in range(w.tabs.count())]
    w.tabs.setCurrentIndex(names.index("Device")); pump()
    return w


def pump(sec=0.2):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


w = window()
check("summary shown, technical details collapsed", w.device_summary.isVisible() and not w.info_label.isVisible())
check("summary has no ids", "1234" not in w.device_summary.text(), w.device_summary.text())
w.battery.levels[m.group] = {"percent": 55, "charging": False, "status": "ok"}
w._battery_updated()
check("battery line follows updates", "Battery 55%" in w.device_summary.text(), w.device_summary.text())
w.more["Technical details"].head.click(); pump()
check("technical details open on a click", w.info_label.isVisible() and "1234:abcf" in w.info_label.text())
check("...remembered", "Technical details" in settings.load()["ui"]["more_open"])
check("names are escaped", "Dev &lt;b&gt;mouse" in w.info_label.text())
w._fill_info(probe=True)
check("firmware read on request", "1.2.3" in w.info_label.text())
w.tabs.setCurrentIndex(0)
A.remap_service_state = lambda: "inactive"
w.tabs.setCurrentIndex(w.tabs.count() - 1); pump()
check("service state is fresh each time the page opens", "remapping is off" in w.device_summary.text())
w.close()
Hw.trouble = ["No permission to open <x>"]
w = window()
banner = [x for x in w.findChildren(A.QLabel) if x.isVisible() and "Hardware settings unavailable" in x.text()]
check("problem banner links to Setup check", banner and "href='check'" in banner[0].text() and "&lt;x&gt;" in banner[0].text())
if banner:
    banner[0].linkActivated.emit("check")
w.device_summary.linkActivated.emit("check")
check("both links open it", len(opened) == 2, opened)
w.close()
check.finish()
