"""Macro recorder: turning key/button events into steps, live capture, the GUI dialog and the CLI."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge.remap import actions, recorder as R  # noqa: E402


def ev(*spec):
    """ev((ms, 'a', 1), ...) with friendly names -> recorder events."""
    out = []
    for ms, name, v in spec:
        if not name.startswith(("KEY_", "BTN_")):
            name = actions.parse_shortcut(name)[0]
        out.append((ms / 1000, name, v))
    return out


def text(events, **kw):
    return R.record_text(R.clean_events(events), **kw)


# --- conversion -----------------------------------------------------------------------------------
check("quick press + release is a tap", text(ev((0, "a", 1), (60, "a", 0))) == "a")
check("modifier shortcut is one tap", text(ev((0, "ctrl", 1), (40, "c", 1), (90, "c", 0), (120, "ctrl", 0))) == "ctrl+c")
check("pauses become waits, rounded to 10 ms",
      text(ev((0, "a", 1), (50, "a", 0), (300, "b", 1), (340, "b", 0))) == "a, wait 250, b")
check("tiny gaps aren't waits", text(ev((0, "a", 1), (30, "a", 0), (38, "b", 1), (60, "b", 0))) == "a, b")
check("a long hold keeps hold / wait / release",
      text(ev((0, "w", 1), (1200, "w", 0))) == "hold w, wait 1200, release w")
check("overlapping keys stay literal",
      text(ev((0, "a", 1), (40, "b", 1), (80, "a", 0), (120, "b", 0))) ==
      "hold a, wait 40, hold b, wait 40, release a, wait 40, release b")
check("clicks become 'click left'", text(ev((0, "BTN_LEFT", 1), (70, "BTN_LEFT", 0), (200, "BTN_RIGHT", 1),
                                          (260, "BTN_RIGHT", 0))) == "click left, wait 130, click right")
check("timing off: no waits", text(ev((0, "a", 1), (50, "a", 0), (900, "b", 1), (940, "b", 0)), delays=False) == "a, b")
check("timing fixed: same gap everywhere",
      text(ev((0, "a", 1), (50, "a", 0), (900, "b", 1), (940, "b", 0)), delays=False, fixed_ms=40) == "a, wait 40, b")
check("very long pauses are capped at 10 s",
      text(ev((0, "a", 1), (50, "a", 0), (60000, "b", 1), (60050, "b", 0))) == "a, wait 10000, b")

# --- cleaning -------------------------------------------------------------------------------------
raw = ev((0, "BTN_LEFT", 0), (10, "a", 1), (20, "a", 2), (30, "a", 2), (60, "a", 0), (200, "b", 1))
check("drops repeats, the Record click's release and a key still held at the end",
      R.clean_events(raw) == ev((10, "a", 1), (60, "a", 0)), R.clean_events(raw))
stop_click = ev((0, "x", 1), (50, "x", 0), (500, "BTN_LEFT", 1), (560, "BTN_LEFT", 0))
check("drop_last_click removes the Stop button's click",
      R.record_text(R.clean_events(stop_click, drop_last_click=True)) == "x")
check("keyboard only when mouse excluded",
      R.record_text(R.clean_events(ev((0, "BTN_LEFT", 1), (40, "BTN_LEFT", 0), (100, "q", 1), (140, "q", 0)),
                                   include_mouse=False)) == "q")
many = [e for i in range(150) for e in ev((i * 100, "a", 1), (i * 100 + 30, "a", 0))]
steps, cut = R.events_to_steps(R.clean_events(many))
check("long recordings are cut to the step limit, not ending on a wait",
      cut and len(steps) <= actions.MAX_MACRO_STEPS and steps[-1]["op"] != "wait")

# round trip: what we write must parse back to the same steps
sample = ev((0, "ctrl", 1), (20, "shift", 1), (40, "t", 1), (80, "t", 0), (90, "shift", 0), (100, "ctrl", 0),
            (400, "BTN_SIDE", 1), (450, "BTN_SIDE", 0), (700, "space", 1), (1300, "space", 0))
steps, _ = R.events_to_steps(R.clean_events(sample))
check("recorded text parses back to the same steps", actions.parse_macro(actions.format_macro(steps)) == steps,
      actions.format_macro(steps))

# --- live capture ---------------------------------------------------------------------------------
live = os.access("/dev/uinput", os.W_OK)
if not live:   # CI runners can't create virtual input devices
    print("SKIP live checks: /dev/uinput not writable")
else:
    from evdev import InputDevice, UInput, ecodes as e
    ui = UInput({e.EV_KEY: [e.KEY_A, e.KEY_B, e.KEY_ESC, e.KEY_LEFTCTRL, e.BTN_LEFT]}, name="mf-test recorder kbd")
    time.sleep(0.4)
    dev = InputDevice(ui.device)
    dev.grab()   # keep the test's key presses away from the desktop; our own fd still reads them
    stopped = []
    rec = R.Recorder(devices=[dev], on_stop=lambda: stopped.append(True))
    rec.start()
    time.sleep(0.1)

    def key(code, v):
        ui.write(e.EV_KEY, code, v); ui.syn()

    key(e.KEY_LEFTCTRL, 1); time.sleep(0.02); key(e.KEY_A, 1); time.sleep(0.03)
    key(e.KEY_A, 0); key(e.KEY_LEFTCTRL, 0)
    time.sleep(0.3)
    key(e.KEY_B, 1); time.sleep(0.03); key(e.KEY_B, 0)
    time.sleep(0.05)
    key(e.KEY_ESC, 1); key(e.KEY_ESC, 0)
    rec.join(2)
    got = R.record_text(R.clean_events(rec.snapshot()))
    check("live: records a real device and stops on Esc", rec.stopped_by_key and stopped and not rec.is_alive())
    check("live: ctrl+a, pause, b", got.startswith("ctrl+a, wait ") and got.endswith(", b") and
          250 <= int(got.split("wait ")[1].split(",")[0]) <= 400, got)
    ui.close()

    # --- GUI dialog ---------------------------------------------------------------------------------
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    from mouseforge.gui.macro_recorder import MacroRecordDialog

    ui = UInput({e.EV_KEY: [e.KEY_A, e.KEY_ESC, e.BTN_LEFT]}, name="mf-test recorder kbd2")
    time.sleep(0.4)
    dev = InputDevice(ui.device); dev.grab()
    dlg = MacroRecordDialog(devices=[dev])
    dlg.show()
    check("dialog: nothing to use before recording", not dlg.ok.isEnabled())
    dlg.record_btn.click()
    check("dialog: recording state", dlg.rec is not None and "Stop" in dlg.record_btn.text())
    enter = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(dlg.ok, enter)
    check("dialog: Enter while recording doesn't close it", dlg.isVisible() and dlg.result() == 0)
    for _ in range(2):
        key(e.KEY_A, 1); time.sleep(0.03); key(e.KEY_A, 0); time.sleep(0.15)
    key(e.BTN_LEFT, 1); time.sleep(0.03); key(e.BTN_LEFT, 0)   # the click on Stop
    time.sleep(0.15)
    app.processEvents()
    dlg.record_btn.click()   # Stop
    for _ in range(30):
        app.processEvents(); time.sleep(0.02)
        if dlg.rec is None:
            break
    check("dialog: stop button result drops its own click", dlg.result_text().startswith("a, wait ") and
          dlg.result_text().endswith(", a") and "click" not in dlg.result_text(), dlg.result_text())
    check("dialog: result usable after stopping", dlg.ok.isEnabled() and "again" in dlg.record_btn.text())
    dlg.timing.setCurrentIndex(dlg.timing.findData("none"))
    check("dialog: changing timing re-renders the same recording", dlg.result_text() == "a, a")
    dlg.reject()
    ui.close()

    # action dialog hosts the Record button and takes the result
    from mouseforge.gui import action_dialog, macro_recorder
    ad = action_dialog.ActionDialog(None, "Forward", None, ["Default"], 3)
    if True:
        class FakeRec:
            def __init__(self, parent): pass
            def exec(self): return 1
            def result_text(self): return "ctrl+c, wait 80, ctrl+v"
        orig = macro_recorder.MacroRecordDialog
        macro_recorder.MacroRecordDialog = FakeRec
        ad.macro_record.click()
        macro_recorder.MacroRecordDialog = orig
        check("action dialog: Record… fills the steps", ad.macro.toPlainText() == "ctrl+c, wait 80, ctrl+v")

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli  # noqa: E402

try:
    cli.main(["record", "--timing", "soon"])
    check("CLI: bad --timing rejected", False)
except SystemExit as x:
    check("CLI: bad --timing rejected", "--timing" in str(x.code))
try:
    cli.main(["record", "--stop-key", "ctrl+c"])
    check("CLI: multi-key --stop-key rejected", False)
except SystemExit as x:
    check("CLI: multi-key --stop-key rejected", "single key" in str(x.code))
check.finish()
