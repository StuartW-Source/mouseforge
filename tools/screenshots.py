#!/usr/bin/env python3
"""Regenerate the README screenshots in docs/screenshots/.

Everything shown is demo data: a simulated Glorious mouse, a Razer mouse served by
tools/fake_openrazer.py, demo profiles and rules in a throwaway config directory. Nothing is
read from or written to your real config, and no real device is touched, so the output is the
same on any machine with PyQt6 (and looks best with KDE's Breeze style and icons installed).

    python3 tools/screenshots.py
"""

from __future__ import annotations

import configparser
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="mouseforge-shots-"))
os.environ.update(XDG_CONFIG_HOME=str(TMP / "config"), XDG_STATE_HOME=str(TMP / "state"),
                  QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="2", XDG_CURRENT_DESKTOP="KDE",
                  # KDE's platform plugin (if installed) recolours Breeze's monochrome icons to match the palette
                  QT_QPA_PLATFORMTHEME="kde")

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtGui import QColor, QIcon, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QStyleFactory, QTabWidget  # noqa: E402

GLORIOUS_ID = "258a:2036"


# --------------------------------------------------------------------------- demo data
def write_demo_config():
    from mouseforge import autoswitch, profiles
    from mouseforge.backends.glorious_core2 import GloriousCore2  # noqa: F401
    stages = [{"dpi": 400, "color": "#ffa40d"}, {"dpi": 800, "color": "#26b4ff"}, {"dpi": 1600, "color": "#ff2626"},
              {"dpi": 3200, "color": "#18b30a"}, {"dpi": 6400, "color": "#5500ff"}]
    hw = {"dpi_stages": stages, "active_stage": 2, "polling_rate": 4000, "debounce": 6, "motion_sync": False,
          "onboard_slot": 1}
    ptr = {"speed": 0.0, "accel_profile": "flat", "natural_scroll": False, "left_handed": False,
           "scroll_factor": 1.0, "middle_emulation": False}
    gaming_buttons = {
        "BTN_SIDE": {"type": "sniper", "factor": 0.3},
        "BTN_EXTRA": {"type": "taphold", "tap": {"type": "keys", "keys": ["KEY_LEFTALT", "KEY_RIGHT"]},
                      "hold": {"type": "layer"}},
        "BTN_MIDDLE": {"type": "gesture", "up": {"type": "keys", "keys": ["KEY_LEFTMETA", "KEY_W"]},
                       "down": {"type": "keys", "keys": ["KEY_LEFTMETA", "KEY_D"]},
                       "left": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_LEFTMETA", "KEY_LEFT"]},
                       "right": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_LEFTMETA", "KEY_RIGHT"]}},
        "WHEEL_LEFT": {"type": "keys", "keys": ["KEY_VOLUMEDOWN"]},
        "WHEEL_RIGHT": {"type": "keys", "keys": ["KEY_VOLUMEUP"]},
    }
    gaming_shift = {
        "BTN_LEFT": {"type": "macro", "mode": "repeat", "steps": [{"op": "tap", "keys": ["BTN_LEFT"]},
                                                                   {"op": "wait", "ms": 40}]},
        "BTN_RIGHT": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_LEFTSHIFT", "KEY_M"]},
        "WHEEL_UP": {"type": "keys", "keys": ["KEY_NEXTSONG"]},
        "WHEEL_DOWN": {"type": "keys", "keys": ["KEY_PREVIOUSSONG"]},
        "BTN_MIDDLE": {"type": "dpi", "target": "next"},
    }
    profiles.save(GLORIOUS_ID, "Desktop", device_name="Glorious Model D 2 PRO",
                  hardware=dict(hw, active_stage=2, polling_rate=1000),
                  pointer=dict(ptr, accel_profile="adaptive", speed=0.2),
                  buttons={"BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTALT", "KEY_LEFT"]},
                           "BTN_EXTRA": {"type": "keys", "keys": ["KEY_LEFTALT", "KEY_RIGHT"]}})
    profiles.save(GLORIOUS_ID, "Gaming", device_name="Glorious Model D 2 PRO", hardware=hw, pointer=ptr,
                  buttons=gaming_buttons, buttons_shift=gaming_shift,
                  app_buttons=[{"pattern": "firefox", "field": "class", "buttons": {
                      "BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_W"]},
                      "WHEEL_LEFT": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_LEFTSHIFT", "KEY_TAB"]},
                      "WHEEL_RIGHT": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_TAB"]}}}],
                  chords=[{"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": {"type": "keys", "keys": ["KEY_PLAYPAUSE"]}},
                          {"buttons": ["BTN_LEFT", "BTN_RIGHT"], "action": {"type": "dpi", "target": "next"}}])
    profiles.save(GLORIOUS_ID, "Precision", device_name="Glorious Model D 2 PRO",
                  hardware=dict(hw, active_stage=1), pointer=dict(ptr, speed=-0.3))
    profiles.set_active(GLORIOUS_ID, "Gaming")
    autoswitch.save(GLORIOUS_ID, {"enabled": True, "default": None, "notify": True, "rules": [
        {"field": "steam", "pattern": "*", "name": "Any Steam game", "profile": "Gaming"},
        {"field": "class", "pattern": "org.blender.Blender", "name": "Blender", "profile": "Precision"},
        {"field": "title", "pattern": "*Krita*", "profile": "Precision"},
    ]})
    # a week of battery history: ran down to 12%, charged five days ago, about 3.6% a day since (now 82%)
    from mouseforge import battery_history as bh
    now = time.time()
    charged = now - 5 * 86400
    for i in range(int(6.5 * 48)):
        t = now - 6.5 * 86400 + i * 1800
        if t < charged - 4 * 3600:
            pct, chg = 34 - (t - (now - 6.5 * 86400)) / 86400 * 18, False
        elif t < charged:
            pct, chg = 12 + (t - (charged - 4 * 3600)) / 3600 * 22, True
        else:
            pct, chg = 100 - (t - charged) / 86400 * 3.6, False
        bh.record(GLORIOUS_ID, {"percent": round(min(100, max(1, pct))), "charging": chg}, t)
    # what the write-only Glorious driver "last sent"
    state = TMP / "state" / "mouseforge" / "hardware"
    state.mkdir(parents=True, exist_ok=True)
    (state / "glorious-core2-258a-2036.json").write_text(json.dumps(hw))
    return ptr


def install_demo_devices(ptr_values):
    """Swap detection and the desktop layer for simulated ones."""
    from mouseforge import backends, devices, doctor, focus
    from mouseforge.backends import glorious_core2
    from mouseforge.backends.base import Backend
    from mouseforge.backends.desktop import POINTER_CAPS, Capability
    from mouseforge.gui import app as gui_app

    def node(n, name, keys, rels):
        return devices.EventNode(f"/dev/input/event{n}", f"event{n}", name, set(keys), set(rels))

    btns = range(0x110, 0x115)
    glorious = devices.Mouse(
        vendor=0x258A, product=0x2036, name="Glorious Model D 2 PRO - 4K/8KHz Edition", bus=3, group="demo-glorious",
        events=[node(40, "Glorious Model D 2 PRO - 4K/8KHz Edition", btns, [0, 1, 6, 8, 11, 12])],
        hidraws=[{"path": "/dev/null", "sysname": "hidraw40", "interface": 2,
                  "descriptor": bytes.fromhex("06ffff0900a10109001500250175089540b102c0")}])
    razer = devices.Mouse(vendor=0x1532, product=0x0084, name="Razer DeathAdder V2", bus=3, group="demo-razer",
                          events=[node(41, "Razer DeathAdder V2", btns, [0, 1, 8, 11])])
    devices.detect = lambda include_keyboards=False: [glorious, razer]

    glorious_core2.GloriousCore2.problems = lambda self: []
    glorious_core2.GloriousCore2.battery = lambda self: {"percent": 82, "charging": False, "status": "ok"}
    glorious_core2.GloriousCore2.info = lambda self: {"Model": "Model D 2 PRO 4K/8K", "Firmware": "1.0.15.0"}

    class DemoPointer(Backend):
        role, name, description = "pointer", "kde-kwin", "KDE Plasma / KWin input settings"

        @classmethod
        def probe(cls, mouse):
            return cls(mouse)

        def capabilities(self):
            return list(POINTER_CAPS) + [
                Capability("scroll_factor", "Scroll speed", "float", "pointer", {"min": 0.1, "max": 5.0, "step": 0.1},
                           help="1 is normal speed, 2 is twice as fast."),
                Capability("middle_emulation", "Middle-click emulation (left+right)", "bool", "pointer")]

        def read(self):
            return dict(ptr_values)

    backends.POINTER_BACKENDS[:] = [DemoPointer]
    gui_app.remap_service_state = lambda: "active"
    focus.support = lambda: (True, "KDE Plasma (KWin script)")
    doctor.system_checks = lambda: [
        doctor.Check(doctor.OK, "Can read mouse input (input group)"),
        doctor.Check(doctor.OK, "Can create the virtual remap mouse (/dev/uinput)"),
        doctor.Check(doctor.OK, "MouseForge service running"),
        doctor.Check(doctor.OK, "Per-app profile switching: available", "KDE Plasma (KWin script)")]


# --------------------------------------------------------------------------- look
def kde_palette(scheme: str) -> QPalette | None:
    path = Path("/usr/share/color-schemes") / f"{scheme}.colors"
    if not path.exists():
        return None
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(path)

    def c(section, key):
        r, g, b = (int(x) for x in cp[section][key].split(",")[:3])
        return QColor(r, g, b)

    p = QPalette()
    R = QPalette.ColorRole
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        p.setColor(group, R.Window, c("Colors:Window", "BackgroundNormal"))
        p.setColor(group, R.WindowText, c("Colors:Window", "ForegroundNormal"))
        p.setColor(group, R.Base, c("Colors:View", "BackgroundNormal"))
        p.setColor(group, R.AlternateBase, c("Colors:View", "BackgroundAlternate"))
        p.setColor(group, R.Text, c("Colors:View", "ForegroundNormal"))
        p.setColor(group, R.Button, c("Colors:Button", "BackgroundNormal"))
        p.setColor(group, R.ButtonText, c("Colors:Button", "ForegroundNormal"))
        p.setColor(group, R.Highlight, c("Colors:Selection", "BackgroundNormal"))
        p.setColor(group, R.HighlightedText, c("Colors:Selection", "ForegroundNormal"))
        p.setColor(group, R.ToolTipBase, c("Colors:Tooltip", "BackgroundNormal"))
        p.setColor(group, R.ToolTipText, c("Colors:Tooltip", "ForegroundNormal"))
        p.setColor(group, R.PlaceholderText, c("Colors:View", "ForegroundInactive"))
        p.setColor(group, R.Link, c("Colors:View", "ForegroundLink"))
    dis = QPalette.ColorGroup.Disabled
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(dis, role, c("Colors:View", "ForegroundInactive"))
    for role in (R.Window, R.Base, R.Button):
        p.setColor(dis, role, p.color(QPalette.ColorGroup.Active, role))
    return p


def gaming_action(button):
    from mouseforge import profiles
    return profiles.load(GLORIOUS_ID, "Gaming")["buttons"][button]


def make_gif(app, w):
    """docs/demo.gif: a short tour of the pages and the new button features."""
    frames_dir = TMP / "frames"
    frames_dir.mkdir()
    frames = []

    def frame(hold_s):
        pump(app, 0.3)
        p = frames_dir / f"{len(frames):03d}.png"
        w.grab().save(str(p))
        frames.append((p, hold_s))

    w.device_combo.setCurrentIndex(0)
    pump(app)
    tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
    for tab in ("Performance", "Pointer"):
        w.tabs.setCurrentIndex(tabs.index(tab)); frame(2.0)
    w.tabs.setCurrentIndex(tabs.index("Buttons")); w._set_layer_view(False); frame(2.2)
    w._set_layer_view(True); frame(1.8)
    w._set_app_view(0); frame(2.2)
    w._set_layer_view(False)
    w.tabs.setCurrentIndex(tabs.index("Automation")); frame(2.0)
    w.device_combo.setCurrentIndex(1); pump(app)
    tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
    w.tabs.setCurrentIndex(tabs.index("Lighting")); frame(2.0)
    w.device_combo.setCurrentIndex(0); pump(app)
    concat = frames_dir / "list.txt"
    concat.write_text("".join(f"file '{p}'\nduration {d}\n" for p, d in frames) + f"file '{frames[-1][0]}'\n")
    out = ROOT / "docs" / "demo.gif"
    vf = "scale=760:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=none"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
                    "-vf", vf, "-loop", "0", str(out)], check=True)
    print("wrote", out, f"({out.stat().st_size // 1024} KiB)")


