"""Changes apply by themselves: debounce, what is saved and sent, Undo, and retrying when the mouse is away."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QWheelEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import devices, profiles  # noqa: E402
from mouseforge.backends import DeviceContext  # noqa: E402
from mouseforge.backends.base import Backend, BackendError, Capability  # noqa: E402
from mouseforge.gui import app as A  # noqa: E402
from mouseforge.gui import theme  # noqa: E402

check = Checker()

# --- merging
M = profiles.merge_changes
d = M({"hardware": {"a": 1}, "buttons": {"X": 1}}, {"hardware": {"a": 1, "b": 2}}, {"hardware": {"a": 1, "b": 3}})
check("merge stores only what changed", d == {"hardware": {"a": 1, "b": 3}, "buttons": {"X": 1}}, d)
d = M({"buttons": {"X": 1, "Y": 2}, "chords": [1]}, {"buttons": {"X": 1}, "chords": [1]}, {"buttons": {}, "chords": []})
check("merge removes keys and replaces lists", d == {"buttons": {"Y": 2}, "chords": []}, d)
check("merge of no change leaves the data alone", M({"name": "n"}, {"motion": {}}, {"motion": {}}) == {"name": "n"})


# --- a simulated mouse
class FakeHw(Backend):
    name = "fake"
    sent, fail, broken, live = [], "", False, {"dpi_stages": [{"dpi": 800}, {"dpi": 1600}], "active_stage": 1,
                                "polling_rate": 1000, "debounce": 8}

    def capabilities(self):
        if FakeHw.broken:
            raise RuntimeError("driver daemon is gone")
        return [Capability("dpi_stages", "DPI", "dpi_stages", "performance",
                           {"min": 100, "max": 26000, "step": 50, "max_stages": 6}),
                Capability("active_stage", "Stage", "int", "performance", {"min": 1, "max": 6}),
                Capability("polling_rate", "Rate", "choice", "performance",
                           {"options": [(500, "500 Hz"), (1000, "1000 Hz")]}),
                Capability("debounce", "Debounce", "int", "advanced", {"min": 4, "max": 16, "step": 2})]

    def read(self):
        return dict(FakeHw.live)

    def apply(self, values, only_changed=False):
        if FakeHw.fail:
            raise BackendError(FakeHw.fail)
        self.clean(values)
        FakeHw.sent.append(dict(values))
        FakeHw.live.update(values)
        return ["sent"]


class FakePtr(Backend):
    role, name = "pointer", "fakeptr"
    sent, live = [], {"speed": 0.0}

    def capabilities(self):
        return [Capability("speed", "Speed", "float", "pointer", {"min": -1.0, "max": 1.0, "step": 0.05})]

    def read(self):
        return dict(FakePtr.live)

    def apply(self, values, only_changed=False):
        FakePtr.sent.append(dict(values))
        FakePtr.live.update(values)
        return []


mouse = devices.Mouse(vendor=0x1234, product=0xABCD, name="Auto mouse", bus=3, group="auto")
plugged, driver_ready = [mouse], [True]
devices.detect = lambda include_keyboards=False: list(plugged)
A.context_for = lambda m: DeviceContext(mouse=m, hardware=FakeHw(m) if driver_ready[0] else None, pointer=FakePtr(m))
dialogs = []
QMessageBox.question = staticmethod(lambda *a, **k: dialogs.append(a[2]) or QMessageBox.StandardButton.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: dialogs.append(a[2]))
theme.apply(app)
MID = mouse.id


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def prof(name):
    return profiles.load(MID, name) or {}


profiles.save(MID, "Default", hardware={"polling_rate": 500})      # exists, but isn't in use
w = A.MainWindow()
w.show(); pump(0.1)
check("no Save, Apply or Revert button", not any(hasattr(w, n) for n in ("btn_save", "btn_apply", "btn_revert", "apply_bar")))

# --- first change with no profile in use
rate, deb = w.hw_widgets["polling_rate"], w.hw_widgets["debounce"]
deb.set(10)
check("nothing is sent straight away", not FakeHw.sent)
pump(0.2); deb.set(12); pump(0.3)
check("still waiting: the delay restarts with each change", not FakeHw.sent)
pump(0.3)
check("then one write, with only what changed", FakeHw.sent == [{"debounce": 12}], FakeHw.sent)
first = profiles.get_active(MID)
check("an existing 'Default' isn't overwritten", first == "Default (2)" and prof("Default")["hardware"] == {"polling_rate": 500}, first)
check("the change is in the profile in use", prof(first)["hardware"]["debounce"] == 12)
check("toast offers Undo", w.toast.isVisible() and "Applied" in w.toast.text() and "undo" in w.toast.text())
w.undo()
check("Undo: mouse, control and profile are back", FakeHw.live["debounce"] == 8 and deb.get() == 8 and
      prof(first)["hardware"]["debounce"] == 8)

# --- a buttons-only profile stays buttons-only
profiles.save(MID, "Game", buttons={"BTN_SIDE": {"type": "keys", "keys": ["KEY_A"]}})
profiles.save(MID, "Work", hardware={"debounce": 6})
w.switch_profile(w.ctx, "Game"); FakeHw.sent.clear()
w.buttons_map["BTN_EXTRA"] = {"type": "keys", "keys": ["KEY_B"]}; w._mark_dirty(); w.apply()
check("a button change doesn't write or pin hardware settings", not FakeHw.sent and prof("Game")["hardware"] == {}
      and set(prof("Game")["buttons"]) == {"BTN_SIDE", "BTN_EXTRA"}, prof("Game"))
rate.set(500); deb.set(8); w.apply()
check("a hardware change is stored on its own", prof("Game")["hardware"] == {"polling_rate": 500}, prof("Game")["hardware"])
w.undo()
check("Undo leaves no trace in the profile", prof("Game")["hardware"] == {} and FakeHw.live["polling_rate"] == 1000)
w.undo()
check("a second Undo takes back the change before", set(prof("Game")["buttons"]) == {"BTN_SIDE"} and
      "BTN_EXTRA" not in w.buttons_map)
n = len(FakeHw.sent)
rate.set(500); rate.set(1000); w.apply()
check("changing something and back does nothing", len(FakeHw.sent) == n)
w.chord_list.append({"buttons": ["BTN_LEFT", "BTN_SIDE"], "action": {"type": "keys", "keys": ["KEY_C"]}})
w._mark_dirty(); w.apply()
check("chords are saved", len(prof("Game")["chords"]) == 1)
w.undo()
check("...and undone", prof("Game")["chords"] == [] and w.chord_list == [])

# --- the stack
for i in range(25):
    deb.set(4 + 2 * (i % 2)); w.apply()
check("at most 20 steps are kept", len(w._undo) == 20, len(w._undo))
w._undo.clear()
w.undo()
check("Undo with nothing to undo is harmless", "Nothing to undo" in w.toast.text())

# --- pending changes when the profile changes
dialogs.clear()
deb.set(14)
w.switch_profile(w.ctx, "Work")
check("switching keeps a waiting change in the old profile, without asking", prof("Game")["hardware"]["debounce"] == 14
      and not dialogs, (prof("Game"), dialogs))
check("the new profile is applied and untouched", deb.get() == 6 and prof("Work")["hardware"] == {"debounce": 6})
FakeHw.sent.clear()
w.undo()
check("Undo in a profile not in use fixes its file only", prof("Game")["hardware"].get("debounce") == 4 + 2 * (24 % 2)
      and not FakeHw.sent and deb.get() == 6, (prof("Game"), FakeHw.sent))
deb.set(10)
profiles.set_active(MID, "Game")          # the service switched profile meanwhile
w._active_mtime = -1; FakeHw.sent.clear(); w._poll_active()
check("a waiting change goes to the profile that was shown", prof("Work")["hardware"]["debounce"] == 10 and
      profiles.get_active(MID) == "Game" and not FakeHw.sent, FakeHw.sent)
check("...and the window follows the switch", deb.get() != 10)

# --- rename and delete
w._undo.clear(); deb.set(16); w.apply()
QInputDialog.getText = staticmethod(lambda *a, **k: ("Games", True))
w.rename_profile()
w.undo()
check("Undo follows a rename", prof("Games")["hardware"]["debounce"] != 16 and "Game" not in profiles.list_profiles(MID))
deb.set(16); w.apply()
w.delete_profile()
w.undo()
check("Undo never brings back a deleted profile", "Games" not in profiles.list_profiles(MID))

# --- failing to apply
w.switch_profile(w.ctx, "Work"); w._undo.clear(); dialogs.clear()
FakeHw.fail = "mouse <asleep>"
rate.set(500); w.apply()
check("a failed apply: red toast with the reason, no dialog", "not applied" in w.toast.text().lower() and
      "mouse &lt;asleep&gt;" in w.toast.text() and not dialogs and w.toast.isVisible(), w.toast.text())
check("...the toast stays", not w._toast_timer.isActive())
check("...the change stays in the profile", prof("Work")["hardware"]["polling_rate"] == 500 and rate.get() == 500)
check("...and a retry is planned", w._retry_timer.isActive())
FakeHw.sent.clear(); w._retry()
check("a retry that fails waits longer", w._retry_timer.interval() == 10000, w._retry_timer.interval())
deb.set(12); w.apply()
FakeHw.fail = ""
w._retry()
check("a retry sends everything that was missed", FakeHw.live["polling_rate"] == 500 and FakeHw.live["debounce"] == 12
      and not w._unsent and not w._retry_timer.isActive())
check("...and says so", "Applied" in w.toast.text())
FakeHw.fail = "gone"
rate.set(1000); plugged.clear(); w.rescan()
check("unplugged with a change waiting: saved in the profile", prof("Work")["hardware"]["polling_rate"] == 1000)
FakeHw.fail = ""
plugged.append(mouse); driver_ready[0] = False; w.rescan()
check("back, driver not ready: still counted as not applied", MID in w._unsent)
driver_ready[0] = True; w.rescan()
check("back for real: applied and shown", FakeHw.live["polling_rate"] == 1000 and not w._unsent and
      w.hw_widgets["polling_rate"].get() == 1000)

rate, deb = w.hw_widgets["polling_rate"], w.hw_widgets["debounce"]
FakeHw.broken = True
deb.set(10); ok = w.apply()
check("a driver that crashes: no app crash, change kept in the profile", not ok and MID in w._unsent and
      prof("Work")["hardware"]["debounce"] == 10)
FakeHw.broken = False
w._retry()
check("...and sent later", FakeHw.live["debounce"] == 10 and not w._unsent)

# --- send everything
FakeHw.sent.clear(); w.send_all()
check("'Send all settings again' sends every hardware setting", FakeHw.sent and set(FakeHw.sent[-1]) ==
      {"dpi_stages", "active_stage", "polling_rate", "debounce"}, FakeHw.sent)

# --- controls
sp = w.ptr_widgets["speed"].w
w.apply(); FakePtr.sent.clear()
sp.slider.setSliderDown(True); sp.slider.setValue(30); pump(0.6)
check("a slider held down sends nothing", not FakePtr.sent)
sp.slider.setSliderDown(False); pump(0.6)
check("letting go sends one write", FakePtr.sent == [{"speed": 0.5}], FakePtr.sent)
check("typed decimals count once finished", not sp.spin.keyboardTracking())


def wheel(target):
    c = QPointF(target.rect().center())
    QApplication.sendEvent(target, QWheelEvent(c, target.mapToGlobal(c), QPoint(), QPoint(0, -120),
                           Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                           Qt.ScrollPhase.NoScrollPhase, False))


rate, deb = w.hw_widgets["polling_rate"], w.hw_widgets["debounce"]
w.setFocus()
before = (rate.get(), deb.get(), sp.get(), w.dpi_editor.get())
for t in (rate.w, deb.w, sp.slider, sp.spin, w.dpi_editor.rows[0][2]):
    wheel(t)
check("scrolling the page over a control doesn't change it", (rate.get(), deb.get(), sp.get(), w.dpi_editor.get()) == before)

w.activateWindow(); deb.w.setFocus(); pump(0.1); n = deb.get()
wheel(deb.w)
check("the wheel still works on a control you clicked", deb.get() != n, (n, deb.w.hasFocus()))

# --- no mouse: Ctrl+Z must not throw the steps away
w.apply(); steps = len(w._undo)
plugged.clear(); w.rescan(); w.undo()
check("Undo without a mouse keeps the steps", steps and len(w._undo) == steps, (steps, len(w._undo)))
plugged.append(mouse); w.rescan()
deb = w.hw_widgets["debounce"]

# --- closing
deb.set(6); w.apply(); deb.set(4)
w.close()
check("closing the window keeps a waiting change", FakeHw.live["debounce"] == 4 and prof("Work")["hardware"]["debounce"] == 4)
check.finish()
