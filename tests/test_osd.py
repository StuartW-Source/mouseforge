"""On-screen display: Plasma OSD when present, a replacing notification otherwise, settings respected.
Runs on a private session bus so nothing pops up on the real desktop."""

import json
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

from _common import Checker, isolate  # noqa: E402

isolate()
check = Checker()
from mouseforge import osd, settings  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
log = os.path.join(os.environ["XDG_CONFIG_HOME"], "osd-calls.log")


def services(*which):
    open(log, "w").close()
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "fake_osd_services.py"), log, *which],
                         stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    time.sleep(0.2)
    return p


def calls():
    return [json.loads(x) for x in open(log) if x.strip()]


def set_osd(**kw):
    c = settings.load(); c["osd"].update(kw); settings.save(c)


svc = services("plasma", "notifications")
try:
    check("defaults: DPI and profile on, sniper and layer off",
          osd.enabled("dpi") and osd.enabled("profile") and not osd.enabled("sniper") and not osd.enabled("layer"))
    how = osd.show("dpi", "1600 DPI", "Stage 2 of 4")
    c = calls()
    check("KDE: uses Plasma's own OSD", how == "osd" and c and c[-1]["method"] == "showText", c)
    check("OSD text has value and detail", c[-1]["args"][1] == "1600 DPI  ·  Stage 2 of 4", c)
    check("sniper is off by default: nothing shown", osd.show("sniper", "Sniper 30%") == "off")
    set_osd(sniper=True)
    check("sniper shown once enabled", osd.show("sniper", "Sniper 30%") == "osd")
    set_osd(style="notification")
    n0 = len(calls())
    osd.show("dpi", "800 DPI", "Stage 1 of 4"); osd.show("dpi", "1600 DPI", "Stage 2 of 4")
    nc = [x for x in calls()[n0:] if x["method"] == "Notify"]
    check("notification style: transient notifications", len(nc) == 2 and "transient" in nc[0]["args"][6], nc)
    check("second notification replaces the first", nc[0]["args"][1] == 0 and nc[1]["args"][1] != 0, nc)
    set_osd(enabled=False)
    n0 = len(calls())
    check("master switch off: nothing shown", osd.show("profile", "Profile: Work") == "off" and len(calls()) == n0)
    check("errors still shown when off", osd.show("error", "DPI change unavailable", force=True) != "off")
    set_osd(enabled=True, style="auto")
finally:
    svc.terminate(); svc.wait()

svc = services("notifications")   # GNOME, Hyprland, Sway...: no Plasma
try:
    how = osd.show("profile", "Profile: Gaming", "Mouse")
    c = calls()
    check("no Plasma: falls back to a notification", how == "notification" and c[-1]["method"] == "Notify", c)
finally:
    svc.terminate(); svc.wait()

# CLI
r = subprocess.run([sys.executable, "-m", "mouseforge", "osd", "layer", "on"], capture_output=True, text=True,
                   cwd=os.path.dirname(HERE))
check("CLI: `osd layer on` saves", r.returncode == 0 and settings.load()["osd"]["layer"] is True, r.stderr)
r = subprocess.run([sys.executable, "-m", "mouseforge", "osd", "bogus"], capture_output=True, text=True,
                   cwd=os.path.dirname(HERE))
check("CLI: bad argument gives usage, no traceback", r.returncode != 0 and "usage" in r.stderr and
      "Traceback" not in r.stderr, r.stderr)
check.finish()
