"""Shared helpers for MouseForge's test scripts (plain scripts, no test framework needed).

Every test uses throwaway config/state directories, so your real profiles are never touched.
Tests that create virtual input devices only ever send small back-and-forth movement through
devices the desktop can see; button presses are only sent through devices the test has grabbed.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not os.environ.get("MF_TEST_INSTALLED"):   # set it to test an installed package instead of this tree
    sys.path.insert(0, str(ROOT))


def isolate():
    """Point MouseForge at temporary config/state directories."""
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mf-test-cfg-")
    os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="mf-test-state-")
    return os.environ["XDG_CONFIG_HOME"], os.environ["XDG_STATE_HOME"]


class Checker:
    def __init__(self):
        self.ok = True

    def __call__(self, label, cond, extra=""):
        self.ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"\n     {extra}"), flush=True)

    def finish(self):
        print("ALL PASS" if self.ok else "SOME FAILED", flush=True)
        sys.stderr.flush()
        # Not sys.exit: windows a test left open are then torn down in no particular order, and on
        # Ubuntu 24.04 (PyQt6 6.6) test_apps failed that way after passing every check.
        os._exit(0 if self.ok else 1)


def private_bus_if_taken(name: str):
    """Re-run this test on a private session bus when a real daemon already owns `name`
    (e.g. a real openrazer-daemon), so the test's fake daemon can take the name."""
    import shutil
    if os.environ.get("MF_PRIVATE_BUS") or not shutil.which("dbus-run-session"):
        return
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        owned = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "NameHasOwner", GLib.Variant("(s)", (name,)), None,
                              Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
    except Exception:
        return
    if owned:
        os.environ["MF_PRIVATE_BUS"] = "1"
        sys.stdout.flush()
        os.execvp("dbus-run-session", ["dbus-run-session", "--", sys.executable, *sys.argv])
