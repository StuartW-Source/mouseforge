"""Left/right-handed toggle: applies to the desktop, saves in the active profile, CLI and tray."""

import contextlib
import io
import os
import sys

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import handedness, profiles, settings  # noqa: E402
from mouseforge.backends.base import Capability  # noqa: E402


class Mouse:
    id, name, group, label = "1234-5678", "Test mouse", "g1", "Test mouse"


class Pointer:
    def __init__(self, keys=("speed", "left_handed")):
        self.keys, self.state, self.calls = keys, {"left_handed": False, "speed": 0.0}, []

    def capabilities(self):
        return [Capability(k, k, "bool", "pointer") for k in self.keys]

    def apply(self, values, only_changed=False):
        self.calls.append(dict(values))
        self.state.update(values)
        return [f"set {k}" for k in values]


class Ctx:
    def __init__(self, pointer=None):
        self.mouse, self.pointer, self.hardware = Mouse(), pointer, None

    def apply(self, settings_, only_changed=False):
        return self.pointer.apply(settings_["pointer"]) if settings_.get("pointer") else []

    def read(self):
        return {"hardware": {}, "pointer": dict(self.pointer.state)}


m = Mouse()
profiles.save(m.id, "Desk", pointer={"speed": 0.3}, buttons={"BTN_SIDE": {"type": "disabled"}})
profiles.set_active(m.id, "Desk")
ctx = Ctx(Pointer())
check("supported only when the desktop offers it", handedness.supported(ctx) and
      not handedness.supported(Ctx(Pointer(keys=("speed",)))) and not handedness.supported(Ctx(None)))
check("starts right-handed", handedness.current(m) is False)
log = handedness.set_left_handed(ctx, True)
saved = profiles.load(m.id, "Desk")
check("applies only that setting to the desktop", ctx.pointer.calls == [{"left_handed": True}], ctx.pointer.calls)
check("saved in the active profile, nothing else touched",
      saved["pointer"] == {"speed": 0.3, "left_handed": True} and saved["buttons"] == {"BTN_SIDE": {"type": "disabled"}}
      and any("Desk" in ln for ln in log), saved)
check("current() reads it back", handedness.current(m) is True)
handedness.set_left_handed(ctx, False)
check("and back to right-handed", handedness.current(m) is False and ctx.pointer.state["left_handed"] is False)
profiles.set_active(m.id, None)
check("no active profile: still applied, nothing saved", handedness.set_left_handed(ctx, True) == ["set left_handed"])
profiles.set_active(m.id, "Desk")
ctx.pointer.state["left_handed"] = False

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli  # noqa: E402

cli._pick = lambda args: m
cli.context_for = lambda mouse: ctx


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main(["hand", *argv])
    return rc, out.getvalue()


check("CLI status", run()[1].strip().endswith("right-handed"))
rc, out = run("toggle")
check("CLI toggle -> left", rc == 0 and "left-handed" in out and ctx.pointer.state["left_handed"] is True)
run("toggle")
check("CLI toggle again -> right", ctx.pointer.state["left_handed"] is False)
run("left")
check("CLI left / right", ctx.pointer.state["left_handed"] is True and run("right") and
      ctx.pointer.state["left_handed"] is False)
cli.context_for = lambda mouse: Ctx(Pointer(keys=("speed",)))
try:
    run("left")
    check("CLI refuses where unsupported", False)
except SystemExit as e:
    check("CLI refuses where unsupported", "can't be set" in str(e.code))

# --- tray -------------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge import osd  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402

shown = []
osd.show = lambda kind, title, body="", force=False: shown.append((kind, title)) or "osd"


class Battery(QObject):
    alert = pyqtSignal(str, str, bool)
    levels = {}


class Widget:
    def __init__(self):
        self.value = None

    def set(self, v):
        self.value = v


class Win(QObject):
    def __init__(self):
        super().__init__()
        self.battery, self.mice, self.ctx, self.lines = Battery(), [m], ctx, []
        self.ptr_widgets, self._loading = {"left_handed": Widget()}, False
        self._base = {"pointer": {"left_handed": None}}

    def say(self, line):
        self.lines.append(line)

    def show(self):
        pass


win = Win()
tray = A.Tray(win)
hand = [a for a in tray.menu.actions() if a.text() == "Left-handed"]
check("tray has a Left-handed toggle per mouse", len(hand) == 1 and hand[0].isCheckable() and not hand[0].isChecked())
hand[0].trigger()
check("tray toggle applies, saves, shows the OSD and updates the open window",
      ctx.pointer.state["left_handed"] is True and handedness.current(m) and
      shown[-1] == ("handed", "Left-handed") and win.ptr_widgets["left_handed"].value is True and not win._loading)
hand = [a for a in tray.menu.actions() if a.text() == "Left-handed"]
check("menu rebuilt with the new state", hand and hand[0].isChecked())
hand[0].trigger()
check("and back", ctx.pointer.state["left_handed"] is False and shown[-1] == ("handed", "Right-handed"))
check("OSD kind exists and is on by default", "handed" in osd.KINDS and osd.KINDS["handed"][1] and
      settings.load() is not None)
check("the window doesn't count it as a change to apply", win._base["pointer"]["left_handed"] is win.ptr_widgets["left_handed"].value)
check.finish()
