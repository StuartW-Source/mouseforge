"""Game-aware profiles: reading the Steam library, telling which game a window is, rules and overrides
that match games by name, the service's focus handling, the CLI and the Automation tab."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import appbuttons, autoswitch, devices, profiles, steam  # noqa: E402

# --- a fake Steam install with a second library drive --------------------------------------------
base = Path(tempfile.mkdtemp(prefix="mf-steam-"))
root, drive = base / "Steam", base / "drive/SteamLibrary"


def manifest(lib, appid, name, installdir=None):
    (lib / "steamapps").mkdir(parents=True, exist_ok=True)
    (lib / "steamapps" / f"appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"Universe"\t\t"1"\n\t"name"\t\t"{name}"\n'
        f'\t"installdir"\t\t"{installdir or name}"\n\t"UserConfig"\n\t{{\n\t\t"language"\t\t"english"\n\t}}\n}}\n')


manifest(root, 252950, "Rocket League", "rocketleague")
manifest(root, 1493710, "Proton Experimental")
manifest(root, 1628350, "Steam Linux Runtime 3.0 (sniper)")
manifest(root, 228980, "Steamworks Common Redistributables")
manifest(drive, 367520, "Hollow Knight")
manifest(drive, 1030300, "Hollow Knight: Silksong")
manifest(drive, 570, 'Dota \\"2\\"')   # escaped quotes survive
(root / "steamapps/libraryfolders.vdf").write_text(
    f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{root}"\n\t\t"apps"\n\t\t{{\n\t\t\t"252950"\t\t"1"\n\t\t}}\n\t}}\n'
    f'\t"1"\n\t{{\n\t\t"path"\t\t"{drive}"\n\t}}\n\t// a comment\n}}\n')
ROOTS = [root, base / "missing"]

check("VDF: nested keys and escapes", steam.parse_vdf('"a"{"b"{"c" "d \\"q\\""}}') == {"a": {"b": {"c": 'd "q"'}}})
check("library folders: main install + extra drive", len(steam.library_dirs(ROOTS)) == 2)
games = steam.installed_games(ROOTS)
check("installed games: both drives, by name, runtimes/Proton left out",
      [g["name"] for g in games] == ['Dota "2"', "Hollow Knight", "Hollow Knight: Silksong", "Rocket League"],
      [g["name"] for g in games])
check("game name lookup", steam.game_name("252950", ROOTS) == "Rocket League" and
      steam.game_name("999", ROOTS) == "Steam app 999")
check("find: exact name beats partial", steam.find("hollow knight", ROOTS) == ("367520", "Hollow Knight"))
check("find: partial, app id, any", steam.find("rocket", ROOTS) == ("252950", "Rocket League") and
      steam.find("570", ROOTS)[0] == "570" and steam.find("any", ROOTS) == ("*", "Any Steam game"))
for q, words in (("knight:", "Silksong"), ("zelda", "no installed")):
    try:
        r = steam.find(q, ROOTS)
        check(f"find {q!r}", q == "knight:" and r[0] == "1030300")
    except ValueError as e:
        check(f"find {q!r}: clear error", words in str(e), e)
try:
    steam.find("o", ROOTS)
    check("find: ambiguous refused", False)
except ValueError as e:
    check("find: ambiguous refused with the candidates", "matches" in str(e) and "Rocket League" in str(e))

# --- which game is a window? ----------------------------------------------------------------------
proc = base / "proc"
for pid, env in ((101, {"SteamAppId": "252950", "HOME": "/x"}), (102, {"SteamGameId": "12345678901234567890"}),
                 (103, {"SteamAppId": "0", "STEAM_COMPAT_APP_ID": "367520"}), (104, {"PATH": "/bin"})):
    (proc / str(pid)).mkdir(parents=True)
    (proc / str(pid) / "environ").write_bytes(b"\0".join(f"{k}={v}".encode() for k, v in env.items()) + b"\0")
check("Proton game recognised from its window class", steam.appid_for("steam_app_570", "steam_app_570") == "570")
check("native game recognised from its process", steam.appid_for("RocketLeague", "", 101, proc) == "252950")
check("non-Steam shortcut ids ignored", steam.appid_for("x", "", 102, proc) == "")
check("Proton's compat id used when SteamAppId is 0", steam.appid_for("x", "", 103, proc) == "367520")
check("ordinary apps and vanished processes aren't games",
      steam.appid_for("firefox", "", 104, proc) == "" and steam.appid_for("firefox", "", 999, proc) == "" and
      steam.appid_for("firefox") == "" and steam.appid_for("steam_app_0") == "")

# --- rules and per-app buttons ----------------------------------------------------------------------
cfg = {"rules": [{"field": "steam", "pattern": "252950", "name": "Rocket League", "profile": "RL"},
                 {"field": "steam", "pattern": "*", "profile": "Games"},
                 {"field": "class", "pattern": "firefox", "profile": "Web"}]}
check("rule: specific game", autoswitch.matching_profile(cfg, "RocketLeague", "", "Rocket League", "252950") == "RL")
check("rule: any Steam game", autoswitch.matching_profile(cfg, "steam_app_570", "", "Dota", "570") == "Games")
check("rule: not a game -> other rules", autoswitch.matching_profile(cfg, "firefox", "", "x", "") == "Web" and
      autoswitch.matching_profile(cfg, "konsole", "", "x") is None)
check("rule labels", steam.rule_label(cfg["rules"][0]) == "Rocket League" and
      steam.rule_label(cfg["rules"][1]) == "Any Steam game")
ab = appbuttons.clean([{"pattern": "252950", "field": "steam", "name": "Rocket League",
                        "buttons": {"BTN_SIDE": {"type": "disabled"}}}])
check("per-app buttons keep Steam entries", ab == [{"pattern": "252950", "field": "steam", "buttons":
                                                    {"BTN_SIDE": {"type": "disabled"}}, "name": "Rocket League"}], ab)
check("per-app buttons match the focused game", appbuttons.matching(ab, ("RocketLeague", "", "t", "252950")) and
      not appbuttons.matching(ab, ("RocketLeague", "", "t")) and not appbuttons.matching(ab, ("x", "", "t", "570")))

# --- KWin script / D-Bus --------------------------------------------------------------------------
check("KWin script sends the window's pid", "WindowFocused" in autoswitch.KWIN_SCRIPT and
      "w.pid" in autoswitch.KWIN_SCRIPT)
from gi.repository import Gio  # noqa: E402
node = Gio.DBusNodeInfo.new_for_xml(autoswitch.DBUS_XML)
check("D-Bus interface has the old and new methods",
      {m.name for m in node.interfaces[0].methods} == {"WindowActivated", "WindowFocused"})

# --- the service: focus with a pid -> game rule -> profile switch ---------------------------------
from mouseforge.remap import daemon  # noqa: E402

mouse = devices.Mouse(vendor=0x1234, product=0x5678, name="Test mouse", bus=3, group="g")
for n in ("Desk", "RL"):
    profiles.save(mouse.id, n, buttons={})
profiles.set_active(mouse.id, "Desk") if hasattr(profiles, "set_active") else None
autoswitch.save(mouse.id, {"enabled": True, "default": None, "notify": False,
                           "rules": [{"field": "steam", "pattern": "252950", "name": "Rocket League", "profile": "RL"}]})
game = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"],
                        env={**os.environ, "SteamAppId": "252950"})
time.sleep(0.2)
d = daemon.Daemon()
d.mice = [mouse]
asked = []
d.switcher.request = lambda m, p, notify: asked.append(p)
d.switcher.intended = lambda m: asked[-1] if asked else "Desk"
d.on_focus("RocketLeague", "RocketLeague", "Rocket League", game.pid)
check("service: focus with pid finds the game", d.focus == ("RocketLeague", "RocketLeague", "Rocket League", "252950"),
      d.focus)
check("service: recent list remembers it's a Steam game", autoswitch.recent_windows()[0].get("steam") == "252950")
d._evaluate_focus()
check("service: game rule switches profile", asked == ["RL"], asked)
d.on_focus("konsole", "konsole", "~", os.getpid())
d._evaluate_focus()
check("service: leaving the game goes back", asked == ["RL", "Desk"], asked)
d.on_focus("RocketLeague", "RocketLeague", "Rocket League", game.pid)
d._evaluate_focus()
d.on_focus("mouseforge", "mouseforge", "MouseForge", os.getpid())   # alt-tab from the game to MouseForge
d._evaluate_focus()
check("service: tabbing to MouseForge's own window leaves the game too", asked == ["RL", "Desk", "RL", "Desk"], asked)
check("MouseForge isn't offered as an app to make rules for",
      all(r.get("class") != "mouseforge" for r in autoswitch.recent_windows()))
check("short-lived popups (KRunner) still don't switch", autoswitch.is_ignored("org.kde.krunner"))
d.on_focus("RocketLeague", "RocketLeague", "Rocket League")   # old KWin script: no pid
check("service: works without a pid too (just no game match)", d.focus[3] == "")
game.kill()

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli  # noqa: E402

steam.STEAM_ROOTS[:] = ROOTS
steam._cache = None
cli._pick = lambda args: mouse
out_rc = cli.main(["rules", "add", "--steam", "silksong", "RL"])
r = autoswitch.load(mouse.id)["rules"][-1]
check("CLI: rules add --steam by name", out_rc == 0 and r == {"field": "steam", "pattern": "1030300",
                                                              "name": "Hollow Knight: Silksong", "profile": "RL"}, r)
try:
    cli.main(["rules", "add", "--steam", "zelda", "RL"])
    check("CLI: unknown game refused", False)
except SystemExit as e:
    check("CLI: unknown game refused", "no installed Steam game" in str(e.code))
check("CLI: rules games lists the library", cli.main(["rules", "games"]) == 0)

# --- Automation tab -------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication, QComboBox  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.app_picker import AppPicker  # noqa: E402
from mouseforge.gui.automation import AutomationTab  # noqa: E402

tab = AutomationTab(mouse, "active")
rows = tab.table.rowCount()
check("tab: Steam rules show a game picker with the game's name",
      isinstance(tab.table.cellWidget(0, 1), QComboBox) and tab.table.cellWidget(0, 1).currentText() == "Rocket League")
tab._add_rule({"field": "class", "pattern": "", "profile": "RL"})
picker = tab.table.cellWidget(rows, 1)
picker.fill()
texts = [picker.itemText(i) for i in range(picker.count())]
check("tab: the list has Any Steam game, recently played and installed games",
      "Any Steam game" in texts and "Hollow Knight" in texts and texts.count("Rocket League") == 2, texts)
picker.activated.emit(texts.index("Hollow Knight"))
saved = autoswitch.load(mouse.id)["rules"]
check("tab: picking a game adds and saves the rule",
      tab.table.rowCount() == rows + 1 and saved[-1]["pattern"] == "367520" and saved[-1]["name"] == "Hollow Knight",
      saved[-1])
field = tab.table.cellWidget(rows, 0)
field.setCurrentIndex(field.findData("class")); tab._field_changed(field)
check("tab: switching a row to 'App' gives the app list", isinstance(tab.table.cellWidget(rows, 1), AppPicker))
field.setCurrentIndex(field.findData("steam")); tab._field_changed(field)
check("tab: and back to 'Steam game' gives the picker (Any by default)",
      not isinstance(tab.table.cellWidget(rows, 1), AppPicker) and autoswitch.load(mouse.id)["rules"][-1]["pattern"] == "*")
autoswitch.save(mouse.id, {**autoswitch.load(mouse.id), "rules": [
    {"field": "steam", "pattern": "4242", "name": "Uninstalled Game", "profile": "RL"}]})
tab.refresh()
check("tab: a rule for an uninstalled game keeps its name",
      tab.table.cellWidget(0, 1).currentText() == "Uninstalled Game (not installed)" and
      tab._collect()["rules"][0] == {"field": "steam", "pattern": "4242", "name": "Uninstalled Game", "profile": "RL"})
check.finish()
