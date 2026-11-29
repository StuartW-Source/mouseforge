"""Group membership: input and OpenRazer warnings in every state (simulated, no system changes)."""

import os
import sys

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import grp  # noqa: E402

from mouseforge import devices, doctor, vendors  # noqa: E402

check = Checker()
real_getgrnam, real_getgroups = grp.getgrnam, os.getgroups
FAKE_GID = 54321
me = __import__("pwd").getpwuid(os.getuid()).pw_name


def simulate(state, group="openrazer"):
    """Pretend OpenRazer is installed and the user is 'member' / 'relogin' / 'missing' for `group`."""
    vendors.tool_installed = lambda key: key == "openrazer"
    members = [me] if state in ("member", "relogin") else []

    def getgrnam(name):
        if name == group:
            return grp.struct_group((group, "x", FAKE_GID, members))
        if name in ("openrazer", "plugdev"):
            raise KeyError(name)
        return real_getgrnam(name)
    grp.getgrnam = getgrnam
    os.getgroups = lambda: real_getgroups() + ([FAKE_GID] if state == "member" else [])


simulate("member")
check("member: no warning", vendors.openrazer_access() is None)
simulate("relogin")
a = vendors.openrazer_access()
check("relogin: says to log out and back in", a and a["status"] == "relogin" and "Log out" in a["message"], a)
simulate("missing")
a = vendors.openrazer_access()
check("missing: gives the gpasswd command", a and a["status"] == "missing" and "gpasswd -a $USER openrazer" in a["fix"], a)
simulate("missing", group="plugdev")
a = vendors.openrazer_access()
check("Debian-style 'plugdev' group is recognised", a and a["group"] == "plugdev", a)
vendors.tool_installed = lambda key: False
check("OpenRazer not installed: no group warning", vendors.openrazer_access() is None)

simulate("missing")
razer = devices.Mouse(vendor=0x1532, product=0x0084, name="Razer DeathAdder V2", bus=3, group="r")
adv = vendors.advice(razer)
check("advice for a Razer carries the group problem", adv["access"] and adv["access"]["group"] == "openrazer")
checks = doctor.system_checks()
check("setup check warns about the group",
      any(c.status == doctor.WARN and "openrazer" in c.title and "gpasswd" in c.fix for c in checks),
      [c.title for c in checks])
from mouseforge.backends import context_for  # noqa: E402

ctx = context_for(razer)
mc = doctor.mouse_checks(razer, ctx)
check("per-mouse check blames the group, not 'unsupported model'",
      any("group membership" in c.title for c in mc) and not any("doesn't support" in c.title for c in mc),
      [c.title for c in mc])
check("logitech mouse gets no OpenRazer warning",
      vendors.advice(devices.Mouse(vendor=0x046D, product=0xC08B, name="G502", bus=3, group="l"))["access"] is None)

# GUI banner
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

app = QApplication(sys.argv)
devices.detect = lambda include_keyboards=False: [razer]
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

theme.apply(app)
w = A.MainWindow(); w.show(); app.processEvents()


def banner_text():
    return " ".join(lab.text() for lab in w.findChildren(QLabel) if lab.isVisible())


t = banner_text()
check("missing: Razer banner asks to join the group", "Add yourself to the" in t and "openrazer" in t, t[:300])
check("missing: banner offers the command with a Copy button",
      "gpasswd -a $USER openrazer" in t and any(b.text() == "Copy" and b.isVisible() for b in w.findChildren(QPushButton)))
check("missing: no misleading 'doesn't support this model'", "doesn't support" not in t)
simulate("relogin")
w.rescan(); app.processEvents()
t = banner_text()
check("relogin: banner says to log out and back in, no command", "Log out and back in" in t and "gpasswd" not in t,
      t[:300])
simulate("member")
w.rescan(); app.processEvents()
t = banner_text()
check("member: no group banner", "openrazer" not in t.lower() or "group" not in t)
w.close()
check.finish()
