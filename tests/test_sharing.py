"""Sharing profiles: share codes, links, files, the library, the command safety review, CLI and dialogs."""

import io
import json
import os
import sys
import tempfile
import time
import urllib.error

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import profiles, sharing  # noqa: E402

DEV = "1234-5678"
CMD = {"type": "command", "command": "rm -rf ~/stuff"}
prof = {"name": "Shared", "device": "aaaa-bbbb", "device_name": "Other mouse", "hardware": {"dpi_stages": [800]},
        "pointer": {"speed": 0.2},
        "buttons": {"BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]}, "BTN_EXTRA": CMD,
                    "BTN_MIDDLE": {"type": "taphold", "tap": CMD, "hold": {"type": "layer"}}},
        "buttons_shift": {"WHEEL_UP": {"type": "gesture", "up": CMD, "down": {"type": "keys", "keys": ["KEY_A"]}}},
        "app_buttons": [{"pattern": "firefox", "field": "class", "buttons": {"BTN_SIDE": CMD}}],
        "chords": [{"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": CMD},
                   {"buttons": ["BTN_LEFT", "BTN_RIGHT"], "action": {"type": "keys", "keys": ["KEY_MUTE"]}}]}

# --- codes --------------------------------------------------------------------------------------
code = sharing.encode(prof)
check("share code: prefixed, one line, round-trips", code.startswith("mouseforge:1:") and "\n" not in code and
      sharing.decode(code) == prof)
check("code survives being pasted with text and line breaks around it",
      sharing.decode(f"here you go:\n{code[:40]}\n{code[40:]}  enjoy") == prof)
for bad, words in ((code[:-12], "damaged"), ("hello", "isn't a MouseForge share code"),
                   (sharing.CODE_PREFIX + "eJwLycxLBQAAAP__", "damaged")):
    try:
        sharing.decode(bad)
        check(f"bad code refused ({words})", False)
    except sharing.ShareError as e:
        check(f"bad code refused ({words})", words in str(e), e)
import base64, zlib  # noqa: E401,E402
bomb = sharing.CODE_PREFIX + base64.urlsafe_b64encode(zlib.compress(b" " * (2 * sharing.MAX_BYTES))).decode()
try:
    sharing.decode(bomb)
    check("oversized code refused without unpacking it all", False)
except sharing.ShareError as e:
    check("oversized code refused without unpacking it all", "too large" in str(e))

# --- review -------------------------------------------------------------------------------------
cmds = sharing.commands(prof)
check("finds every command, nested ones too", len(cmds) == 5 and all(c == CMD["command"] for _w, c in cmds), cmds)
clean = sharing.strip_commands(prof)
check("stripping removes them all and keeps the rest",
      sharing.commands(clean) == [] and "BTN_EXTRA" not in clean["buttons"] and
      clean["buttons"]["BTN_MIDDLE"] == {"type": "taphold", "hold": {"type": "layer"}} and
      clean["buttons_shift"]["WHEEL_UP"] == {"type": "gesture", "down": {"type": "keys", "keys": ["KEY_A"]}} and
      clean["app_buttons"][0]["buttons"] == {} and len(clean["chords"]) == 1 and
      prof["buttons"]["BTN_EXTRA"] == CMD, clean)
lines = sharing.summary(prof, DEV)
check("summary mentions the other mouse and the contents",
      "Other mouse" in lines[0] and any("chords" in ln and "shift layer" in ln for ln in lines), lines)

# --- importing ------------------------------------------------------------------------------------
name, notes = profiles.import_data(DEV, prof)
saved = profiles.load(DEV, name)
check("import drops commands by default and says so", name == "Shared" and sharing.commands(saved) == [] and
      any("command" in n for n in notes) and any("Other mouse" in n for n in notes), notes)
name2, _ = profiles.import_data(DEV, prof, keep_commands=True)
check("keep_commands keeps them, under a new name", name2 == "Shared (2)" and
      len(sharing.commands(profiles.load(DEV, name2))) >= 4)
f = tempfile.mkdtemp() + "/p.mouseforge.json"
json.dump({"mouseforge_profile": 1, **prof}, open(f, "w"))
n3, _ = profiles.import_profile(DEV, f)
check("file import is reviewed the same way", sharing.commands(profiles.load(DEV, n3)) == [])
codefile = tempfile.mkdtemp() + "/code.txt"
open(codefile, "w").write(code)
check("a file holding a share code works", sharing.load_source(codefile) == prof)

# --- links ----------------------------------------------------------------------------------------
check("GitHub page and Gist links become raw links",
      sharing.raw_url("https://github.com/a/b/blob/main/x.json") == "https://raw.githubusercontent.com/a/b/main/x.json"
      and sharing.raw_url("https://gist.github.com/a/0123abcd") == "https://gist.githubusercontent.com/a/0123abcd/raw")
asked = []


def fake_open(body=b"", status=None, size=None):
    def opener(req, timeout=None):
        asked.append(req.full_url)
        if status:
            raise urllib.error.HTTPError(req.full_url, status, "Not Found", {}, None)
        return io.BytesIO(body if size is None else b"x" * size)
    return opener


check("https link to a JSON profile", sharing.load_source("https://example.com/p.json",
                                                         fake_open(json.dumps(prof).encode())) == prof)
