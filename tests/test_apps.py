"""Choosing apps for automation rules: installed and running apps, presets, the picker and rule rows,
and the warning when an app's window turns out to have another name."""

import os
import sys
import tempfile
from pathlib import Path

from _common import Checker, isolate

isolate()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
check = Checker()
from mouseforge import apps, autoswitch, devices, profiles, steam  # noqa: E402

base = Path(tempfile.mkdtemp(prefix="mf-apps-"))
user, system = base / "user", base / "system"


def entry(d, file, name, exec_, extra=""):
    p = d / file
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_}\nIcon=x\n{extra}\n"
                 "[Desktop Action new]\nName=New Window\nExec=other --new\n")


entry(system, "firefox.desktop", "Firefox", "/usr/lib/firefox/firefox %u", "StartupWMClass=firefox")
entry(system, "org.kde.dolphin.desktop", "Dolphin", "dolphin %u")
entry(system, "hidden.desktop", "Hidden", "hidden", "NoDisplay=true")
entry(system, "gone.desktop", "Gone", "gone")
entry(user, "gone.desktop", "Gone", "gone", "Hidden=true")          # the user removed it from their menu
entry(system, "kde/sub.desktop", "Sub", "env FOO=1 subapp")
entry(system, "chromium.desktop", "Chromium", "chromium %U")
entry(user, "mail-web.desktop", "Mail web app", "chromium --app-id=abc")
entry(system, "pytool.desktop", "Py tool", "python3 /opt/pytool/run.py")
entry(system, "org.x.Flat.desktop", "Flat", "/usr/bin/flatpak run --command=flat org.x.Flat")
entry(user, "game.desktop", "Some game", "steam steam://rungameid/570")
entry(system, "mouseforge.desktop", "MouseForge", "mouseforge gui")
(system / "broken.desktop").write_bytes(b"\xff\xfe no sections here")
(system / "noexec.desktop").write_text("[Desktop Entry]\nType=Application\nName=No exec\n")

found = apps.installed([user, system])
ids = {a.id: a for a in found}
check("installed: names sorted; hidden, removed, broken, Steam shortcuts and MouseForge left out",
      [a.name for a in found] == ["Chromium", "Dolphin", "Firefox", "Flat", "Mail web app", "Py tool", "Sub"],
      [a.name for a in found])
check("installed: the entry's own program, not an action's or env's",
      ids["firefox"].program == "firefox" and ids["kde-sub"].program == "subapp", ids)

# --- running ---------------------------------------------------------------------------------------
proc = base / "proc"


