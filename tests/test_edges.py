"""Edge cases: CLI misuse, odd profile names, broken files, action parsing, GUI profile workflows."""

import json
import os
import subprocess
import sys
import tempfile

from _common import ROOT, Checker, isolate

cfg, st = isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
check = Checker()


def cli(*args):
    r = subprocess.run([sys.executable, "-m", "mouseforge", *args], cwd=ROOT, capture_output=True, text=True,
                       timeout=60, env=dict(os.environ))
    return r.returncode, r.stdout + r.stderr


def no_traceback(label, args, want_rc=None):
    rc, out = cli(*args)
    ok = "Traceback" not in out and (want_rc is None or rc == want_rc)
    check(f"cli {label} -> exit {rc}, no traceback", ok, out[-800:])
    return rc, out


# --- CLI: every command, plus bad input (no mouse needed for most)
no_traceback("--version", ["--version"], 0)
no_traceback("list", ["list"])
no_traceback("list --all", ["list", "--all"])
no_traceback("doctor", ["doctor"])
no_traceback("battery", ["battery"])
no_traceback("rules list", ["rules", "list"])
no_traceback("profile list", ["profile", "list"])
no_traceback("set with no =", ["set", "dpi"])
no_traceback("set unknown key", ["set", "bogus=1"])
no_traceback("set empty DPI", ["set", "dpi="])
no_traceback("set non-numeric DPI", ["set", "dpi=fast"])
no_traceback("set bad colour", ["set", "dpi=800:#zzzzzz"])
no_traceback("map bad action", ["map", "back", "teleport:now"])
no_traceback("map bad shortcut", ["map", "back", "keys:ctrl+nosuchkey"])
no_traceback("map bad macro", ["map", "back", "macro:wait abc"])
no_traceback("map bad sniper", ["map", "back", "sniper:500"])
no_traceback("profile apply missing", ["profile", "apply", "Nope"])
no_traceback("profile show missing", ["profile", "show", "Nope"])
no_traceback("profile delete missing", ["profile", "delete", "Nope"])
no_traceback("profile import missing file", ["profile", "import", "/nonexistent.json"])
bad = tempfile.mktemp(suffix=".json")
open(bad, "w").write("{not json")
no_traceback("profile import corrupt JSON", ["profile", "import", bad])
no_traceback("rules remove out of range", ["rules", "remove", "99"])
no_traceback("rules add missing profile", ["rules", "add", "x*", "Nope"])
no_traceback("debug hz (no movement, 1 s)", ["debug", "hz", "--seconds", "1"])
no_traceback("device selector no match", ["-d", "no-such-mouse", "info"])

# --- profiles module
from mouseforge import profiles  # noqa: E402

dev = "1234:abcd"
weird = "Night / Ünïcode ☾ <b>"
profiles.save(dev, weird, hardware={}, pointer={}, buttons={"BTN_SIDE": {"type": "keys", "keys": ["KEY_A"]}})
check("odd profile name round-trips", weird in profiles.list_profiles(dev), profiles.list_profiles(dev))
check("odd name loads", (profiles.load(dev, weird) or {}).get("buttons", {}).get("BTN_SIDE"))
profiles.save(dev, "Other", hardware={}, pointer={}, buttons={})
try:
    profiles.rename(dev, "Other", weird)
    check("rename onto an existing profile is refused", False)
except ValueError:
    check("rename onto an existing profile is refused", True)