check("https link to a page holding a code", sharing.load_source("https://example.com/post",
                                                                 fake_open(f"<p>{code}</p>".encode())) == prof)
for src, opener, words in (("http://example.com/p.json", fake_open(), "only https"),
                           ("https://example.com/missing", fake_open(status=404), "404"),
                           ("https://example.com/big", fake_open(size=sharing.MAX_BYTES + 10), "too large"),
                           ("https://example.com/x", fake_open(b"<html>nope</html>"), "isn't a MouseForge"),
                           ("just words", None, "not a share code")):
    try:
        sharing.load_source(src, opener)
        check(f"refused: {words}", False)
    except sharing.ShareError as e:
        check(f"refused: {words}", words in str(e), e)

# --- library --------------------------------------------------------------------------------------
entries, online = sharing.library_index(online=False)
check("bundled library has profiles, all usable on any mouse", len(entries) >= 5 and not online and
      sharing.for_device(entries, DEV) == entries)
ok = True
for e in entries:
    d = sharing.library_profile(e, online=False)
    ok &= sharing.commands(d) == [] and d.get("device") == "*" and bool(d.get("buttons"))
    profiles.import_data(DEV, d)
check("every library profile loads, has no commands, and imports", ok)
idx = {"profiles": [{"file": "new.json", "name": "New one", "devices": ["*"]},
                    {"file": "../../etc/passwd", "name": "Sneaky", "devices": ["9999-0000"]}]}
online_entries, was_online = sharing.library_index(urlopen=fake_open(json.dumps(idx).encode()))
check("online index used when reachable", was_online and [e["name"] for e in online_entries] == ["New one", "Sneaky"])
check("entries for other mice filtered out", [e["name"] for e in sharing.for_device(online_entries, DEV)] == ["New one"])
asked.clear()
try:
    sharing.library_profile(online_entries[1], True, fake_open(status=404))
except sharing.ShareError:
    pass
check("library file names can't climb out of the library folder", asked and asked[-1].endswith("/library/passwd"),
      asked)
check("offline: falls back to the bundled copy", sharing.library_index(urlopen=fake_open(status=500))[1] is False)

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli  # noqa: E402


class M:
    id, name = DEV, "Test mouse"
    buttons = [("BTN_LEFT", "Left"), ("BTN_SIDE", "Back")]


cli._pick = lambda args: M()
import contextlib  # noqa: E402
out = io.StringIO()
with contextlib.redirect_stdout(out):
    cli.main(["profile", "share", "Shared"])
check("CLI share prints a code that decodes", sharing.decode(out.getvalue()).get("name") == "Shared")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = cli.main(["profile", "import", code, "From code"])
check("CLI import of a code lists the commands and leaves them out",
      rc == 0 and "rm -rf" in out.getvalue() and "--allow-commands" in out.getvalue() and
      sharing.commands(profiles.load(DEV, "From code")) == [], out.getvalue())
with contextlib.redirect_stdout(io.StringIO()):
    cli.main(["profile", "import", code, "Trusted", "--allow-commands"])
check("CLI --allow-commands keeps them", sharing.commands(profiles.load(DEV, "Trusted")) != [])
sharing.LIBRARY_URL = "https://127.0.0.1:9/none/"   # unreachable: offline copy
out = io.StringIO()
with contextlib.redirect_stdout(out):
    cli.main(["profile", "library"])
    cli.main(["profile", "library", "2", "Media here"])
check("CLI library lists and installs by number", "Media control" in out.getvalue() and
      profiles.load(DEV, "Media here") is not None, out.getvalue()[-300:])

# --- dialogs --------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.share_dialog import ImportDialog, ShareDialog  # noqa: E402


def wait(cond, secs=3):
    end = time.monotonic() + secs
    while time.monotonic() < end and not cond():
        app.processEvents(); time.sleep(0.01)
    return cond()


sd = ShareDialog(None, DEV, "Media here")
sd._copy()
check("share dialog copies the code", QApplication.clipboard().text() == sd.code and
      sharing.decode(sd.code)["name"] == "Media here")
d = ImportDialog(None, DEV, "Test mouse", source=code)
check("import dialog: loads a pasted code in the background", wait(lambda: d.data is not None))
check("import dialog: commands shown, unticked, name made unique",
      not d.cmd_box.isHidden() and "rm -rf" in d.cmd_box.text() and not d.keep_cmds.isChecked() and
      d.name.text() == profiles.unique_name(DEV, "Shared"))
d.name.setText("From dialog"); d._import()
check("import dialog: saves without commands", d.result_name == "From dialog" and
      sharing.commands(profiles.load(DEV, "From dialog")) == [])
d = ImportDialog(None, DEV, "Test mouse", source="https://example.com/x", urlopen=fake_open(status=404))
check("import dialog: a failed link shows the reason and can't import",
      wait(lambda: "404" in d.preview.text()) and not d.ok.isEnabled())
lib = ImportDialog(None, DEV, "Test mouse", library=True, urlopen=fake_open(status=503))
check("library dialog: offline copy listed", wait(lambda: lib.list.count() >= 5) and "offline" in lib.lib_status.text())
check("library dialog: first profile previewed", wait(lambda: lib.data is not None) and lib.ok.isEnabled() and
      lib.cmd_box.isHidden())
check.finish()
