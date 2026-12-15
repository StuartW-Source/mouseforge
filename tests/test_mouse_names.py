"""Mouse nicknames and the profile loaded when a mouse is connected."""

import contextlib
import io
import os
import sys
import time

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import autoswitch, devices, nicknames, profiles  # noqa: E402

m = devices.Mouse(vendor=0x1234, product=0x5678, name="Glorious Model D 2 PRO - 4K/8KHz Edition", bus=3, group="g1")
other = devices.Mouse(vendor=0x1234, product=0x9999, name="Other Mouse", bus=3, group="g2")
check("no nickname: label is the name", m.label == m.name and nicknames.get(m.id) == "")
check("set: spaces tidied", nicknames.set_nickname(m.id, "  Desk   mouse ") == "Desk mouse" and m.label == "Desk mouse")
check("only that mouse", other.label == "Other Mouse")
check("capped length", len(nicknames.set_nickname(other.id, "x" * 99)) == nicknames.MAX_LEN)
nicknames.set_nickname(other.id, "")
check("cleared", other.label == "Other Mouse" and other.id not in nicknames.load())
check("-d finds a mouse by nickname", devices.find("desk mouse", [other, m]) is m and devices.find("desk", [other, m]) is m
      and devices.find("other", [other, m]) is other)

for full, short in (("Glorious Model D 2 PRO - 4K/8KHz Edition", "Model D 2 PRO"), ("Razer DeathAdder V2", "DeathAdder V2"),
                    ("Logitech G502 HERO Gaming Mouse", "G502 HERO"), ("SteelSeries Rival 3 (Wireless)", "Rival 3"),
                    ("Logitech MX Master 3S", "MX Master 3S"), ("Razer Razer Viper Wireless", "Viper"),
                    # nothing useful would be left: keep what says what it is
                    ("Logitech USB Receiver", "Logitech USB Receiver"), ("Logitech Wireless Mouse", "Logitech Wireless Mouse"),
                    ("USB Optical Mouse", "USB Optical Mouse"), ("Mouse", "Mouse"), ("Razer", "Razer"), ("", "")):
    check(f"short name of '{full}'", nicknames.short_name(full) == short, nicknames.short_name(full))
check("nickname wins over the short name", m.short_label == "Desk mouse" and other.short_label == "Other")

from mouseforge import cli  # noqa: E402

cli._pick = lambda args: m


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main(list(argv))
    return rc, out.getvalue()


check("CLI shows it", "Desk mouse" in run("nickname")[1])
run("nickname", "Travel", "mouse")
check("CLI sets it", nicknames.get(m.id) == "Travel mouse")
run("nickname", "--clear")
check("CLI clears it", nicknames.get(m.id) == "")
nicknames.set_nickname(m.id, "Desk mouse")

# --- profile when connected -----------------------------------------------------------------------
for n in ("Desktop", "Gaming"):
    profiles.save(m.id, n, buttons={})
profiles.set_active(m.id, "Gaming")
check("off by default", autoswitch.load(m.id)["on_connect"] is None)
rc, out = run("rules", "connect", "desktop")
check("CLI: set (name matched case-insensitively)", autoswitch.load(m.id)["on_connect"] == "Desktop")
check("CLI: shown in rules list", "when connected: load 'Desktop'" in run("rules", "list")[1])
try:
    run("rules", "connect", "Nope")
    check("CLI: unknown profile refused", False)
except SystemExit:
    check("CLI: unknown profile refused", True)
profiles.rename(m.id, "Desktop", "Desk")
check("renaming the profile keeps it", autoswitch.load(m.id)["on_connect"] == "Desk")
profiles.rename(m.id, "Desk", "Desktop")

from mouseforge.remap import daemon  # noqa: E402

d = daemon.Daemon()
asked = []
d.switcher.request = lambda mm, p, notify: asked.append((mm.group, p))
d.switcher.intended = lambda mm: profiles.get_active(mm.id) or ""
mice = [m]
daemon.devices.detect = lambda *a, **k: list(mice)
d._sync_hw_events = lambda: None
d._desired = lambda: {}
d.sync(rescan=True)
check("service start (login): loads the connect profile", asked == [("g1", "Desktop")], asked)
d.sync(rescan=True)
check("still connected: nothing again", asked == [("g1", "Desktop")], asked)
mice.clear(); d.sync(rescan=True)
mice.append(m); d.focus = ("steam_app_1", "steam_app_1", "Game", "1")
d.sync(rescan=True)
check("plugged in again: loads it again, and the focused app's rule gets re-checked",
      asked[-1] == ("g1", "Desktop") and len(asked) == 2 and d.focus_at is not None and d.focus_at <= time.monotonic())
autoswitch.save(m.id, {**autoswitch.load(m.id), "on_connect": None})
mice.clear(); d.sync(rescan=True); mice.append(m); d.sync(rescan=True)
check("not set: nothing loaded", len(asked) == 2)
autoswitch.save(m.id, {**autoswitch.load(m.id), "on_connect": "Gone"})
mice.clear(); d.sync(rescan=True); mice.append(m); d.sync(rescan=True)
check("missing profile: skipped", len(asked) == 2)

# --- GUI ------------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.automation import AutomationTab  # noqa: E402

autoswitch.save(m.id, {**autoswitch.load(m.id), "on_connect": "gaming", "notify": False})
p = AutomationTab(m, "active")
check("page shows the connect profile", p.on_connect.currentData() == "Gaming", p.on_connect.currentData())
p.on_connect.setCurrentIndex(p.on_connect.findData("Desktop")); p._save()
saved = autoswitch.load(m.id)
check("page saves it and keeps the other settings", saved["on_connect"] == "Desktop" and saved["notify"] is False, saved)
check.finish()