def pump(app, seconds=0.4):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


# --------------------------------------------------------------------------- main
def main():
    dark_only = "--dark-only" in sys.argv
    if not dark_only:
        # Qt caches theme icons per process, so the dark screenshot gets its own process
        subprocess.run([sys.executable, __file__, "--dark-only"], check=True)
    ptr = write_demo_config()
    log = TMP / "razer.log"
    razer = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_openrazer.py"), str(log)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        if razer.stdout.readline().strip() != "ready":
            raise SystemExit("fake OpenRazer daemon didn't start (is a real one running?)")
        install_demo_devices(ptr)
        app = QApplication(sys.argv)
        if "Breeze" in QStyleFactory.keys():
            app.setStyle("Breeze")
        from mouseforge.gui.action_dialog import ActionDialog
        from mouseforge.gui.app import MainWindow
        OUT.mkdir(parents=True, exist_ok=True)

        def shoot(scheme, tab, name, device=0):
            pal = kde_palette(scheme)
            if pal:
                app.setPalette(pal)
            from mouseforge.gui import theme
            theme.apply(app)
            QIcon.setThemeName("breeze-dark" if "Dark" in scheme else "breeze")
            w = MainWindow()
            w.resize(980, 800)

            w.show()
            pump(app, 1.0)
            w.device_combo.setCurrentIndex(device)
            pump(app)
            tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
            w.tabs.setCurrentIndex(tabs.index(tab))
            w.log.clear()
            pump(app)
            w.grab().save(str(OUT / f"{name}.png"))
            print("wrote", OUT / f"{name}.png")
            return w

        if dark_only:
            shoot("BreezeDark", "Performance", "performance-dark")
            return
        shoot("BreezeLight", "Performance", "performance")
        w = shoot("BreezeLight", "Buttons", "buttons")
        w._set_layer_view(True)
        pump(app)
        w.grab().save(str(OUT / "buttons-shift.png"))
        print("wrote", OUT / "buttons-shift.png")
        w._set_app_view(0)
        pump(app)
        w.grab().save(str(OUT / "buttons-app.png"))
        print("wrote", OUT / "buttons-app.png")
        w._set_layer_view(False)
        w._set_buttons_view("list", remember=False)
        pump(app)
        w.grab().save(str(OUT / "buttons-list.png"))
        print("wrote", OUT / "buttons-list.png")
        from mouseforge import apps, steam
        demo = [apps.App("org.blender.Blender", "Blender", "blender"),
                apps.App("org.kde.dolphin", "Dolphin", "system-file-manager"),
                apps.App("firefox", "Firefox", "firefox"), apps.App("org.kde.kate", "Kate", "kate")]
        apps.installed = lambda dirs=None: demo        # never this computer's own apps
        apps.running = lambda found, proc=None: demo[1:3]
        steam.installed_games = lambda roots=None, use_cache=True: []
        w = shoot("BreezeLight", "Automation", "automation")
        from mouseforge.gui.app_picker import AppPicker
        picker = w.findChildren(AppPicker)[0]
        picker.showPopup()
        pump(app)
        picker.view().window().grab().save(str(OUT / "automation-picker.png"))
        print("wrote", OUT / "automation-picker.png")
        picker.hidePopup()
        shoot("BreezeLight", "Pointer", "pointer")
        w = shoot("BreezeLight", "Lighting", "lighting", device=1)

        # action dialog: a macro as a list of steps
        from mouseforge.remap.actions import parse_macro
        QIcon.setThemeName("breeze")
        dlg = ActionDialog(w, "Left button (while shift is held)",
                           {"type": "macro", "mode": "once", "steps": parse_macro(
                               "click left, wait 40, ctrl+a, h, e, l, l, o, wait 80, enter")},
                           ["Desktop", "Gaming", "Precision"], 5, in_layer=True)
        dlg.adjustSize()
        dlg.resize(max(dlg.width(), 560), dlg.height())
        dlg.show()
        pump(app)
        dlg.grab().save(str(OUT / "remap-dialog.png"))
        print("wrote", OUT / "remap-dialog.png")
        dlg.close()
        for name, label, action in (
                ("gesture-dialog", "Middle (wheel click)", gaming_action("BTN_MIDDLE")),
                ("taphold-dialog", "Side button (forward)", gaming_action("BTN_EXTRA"))):
            dlg = ActionDialog(w, label, action, ["Desktop", "Gaming", "Precision"], 5)
            dlg.show()
            dlg.adjustSize()
            dlg.resize(max(dlg.width(), 560), dlg.height())
            pump(app)
            dlg.grab().save(str(OUT / f"{name}.png"))
            print("wrote", OUT / f"{name}.png")
            dlg.close()

        # chord dialog, macro recorder, battery history
        from mouseforge.gui.chord_dialog import ChordDialog
        from mouseforge.gui.macro_recorder import MacroRecordDialog
        dlg = ChordDialog(w, list(w.ctx.mouse.buttons), {"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": {
            "type": "keys", "keys": ["KEY_PLAYPAUSE"]}}, set(), ["Desktop", "Gaming", "Precision"], 5)
        dlg.show(); dlg.adjustSize(); dlg.resize(max(dlg.width(), 560), dlg.height()); pump(app)
        dlg.grab().save(str(OUT / "chord-dialog.png")); print("wrote", OUT / "chord-dialog.png"); dlg.close()
        dlg = MacroRecordDialog(w, devices=[])
        dlg.events = [(0, "KEY_LEFTCTRL", 1), (0.02, "KEY_A", 1), (0.06, "KEY_A", 0), (0.08, "KEY_LEFTCTRL", 0),
                      (0.3, "KEY_LEFTCTRL", 1), (0.32, "KEY_C", 1), (0.36, "KEY_C", 0), (0.38, "KEY_LEFTCTRL", 0),
                      (0.9, "BTN_LEFT", 1), (0.95, "BTN_LEFT", 0), (1.4, "KEY_LEFTCTRL", 1), (1.42, "KEY_V", 1),
                      (1.46, "KEY_V", 0), (1.48, "KEY_LEFTCTRL", 0)]
        dlg._refresh(); dlg._show_state()
        dlg.show(); dlg.adjustSize(); dlg.resize(max(dlg.width(), 560), dlg.height()); pump(app)
        dlg.grab().save(str(OUT / "record-macro.png")); print("wrote", OUT / "record-macro.png"); dlg.close()
        w.device_combo.setCurrentIndex(0); pump(app)
        tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]   # each mouse has its own pages
        w.tabs.setCurrentIndex(tabs.index("Device")); pump(app)
        w.grab().save(str(OUT / "device.png")); print("wrote", OUT / "device.png")

        if "--gif" in sys.argv:
            make_gif(app, w)

        # mouse tester, fed a simulated 4 kHz mouse and a few clicks
        from mouseforge.gui import tester as T
        from mouseforge import hzmeter
        hzmeter.read_sources = lambda mouse: ([], "direct", "Reading the mouse directly.")
        t = T.MouseTester(w, w.ctx.mouse, 800)
        t.source.setText("Reading the mouse directly.")
        stamp = 1000.0
        for _ in range(4000):
            stamp += 1 / 4000
            t.rate.report(stamp)
        for press, release in [(0, .09), (.4, .48), (.9, .97), (1.4, 1.47), (1.49, 1.55)]:
            t.clicks.key(0x110, 1, press)
            t.clicks.key(0x110, 0, release)
        for press, release in [(0, .1), (.6, .7)]:
            t.clicks.key(0x111, 1, press)
            t.clicks.key(0x111, 0, release)
        t.clicks_changed = True
        t.resize(620, 460)
        t.show()
        pump(app, 0.6)
        t.grab().save(str(OUT / "tester.png"))
        t.findChild(QTabWidget).setCurrentIndex(2)
        pump(app)
        t.grab().save(str(OUT / "tester-clicks.png"))
        print("wrote", OUT / "tester.png", OUT / "tester-clicks.png")
        # switch health: a few weeks of saved click tests, the left switch starting to go
        from mouseforge import switch_health
        with t.clicks_lock:
            t.clicks.reset()   # this demo's clicks aren't saved on close
        day, start = 86400, time.time() - 63 * 86400
        for i, (left, bad) in enumerate([(160, 0), (140, 0), (150, 1), (130, 4)]):
            switch_health.record(w.ctx.mouse.id, {0x110: {"clicks": left, "chatter": bad, "min_gap": 0.012},
                                                  0x111: {"clicks": 60, "chatter": 0, "min_gap": None}},
                                 60, now=start + i * 21 * day)
        t._refresh_history()
        t.findChild(QTabWidget).setCurrentIndex(3)
        pump(app)
        t.grab().save(str(OUT / "switch-health.png")); print("wrote", OUT / "switch-health.png")
        t.done(0)

        # sensitivity calculator
        from mouseforge.gui.sens_dialog import SensDialog
        sd = SensDialog(w, 800, 1.0, {"cs2", "apex"})
        sd.game.setCurrentIndex(sd.game.findData("cs2")); sd.sens.setValue(1.2)
        sd.to_game.setCurrentIndex(sd.to_game.findData("valorant"))
        sd.show(); sd.adjustSize(); pump(app)
        sd.grab().save(str(OUT / "sens-calc.png")); print("wrote", OUT / "sens-calc.png"); sd.close()

        # first-run walkthrough: the starter profiles
        from mouseforge.gui.welcome import Welcome
        wd = Welcome(w)
        wd.show()
        for _ in range(3):
            wd.next.click()
        wd.list.setCurrentRow(1)
        pump(app)
        wd.grab().save(str(OUT / "welcome.png")); print("wrote", OUT / "welcome.png"); wd.reject()

        # setup check
        def grab_dialog():
            ds = [d for d in app.topLevelWidgets() if isinstance(d, QDialog) and d.isVisible()]
            for d in ds:
                d.grab().save(str(OUT / "setup-check.png"))
                print("wrote", OUT / "setup-check.png")
                d.reject()
            if not ds:
                QTimer.singleShot(200, grab_dialog)
        QTimer.singleShot(300, grab_dialog)
        w.show_doctor()
    finally:
        razer.terminate()


if __name__ == "__main__":
    main()