def process(pid, argv, cgroup="0::/user.slice/session-2.scope"):
    (proc / str(pid)).mkdir(parents=True)
    (proc / str(pid) / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")
    (proc / str(pid) / "cgroup").write_text(cgroup + "\n")


S = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
process(10, ["/usr/lib/firefox/firefox"])
process(11, ["dolphin"], S + "app-org.kde.dolphin@94e32d63.service")
process(12, ["bwrap"], S + "app-flatpak-org.x.Flat-3634065217.scope")
process(13, ["/usr/bin/python3", "/usr/bin/something"])
process(14, ["/usr/bin/chromium"])
got = [a.name for a in apps.running(found, proc)]
check("running: by program, by systemd scope and Flatpak; web apps and Python tools don't tag along",
      got == ["Chromium", "Dolphin", "Firefox", "Flat"], got)
for scope, want in (("app-org.kde.dolphin@94e3.service", "org.kde.dolphin"),
                    ("app-flatpak-org.x.Flat-363.scope", "org.x.Flat"),
                    ("app-gnome-org.gnome.Nautilus-4411.scope", "org.gnome.Nautilus"),
                    ("app-menu.kando.Kando-2040.scope", "menu.kando.Kando"),
                    ("app-workshop\\x2dlauncher@autostart.service", "workshop-launcher"),
                    ("session-2.scope", "")):
    check(f"scope {scope} -> {want or 'nothing'}", apps.app_id_from_cgroup(S + scope) == want,
          apps.app_id_from_cgroup(S + scope))

# --- patterns and corrections ------------------------------------------------------------------------
check("pattern: StartupWMClass, else the desktop id",
      apps.pattern_for(ids["firefox"], []) == "firefox" and
      apps.pattern_for(ids["org.kde.dolphin"], []) == "org.kde.dolphin")
seen = [{"class": "org.mozilla.firefox", "name": "Navigator", "title": "x", "app": "firefox"}]
check("pattern: the window name seen before wins", apps.pattern_for(ids["firefox"], seen) == "org.mozilla.firefox")
rule = {"field": "class", "pattern": "firefox", "name": "Firefox", "profile": "A"}
check("correction: app seen under another window name", apps.correction(rule, seen, found) == "org.mozilla.firefox")
check("correction: none when the rule matched a window of the app",
      apps.correction(rule, seen + [{"class": "firefox", "name": "", "title": "", "app": "firefox"}], found) == "")
check("correction: none when the app was never seen, or the pattern was typed",
      apps.correction(rule, [], found) == "" and
      apps.correction({"field": "class", "pattern": "firefox"}, seen, found) == "")
autoswitch.record_recent("Navi", "navi", "t", app="firefox")
check("recent windows remember their app", autoswitch.recent_windows()[0].get("app") == "firefox")
autoswitch.record_recent("Other", "other", "t")
autoswitch.record_recent("Navi", "navi", "t2")
check("...also when seen later without a pid", autoswitch.recent_windows()[0].get("app") == "firefox")
paths_recent = autoswitch.RECENT_FILE
paths_recent.unlink()

presets = {p.label: p.rule for p in apps.PRESETS}
m = lambda label, cls, appid="": autoswitch.match_rule(presets[label], cls, "", "", appid)  # noqa: E731
check("preset: any Steam game", m("Any Steam game", "anything", "570") and not m("Any Steam game", "firefox"))
check("preset: any Proton game", m("Any Proton game", "steam_app_default") and not m("Any Proton game", "steam"))
check("preset: any Windows program", m("Any Windows program", "Notepad.EXE") and not m("Any Windows program", "kate"))

# --- the tab -----------------------------------------------------------------------------------------
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.automation import AutomationTab  # noqa: E402

apps.installed = lambda dirs=None: found
apps.running = lambda a, proc=None: [ids["org.kde.dolphin"]]
steam.installed_games = lambda roots=None, use_cache=True: [{"appid": "570", "name": "Dota 2", "installdir": ""}]
mouse = devices.Mouse(0x1234, 0x9999, "Apps Mouse", 3)
for n in ("Desktop", "Gaming"):
    profiles.save(mouse.id, n, hardware={})
autoswitch.record_recent("kitty", "kitty", "~ : fish")
tab = AutomationTab(mouse, "active")
tab.show()
rules = lambda: autoswitch.load(mouse.id)["rules"]  # noqa: E731
cell = lambda r: tab.table.cellWidget(r, 1)  # noqa: E731


def choose(picker, text):
    picker.fill()
    i = next(i for i in range(picker.count()) if picker.itemText(i) == text)
    picker.setCurrentIndex(i)
    picker.activated.emit(i)


tab._add_rule({"field": "class", "pattern": "", "profile": ""})
cell(0).fill()
texts = [cell(0).itemText(i) for i in range(cell(0).count())]
check("picker: sections in order", [t for t in texts if t in (
    "Suggestions", "Open now", "Used recently", "Steam games", "Installed apps")] ==
      ["Suggestions", "Open now", "Used recently", "Steam games", "Installed apps"], texts)
check("picker: section headings can't be chosen",
      not cell(0).model().item(texts.index("Open now")).flags() & Qt.ItemFlag.ItemIsSelectable)
check("picker: opening it doesn't change the rule", rules()[0]["pattern"] == "" and cell(0).currentText() == "")
choose(cell(0), "Firefox")
check("picker: an app sets the pattern and keeps its name",
      rules()[0] == {"field": "class", "pattern": "firefox", "name": "Firefox", "profile": "Desktop"}, rules())
check("picker: the row shows the name, the tooltip the pattern",
      cell(0).currentText() == "Firefox" and "firefox" in cell(0).toolTip())
tab.refresh()
check("picker: name survives a reload", cell(0).currentText() == "Firefox" and tab._collect()["rules"] == rules())
cell(0).fill()
check("picker: refilling the list keeps the choice", cell(0).currentText() == "Firefox" and
      tab._collect()["rules"] == rules())

edit = cell(0).lineEdit()
tab.activateWindow(); QTest.qWaitForWindowActive(tab)
edit.setFocus(); app.processEvents()
check("picker: editing shows the pattern", edit.text() == "firefox", edit.text())
edit.clearFocus(); app.processEvents()
check("picker: leaving it unchanged shows the name again", edit.text() == "Firefox" and
      rules()[0].get("name") == "Firefox", (edit.text(), rules()))
edit.setFocus(); app.processEvents(); edit.selectAll()
QTest.keyClicks(edit, "*code*"); edit.clearFocus(); app.processEvents()
check("picker: a typed pattern replaces the app and drops its name",
      rules()[0] == {"field": "class", "pattern": "*code*", "profile": "Desktop"}, rules())

choose(cell(0), "Window title contains…")
check("picker: title preset switches the row to titles, cursor between the stars",
      tab.table.cellWidget(0, 0).currentData() == "title" and cell(0).lineEdit().text() == "**" and
      cell(0).lineEdit().cursorPosition() == 1, (cell(0).lineEdit().text(), cell(0).lineEdit().cursorPosition()))
check("picker: an unfilled title pattern matches nothing", rules()[0]["pattern"] == "", rules())
choose(cell(0), "Any Steam game")
check("picker: a Steam preset switches the row to Steam",
      rules()[0] == {"field": "steam", "pattern": "*", "name": "Any Steam game", "profile": "Desktop"}, rules())
tab._add_rule({"field": "title", "pattern": "x", "profile": "Gaming"})
choose(cell(1), "Dota 2")
check("picker: a Steam game from the library; the row keeps its profile",
      rules()[1] == {"field": "steam", "pattern": "570", "name": "Dota 2", "profile": "Gaming"}, rules())
tab._add_rule({"field": "title", "pattern": "x", "profile": "Gaming"})
choose(cell(2), "Any Proton game")
check("picker: an app preset switches a title row back to apps",
      rules()[2]["field"] == "class" and rules()[2]["pattern"] == "steam_app_*", rules())

# --- wrong window name ---------------------------------------------------------------------------------
autoswitch.save(mouse.id, {**autoswitch.load(mouse.id), "rules": [rule | {"profile": "Gaming"}]})
tab.refresh()
check("warning: none before the app was seen", not tab.fix_buttons())
autoswitch.record_recent("org.mozilla.firefox", "Navigator", "x", app="firefox")
tab.refresh()
fixes = tab.fix_buttons()
check("warning: shown once its window had another name",
      len(fixes) == 1 and "org.mozilla.firefox" in fixes[0].toolTip(), [f.toolTip() for f in fixes])
fixes[0].click()
check("warning: one click uses the real name, and the warning goes",
      rules()[0] == {"field": "class", "pattern": "org.mozilla.firefox", "name": "Firefox", "profile": "Gaming"} and
      not tab.fix_buttons(), rules())
check.finish()
