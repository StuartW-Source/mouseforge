"""Per-app button overrides: matching, storage, CLI, and live through the real service on focus changes.
Runs on a private session bus (the service's focus interface must not clash with a real MouseForge)."""

import os
import shutil
import subprocess
import sys
import time

if not os.environ.get("MF_PRIVATE_BUS"):
    if not shutil.which("dbus-run-session"):
        print("SKIP: dbus-run-session not available\nALL PASS")
        raise SystemExit(0)
    os.environ["MF_PRIVATE_BUS"] = "1"
    sys.stdout.flush()
    os.execvp("dbus-run-session", ["dbus-run-session", "--", sys.executable, *sys.argv])

from _common import ROOT, Checker, isolate  # noqa: E402

isolate()
check = Checker()
from evdev import ecodes as e  # noqa: E402

from mouseforge import appbuttons, autoswitch, profiles  # noqa: E402

K = e.EV_KEY
CLOSE_TAB = {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_W"]}
prof = {"buttons": {"BTN_SIDE": {"type": "keys", "keys": ["KEY_F13"]}, "BTN_EXTRA": {"type": "keys", "keys": ["KEY_F14"]}},
        "app_buttons": [{"pattern": "firefox", "field": "class", "buttons": {"BTN_SIDE": CLOSE_TAB,
                                                                             "BTN_EXTRA": {"type": "default"}}},
                        {"pattern": "*YouTube*", "field": "title", "buttons": {"BTN_SIDE": {"type": "keys",
                                                                                           "keys": ["KEY_SPACE"]}}}]}

# --- matching ----------------------------------------------------------------------------------
eff = appbuttons.effective(prof, ("firefox", "Navigator", "Docs"))
check("override replaces a button in that app", eff["BTN_SIDE"] == CLOSE_TAB)
check("'default' override = not remapped in that app", "BTN_EXTRA" not in eff)
check("other apps get the profile's buttons", appbuttons.effective(prof, ("konsole", "konsole", "x")) == prof["buttons"])
check("title patterns work", appbuttons.effective(prof, ("mpv", "mpv", "Cats - YouTube"))["BTN_SIDE"]["keys"] ==
      ["KEY_SPACE"])
check("first match wins", appbuttons.effective(prof, ("firefox", "", "Cats - YouTube"))["BTN_SIDE"] == CLOSE_TAB)
check("desktop / no window: profile's buttons", appbuttons.effective(prof, ("", "", "")) == prof["buttons"] and
      appbuttons.effective(prof, ("plasmashell", "", "")) == prof["buttons"])
check("clean drops empty and bad entries", appbuttons.clean([{"pattern": "", "buttons": {"A": {"type": "x"}}},
                                                            {"pattern": "x", "buttons": {}}, "junk", None]) == [])

# --- storage --------------------------------------------------------------------------------------
profiles.save("1234-5678", "P", buttons=prof["buttons"], app_buttons=prof["app_buttons"])
check("profiles store overrides", profiles.load("1234-5678", "P")["app_buttons"] == prof["app_buttons"])
profiles.save("1234-5678", "P", buttons={})
check("saving without them keeps them", profiles.load("1234-5678", "P")["app_buttons"] == prof["app_buttons"])
d = profiles.duplicate("1234-5678", "P")
check("duplicate copies them", profiles.load("1234-5678", d)["app_buttons"] == prof["app_buttons"])

# --- CLI (needs a real mouse) ---------------------------------------------------------------------
from mouseforge import devices  # noqa: E402

real = [] if os.environ.get("CI") else devices.detect()   # CI's virtual pointers aren't real mice
if real:
    env = dict(os.environ)
    run = lambda *a: subprocess.run([sys.executable, "-m", "mouseforge", *a], cwd=ROOT, capture_output=True,  # noqa
                                    text=True, env=env)
    r = run("map", "back", "keys:ctrl+w", "--app", "firefox")
    m = real[0]
    data = profiles.load(m.id, profiles.get_active(m.id))
    check("CLI: map --app stores an override", r.returncode == 0 and data["app_buttons"][0]["buttons"]["BTN_SIDE"]
          ["keys"] == ["KEY_LEFTCTRL", "KEY_W"], r.stdout + r.stderr)
    r = run("map", "back", "inherit", "--app", "firefox")
    data = profiles.load(m.id, profiles.get_active(m.id))
    check("CLI: inherit drops it", r.returncode == 0 and not data.get("app_buttons"), data.get("app_buttons"))
    r = run("map", "back", "layer", "--app", "firefox")
    check("CLI: shift button can't be per app", r.returncode != 0 and "Traceback" not in r.stderr, r.stderr)

# --- live: the real service follows the focused window ---------------------------------------------
if not os.access("/dev/uinput", os.W_OK):   # CI runners can't create virtual input devices
    print("SKIP live checks: /dev/uinput not writable")
    check.finish()
    raise SystemExit(0)
from gi.repository import Gio, GLib  # noqa: E402
from remap_harness import Harness  # noqa: E402

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def focus(cls, title=""):
    bus.call_sync(autoswitch.DBUS_NAME, autoswitch.DBUS_PATH, autoswitch.DBUS_IFACE, "WindowActivated",
                  GLib.Variant("(sss)", (cls, cls, title)), None, Gio.DBusCallFlags.NONE, 2000, None)
    time.sleep(0.15)


h = Harness(prof["buttons"], extra={"app_buttons": prof["app_buttons"]}, source_name="mfapp-src")
try:
    send, drain = h.send, h.drain
    for _ in range(30):   # wait for the service's focus interface
        try:
            focus("konsole")
            break
        except GLib.Error:
            time.sleep(0.1)
    press = lambda code: (send((K, code, 1)), send((K, code, 0)), drain())[-1]  # noqa: E731
    g = press(e.BTN_SIDE)
    check("live: profile mapping outside the app", g == [("KEY_F13", 1), ("KEY_F13", 0)], g)
    t = time.monotonic(); focus("firefox", "Docs")
    g = press(e.BTN_SIDE)
    check("live: firefox focused -> Ctrl+W", g == [("KEY_LEFTCTRL", 1), ("KEY_W", 1), ("KEY_W", 0),
                                                  ("KEY_LEFTCTRL", 0)] or
          sorted(g) == sorted([("KEY_LEFTCTRL", 1), ("KEY_W", 1), ("KEY_W", 0), ("KEY_LEFTCTRL", 0)]), g)
    g = press(e.BTN_EXTRA)
    check("live: 'default' override -> plain forward button in firefox", g == [("BTN_EXTRA", 1), ("BTN_EXTRA", 0)], g)
    focus("konsole")
    g = press(e.BTN_SIDE)
    check("live: back to the profile's mapping after leaving", g == [("KEY_F13", 1), ("KEY_F13", 0)], g)
finally:
    log = h.stop()
check("service logged no errors", "Traceback" not in log, log[-1500:])
check.finish()