profiles.rename(dev, "Other", "other")     # case-only rename of the same profile is allowed
check("case-only rename works", "other" in profiles.list_profiles(dev), profiles.list_profiles(dev))
profiles.set_active(dev, weird)
profiles.delete(dev, weird)
check("deleting the active profile clears 'active'", profiles.get_active(dev) is None)
open(os.path.join(cfg, "mouseforge/active.json"), "w").write("{broken")
check("corrupt active.json is tolerated", profiles.get_active(dev) is None)
os.makedirs(os.path.join(cfg, "mouseforge/profiles/1234-abcd"), exist_ok=True)
open(os.path.join(cfg, "mouseforge/profiles/1234-abcd/junk.json"), "w").write("[1, 2")
check("a corrupt profile file doesn't break listing", "other" in profiles.list_profiles(dev))
check("neighbour() with one profile wraps to itself", profiles.neighbour(dev, 1) in profiles.list_profiles(dev))
out = profiles.export_profile(dev, "other", tempfile.mkdtemp() + "/share")
check("export adds the .mouseforge.json suffix", str(out).endswith(".mouseforge.json"), out)
name, notes = profiles.import_profile(dev, out)
check("import of own export gets a unique name", name == "other (2)", name)
open(bad, "w").write(json.dumps({"name": "x", "buttons": ["not", "a", "dict"]}))
try:
    profiles.import_profile(dev, bad)
    check("malformed buttons in an import are rejected", False)
except ValueError:
    check("malformed buttons in an import are rejected", True)

# --- actions
from mouseforge.remap import actions  # noqa: E402

for spec in ("default", "disabled", "button:middle", "keys:ctrl+shift+t", "scroll:left", "command:true", "profile:next",
             "dpi:prev", "sniper:30", "layer", "macro:ctrl+c, wait 10", "macro-repeat:click left, wait 40",
             "macro-toggle:hold w, wait 1000"):
    a = actions.parse_cli_action(spec)
    check(f"action '{spec}' parses and describes", isinstance(actions.describe(a), str) and a["type"])
for spec in ("scroll:diagonal", "sniper:0", "macro:", "keys:", "warp:9"):
    try:
        actions.parse_cli_action(spec)
        check(f"bad action '{spec}' rejected", False)
    except ValueError:
        check(f"bad action '{spec}' rejected", True)
try:
    actions.parse_macro(", ".join(["a"] * 201))
    check("macro step limit enforced", False)
except ValueError:
    check("macro step limit enforced", True)

# --- GUI profile workflows with dialogs answered automatically
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import devices  # noqa: E402

fake = devices.Mouse(vendor=0x1234, product=0xABCD, name="Edge test mouse", bus=3, group="edge")
devices.detect = lambda include_keyboards=False: [fake]
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

theme.apply(app)
answers = {"text": ("Gaming", True)}
QInputDialog.getText = staticmethod(lambda *a, **k: answers["text"])
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: check("unexpected warning dialog", False, a[2] if len(a) > 2 else a))
w = A.MainWindow()
w.show(); app.processEvents()
check("window builds for a mouse with no drivers", w.tabs.count() >= 3)
w.save_profile_as(); app.processEvents()
check("Save as creates and activates the profile", profiles.get_active(fake.id) == "Gaming")
check("switcher: labelled, no star", w.profile_label.text() == "Profile:" and w.profile_combo.currentText() == "Gaming")
check("one mouse: no mouse dropdown", not w.device_combo.isVisible())
profiles.set_active(fake.id, None); w._refresh_profiles()
check("no profile in use: the switcher doesn't claim one", w.profile_combo.currentData() is None and
      not w.btn_delete.isEnabled() and w.profile_combo.isEnabled(), w.profile_combo.currentText())
profiles.set_active(fake.id, "gaming"); w._refresh_profiles()
check("the profile in use is found whatever its capitals", w.profile_combo.currentText() == "Gaming")
profiles.set_active(fake.id, "Gaming"); w._refresh_profiles()
w.device_name.setText("An extremely long nickname for a mouse!! " * 3); app.processEvents()
check("a long name stays on two lines", w.device_name.text().endswith("…") and
      w.device_name.height() <= 2 * w.device_name.fontMetrics().lineSpacing() + 4, w.device_name.text())
