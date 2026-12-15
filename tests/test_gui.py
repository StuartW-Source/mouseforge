"""Main window with a simulated Razer (fake OpenRazer daemon) and an unsupported Zowie beside the real mice."""

import os
import shutil
import subprocess
import sys
import tempfile
import time

from _common import private_bus_if_taken, ROOT, Checker, isolate

cfg, _st = isolate()
real_cfg = os.path.expanduser("~/.config/mouseforge")
if os.path.isdir(real_cfg):   # start from a copy of the real profiles so the real mouse looks normal
    shutil.copytree(real_cfg, cfg + "/mouseforge")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
private_bus_if_taken("org.razer")
log = tempfile.mktemp(prefix="mf-razer-calls-")
open(log, "w").close()
fake = subprocess.Popen([sys.executable, str(ROOT / "tools/fake_openrazer.py"), log],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
if fake.stdout.readline().strip() != "ready":
    raise SystemExit("fake OpenRazer daemon didn't start (is a real one running?)")

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import devices  # noqa: E402

# CI machines can expose a virtual pointer (e.g. a hypervisor's): only a desk's real mice count here
real = (lambda include_keyboards=False: []) if os.environ.get("CI") else devices.detect
extra = [devices.Mouse(vendor=0x1532, product=0x0084, name="Razer DeathAdder V2", bus=3, group="fake-razer"),
         devices.Mouse(vendor=0x1AF3, product=0x0001, name="ZOWIE EC2", bus=3, group="fake-zowie"),
         devices.Mouse(vendor=0x1B1C, product=0x1B5E, name="Corsair HARPOON", bus=3, group="fake-corsair")]
devices.detect = lambda include_keyboards=False: real() + extra
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

theme.apply(app)
check = Checker()


def pump(sec=0.5):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


try:
    w = A.MainWindow()
    w.resize(1060, 780)
    w.show()
    pump(1.5)
    tabs = lambda: [w.tabs.tabText(i) for i in range(w.tabs.count())]  # noqa: E731
    n_real = len(real())
    if n_real:   # CI runners have no mice; the simulated ones are then listed first
        check("real mouse first: no Lighting page, has More settings", "Lighting" not in tabs() and "Performance" in w.more,
              tabs())
    check("page title follows the sidebar", w.page_title.text() == tabs()[w.tabs.currentIndex()])
    w.tabs.setCurrentIndex(tabs().index("Buttons")); pump(0.1)
    check("switching page updates the title", w.page_title.text() == "Buttons")
    w.device_combo.setCurrentIndex(n_real); pump()
    check("Razer: Lighting page present", "Lighting" in tabs(), tabs())
    check("Razer: colour + effect controls", {"logo_color", "logo_effect", "scroll_color"} <= set(w.hw_widgets))
    check("Razer: battery pill", "63%" in w.battery_label.text(), w.battery_label.text())
    check("card: short name, full name on hover", w.device_name.full == "DeathAdder V2" and   # .text() has line breaks that depend on the font
          w.device_name.toolTip() == "Razer DeathAdder V2", w.device_name.full)
    check("card: no technical ids; they're on the Device page", not w.device_sub.isVisible() and
          "1532:0084" in w.info_label.text() and "OpenRazer" in w.info_label.text(), w.device_sub.text())
    check("card: a dropdown with several mice", w.device_combo.isVisible() and
          w.device_combo.currentText() == "DeathAdder V2")
    w.hw_widgets["logo_effect"].set("breathing")
    w.hw_widgets["logo_color"].set("#3366ff")
    w._mark_dirty()
    pump(1.0)
    check("a change reaches the device by itself", '["setLogoBreathSingle", [51, 102, 255]]' in open(log).read())
    check("...and a toast offers Undo", w.toast.isVisible() and "undo" in w.toast.text(), w.toast.text())
    w.device_combo.setCurrentIndex(n_real + 1); pump()
    texts = " ".join(lab.text() for lab in w.findChildren(A.QLabel) if lab.isVisible())
    check("Zowie: honest 'no Linux driver' advice", "Zowie" in texts and "buttons" in texts)
    check("Zowie: still gets Pointer and Buttons pages", "Pointer" in tabs() and "Buttons" in tabs())
    check("on-screen display settings present", {"enabled", "style", "dpi", "profile", "sniper", "layer"} <=
          set(getattr(w, "osd_widgets", {})))
    check("multipliers on the Pointer page for any mouse", set(w.motion_widgets) ==
          {"sensitivity", "scroll", "click_lock", "dwell"})
    w.motion_widgets["sensitivity"].set(1.5); w._mark_dirty(); w.apply(); pump(0.2)
    from mouseforge import profiles as P
    zid = w.ctx.mouse.id
    check("multiplier saved to the active profile", (P.load(zid, P.get_active(zid)) or {}).get("motion") ==
          {"sensitivity": 1.5})
    w.learned_buttons.append("KEY_1"); w._fill_buttons()
    rows = [w.btn_table.item(r, 0).text() for r in range(w.btn_table.rowCount())]
    check("detected keyboard-key button gets a row", "Key button (1)" in rows, rows)
    w.app_rules = [{"pattern": "firefox", "field": "class", "buttons": {"BTN_SIDE": {"type": "default"}}}]
    w._set_app_view(0)
    rows = {w.btn_table.item(r, 0).data(A.Qt.ItemDataRole.UserRole): w.btn_table.item(r, 1).text()
            for r in range(w.btn_table.rowCount())}
    check("'In an app' view shows overrides and profile fallbacks",
          w.layer_app.isChecked() and rows.get("BTN_SIDE") == "Normal (not remapped here)" and
          rows.get("KEY_1", "").startswith("Same as profile"), rows)
    check("overrides are collected for saving", w.collect()["app_buttons"] == w.app_rules)
    w._set_layer_view(False)
    from mouseforge.gui.detect import DetectButtonDialog
    dlg = DetectButtonDialog(w, w.ctx.mouse); dlg.show(); pump(0.1)
    check("detect dialog explains when it can't listen", "Can't" in dlg.msg.text(), dlg.msg.text())
    dlg.reject()
    w.device_combo.setCurrentIndex(n_real + 2); pump()
    texts = " ".join(lab.text() for lab in w.findChildren(A.QLabel) if lab.isVisible())
    check("Corsair: points to ckb-next", "ckb-next" in texts, texts[:300])
    w.activity_btn.click(); pump(0.1)
    check("Activity button shows the log", w.log.isVisible())
    menu = w.btn_more.menu()
    check("profile menu has every action", {a.text() for a in menu.actions() if a.text()} >=
          {"Undo last change", "Send all settings again", "Save as new profile…", "Duplicate…", "Rename…", "Share…", "Export to file…",
           "Import (code, link or file)…", "Profile library…", "Delete…"})

    def closer():
        ds = [d for d in app.topLevelWidgets() if isinstance(d, QDialog) and d.isVisible()]
        for d in ds:
            d.reject()
        if not ds:
            QTimer.singleShot(200, closer)
    QTimer.singleShot(200, closer)
    t = time.time()
    w.show_doctor()
    check(f"setup check opens and closes ({time.time() - t:.2f}s)", True)
finally:
    fake.terminate()
check.finish()
