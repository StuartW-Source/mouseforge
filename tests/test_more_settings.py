"""Simple first: which settings each page shows, the remembered "More settings" section, and light/dark switches."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import devices, settings  # noqa: E402
from mouseforge.backends import DeviceContext  # noqa: E402
from mouseforge.backends.base import Backend, Capability  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

check = Checker()
STAGES = Capability("dpi_stages", "DPI", "dpi_stages", "performance", {"min": 100, "max": 26000, "step": 50, "max_stages": 6})
RATE = Capability("polling_rate", "Polling rate", "choice", "performance", {"options": [(500, "500 Hz"), (1000, "1000 Hz")]})
DEBOUNCE = Capability("debounce", "Click debounce", "int", "advanced", {"min": 4, "max": 16, "step": 2})
SPEED = Capability("speed", "Pointer speed", "float", "pointer", {"min": -1.0, "max": 1.0, "step": 0.05})
ACCEL = Capability("accel_profile", "Acceleration profile", "choice", "pointer", {"options": [("flat", "Flat"), ("adaptive", "Adaptive")]})
WHEEL = Capability("scroll_factor", "Scroll speed", "float", "pointer", {"min": 0.1, "max": 5.0, "step": 0.1})


def backend(which, caps, values):
    class Fake(Backend):
        role, name, live = which, "fake", dict(values)

        def capabilities(self):
            return caps

        def read(self):
            return dict(self.live)

        def apply(self, new, only_changed=False):
            self.live.update(new)
            return []
    return Fake


FULL = backend("hardware", [STAGES, RATE, DEBOUNCE], {"dpi_stages": [{"dpi": 800}], "polling_rate": 1000, "debounce": 8})
ONLY_ADVANCED = backend("hardware", [DEBOUNCE], {"debounce": 8})
PLAIN = backend("hardware", [STAGES, RATE], {"dpi_stages": [{"dpi": 800}], "polling_rate": 1000})
KDE = backend("pointer", [SPEED, ACCEL, WHEEL], {"speed": 0.0, "accel_profile": "flat", "scroll_factor": 1.0})
GNOME = backend("pointer", [SPEED, ACCEL], {"speed": 0.0, "accel_profile": "flat"})
GNOME.name = "gsettings"
mouse = devices.Mouse(vendor=0x1234, product=0xABCE, name="More mouse", bus=3, group="more")
devices.detect = lambda include_keyboards=False: [mouse]
drivers = [FULL, KDE]
A.context_for = lambda m: DeviceContext(mouse=m, hardware=drivers[0](m) if drivers[0] else None,
                                        pointer=drivers[1](m) if drivers[1] else None)
theme.apply(app)


def pump(sec=0.1):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def window(hw, ptr):
    drivers[:] = [hw, ptr]
    w = A.MainWindow()
    w.resize(980, 700)
    w.show(); pump(0.2)
    return w


def tabs(w):
    return [w.tabs.tabText(i) for i in range(w.tabs.count())]


def go(w, name):
    w.tabs.setCurrentIndex(tabs(w).index(name)); pump()


def shown(w, cap):
    widget = {**w.hw_widgets, **w.ptr_widgets, **w.motion_widgets}[cap].w
    return widget.isVisible()


w = window(FULL, KDE)
check("no Advanced page", "Advanced" not in tabs(w), tabs(w))
more = w.more["Performance"]
check("Performance: polling rate shown, debounce tucked away", shown(w, "polling_rate") and not shown(w, "debounce"))
check("the heading names what's inside", "click debounce" in more.names.text().lower(), more.names.text())
w.hw_widgets["debounce"].set(12); w._mark_dirty(); pump(0.8)
check("a hidden setting still applies", w.ctx.hardware.live["debounce"] == 12, w.ctx.hardware.live)
more.head.click(); pump()
check("one click shows it", shown(w, "debounce"))
check("remembered per page", settings.load()["ui"]["more_open"] == ["Performance"], settings.load()["ui"])
go(w, "Pointer")
check("Pointer: speed and scroll speed shown", shown(w, "speed") and shown(w, "scroll_factor"))
check("Pointer: the rest is under More settings", not any(shown(w, k) for k in (
    "accel_profile", "sensitivity", "scroll", "click_lock", "dwell")))
w.more["Pointer"].head.click(); pump(0.2)
check("...and shows on a click", all(shown(w, k) for k in ("accel_profile", "sensitivity", "scroll", "click_lock", "dwell")))
w.resize(980, 520); w.more["Pointer"].head.click(); pump(); w.more["Pointer"].head.click(); pump(0.2)
box = w.more["Pointer"].body
visible = box.visibleRegion().boundingRect().height()
check("opening a section scrolls its contents into view", visible > 100, visible)
go(w, "Device")
check("Device: on-screen display under More settings", not w.osd_widgets["style"].isVisible())
w.more["Device"].head.click(); pump()
check("...and shows on a click", w.osd_widgets["style"].isVisible())
w.more["Device"].head.click(); pump()
w.close()

w = window(FULL, GNOME)
check("still open in a new window", shown(w, "debounce"))
go(w, "Pointer"); w.more["Pointer"].head.click(); pump()
check("desktop without scroll speed: the multiplier takes its place", shown(w, "scroll") and not shown(w, "sensitivity"))
words = w.speed_how.text()
check("GNOME: pointer by the desktop for all mice, scrolling by MouseForge", "every mouse" in words and
      "Scroll speed</b> is applied by MouseForge" in words, words)
w.close()
A.remap_service_state = lambda: "inactive"
w = window(None, None); go(w, "Pointer")
check("desktop without settings: both multipliers shown", shown(w, "scroll") and shown(w, "sensitivity") and
      not shown(w, "dwell"))
w.close()
c = settings.load(); c["ui"]["more_open"] = "junk"; settings.save(c)
w = window(ONLY_ADVANCED, KDE)
check("only advanced settings: shown directly, no section", shown(w, "debounce") and "Performance" not in w.more)
w.close()
w = window(PLAIN, KDE)
check("nothing more to show: no section", "Performance" not in w.more)
w.close()

# --- one pointer speed on every desktop
def texts(w):
    return [x.text() for x in w.findChildren(A.QLabel) if x.isVisible()]


w = window(FULL, None); go(w, "Pointer")
check("no desktop settings: same two names", {"Pointer speed", "Scroll speed"} <= set(texts(w)), texts(w))
check("...and it says the remap service isn't running", any("remap service is <b>inactive" in t for t in texts(w)))
w.motion_widgets["sensitivity"].set(2.0); w._mark_dirty(); pump(0.8)
from mouseforge import profiles  # noqa: E402
prof = profiles.load(mouse.id, profiles.get_active(mouse.id))
check("...and it's stored as MouseForge's multiplier", prof.get("motion") == {"sensitivity": 2.0}, prof)
check("no note: the multiplier is the slider itself", not w.speed_note.isVisible())
w.close()
KDE.name = "kde-kwin"
w = window(FULL, KDE); go(w, "Pointer")
check("KDE: same two names", {"Pointer speed", "Scroll speed"} <= set(texts(w)), texts(w))
check("KDE: no service banner, nothing here needs it", not any("remap service" in t for t in texts(w)))
check("explanation hidden until asked", not w.speed_how.isVisible())
w.speed_link.linkActivated.emit("how"); pump()
check("...then names the desktop", w.speed_how.isVisible() and "KDE Plasma" in w.speed_how.text(), w.speed_how.text())
w.speed_link.linkActivated.emit("how"); pump()
check("...and hides again", not w.speed_how.isVisible())
check("a hidden multiplier is mentioned", w.speed_note.isVisible() and "2×" in w.speed_note.text(), w.speed_note.text())
w.motion_widgets["sensitivity"].set(1.0); w._mark_dirty(); pump(0.8)
check("...until it's back to 1", not w.speed_note.isVisible())
w.undo(); pump(0.3)
check("...and again after Undo", w.speed_note.isVisible())
w.motion_widgets["sensitivity"].set(1.0); w._mark_dirty(); pump(0.8)
w.close()

# --- the desktop switches between light and dark
w = window(FULL, KDE)
go(w, "Pointer")
was = theme.current().dark
w.tabs.widget(0).setProperty("old", True)
w.ptr_widgets["speed"].set(0.5); w._mark_dirty()      # an edit that hasn't been applied yet
app.setPalette(QPalette(QColor("#f0f0f0" if was else "#202020"))); pump(0.4)
check("the window follows a light/dark switch", theme.current().dark != was and not w.tabs.widget(0).property("old"))
check("links use the accent colour", app.palette().link().color().name() == theme.current().accent)
check("...and stays on the same page", tabs(w)[w.tabs.currentIndex()] == "Pointer" and w.page_title.text() == "Pointer")
check("...and keeps an edit made just before", w.ptr_widgets["speed"].get() == 0.5, w.ptr_widgets["speed"].get())
dlg = QDialog(w); dlg.setModal(True); dlg.show(); pump()
w.tabs.widget(0).setProperty("old", True)
app.setPalette(QPalette(QColor("#202020" if was else "#f0f0f0"))); pump(0.4)
check("an open dialog isn't disturbed", dlg.isVisible() and w.tabs.widget(0).property("old") is True)
dlg.reject(); pump(1.5)
check("...the switch follows once it's closed", theme.current().dark == was and not w.tabs.widget(0).property("old"))
w.really_quit = True
w.close()
check.finish()