w.device_name.setText("x" * 40); app.processEvents()
check("...also without spaces", w.device_name.text().endswith("…"), w.device_name.text())
twin = devices.Mouse(vendor=0x1234, product=0xABCE, name="Edge test mouse - Wired", bus=3, group="edge2")
devices.detect = lambda include_keyboards=False: [fake, twin]
w.rescan(); app.processEvents()
check("two mice with the same short name are told apart", w.device_combo.isVisible() and
      [w.device_combo.itemText(i) for i in range(2)] == [fake.name, twin.name])
devices.detect = lambda include_keyboards=False: [fake]
w.rescan(); app.processEvents()
answers["text"] = ("Gaming copy", True)
w.duplicate_profile(); app.processEvents()
check("Duplicate", "Gaming copy" in profiles.list_profiles(fake.id))
answers["text"] = ("Game time", True)
w.profile_combo.setCurrentIndex(w.profile_combo.findData("Gaming"))
w.rename_profile(); app.processEvents()
check("Rename keeps it active", profiles.get_active(fake.id) == "Game time")
w.buttons_map["BTN_SIDE"] = {"type": "sniper", "factor": 0.4}
w._mark_dirty()
w.apply(); app.processEvents()
check("button change saved to the active profile",
      profiles.load(fake.id, "Game time")["buttons"].get("BTN_SIDE", {}).get("type") == "sniper")
w.profile_combo.setCurrentIndex(w.profile_combo.findData("Gaming copy"))
w._profile_selected(0); app.processEvents()
check("switching profile shows its (empty) buttons", "BTN_SIDE" not in w.buttons_map)
w.delete_profile(); app.processEvents()
check("Delete", "Gaming copy" not in profiles.list_profiles(fake.id))
w.load_current(); app.processEvents()
check("Reloading with no active profile doesn't crash", True)
tray = A.Tray(w)
tray.rebuild(); app.processEvents()
check("tray menu lists the profiles", any(act.text() == "Game time" for act in tray.menu.actions()))
tray.cycle(); app.processEvents()
check("tray 'next profile' switches", profiles.get_active(fake.id) is not None)
w.close()

# no mouse at all
devices.detect = lambda include_keyboards=False: []
w2 = A.MainWindow(); w2.show(); app.processEvents()
check("window with no mouse: no pages, clear message", w2.tabs.count() == 0 and "No mouse" in w2.device_name.text())
t2 = A.Tray(w2); t2.rebuild(); t2.cycle(); t2.update_battery(); app.processEvents()
check("tray with no mouse doesn't crash", True)
w2.show_tester(); w2.apply(); w2.undo(); w2.send_all(); app.processEvents()
check("buttons that need a mouse are harmless without one", True)

# Python <= 3.12's argparse leaves optional positionals empty when an option comes first
# (`rules add --steam silksong RL`) and reports their values as unrecognized: the CLI puts them back.
from mouseforge import cli as _cli  # noqa: E402
_p = _cli.build_parser()
_a = _p.parse_args(["rules", "add", "--steam"])           # what old Python ends up with...
_rest = _cli._fill_positionals(_p, _a, ["silksong", "RL"])  # ...plus these as "unrecognized"
check("old-Python CLI: positionals after an option are put back",
      _rest == [] and _a.pattern == "silksong" and _a.profile == "RL" and _a.steam, vars(_a))
_a = _p.parse_args(["hand", "--notify"])
check("old-Python CLI: a positional with a default and choices", _cli._fill_positionals(_p, _a, ["left"]) == []
      and _a.op == "left" and _a.notify)
_a = _p.parse_args(["sens", "--dpi", "800", "cs2"])
check("old-Python CLI: typed values are converted", _cli._fill_positionals(_p, _a, ["1.5"]) == [] and _a.sens == 1.5)
_a = _p.parse_args(["hand", "--notify"])
check("old-Python CLI: real leftovers stay unrecognized", _cli._fill_positionals(_p, _a, ["left", "extra"]) == ["extra"])
check.finish()
