"""Macro editor: keyboard layouts, steps as rows, reordering, the text view and Record."""

import os
import sys
from pathlib import Path

from _common import Checker, isolate

cfg, _ = isolate()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
for k in ("XKB_DEFAULT_LAYOUT", "XKB_DEFAULT_VARIANT"):
    os.environ.pop(k, None)
from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QWheelEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

app = QApplication(sys.argv)
from mouseforge import keyboard, settings  # noqa: E402
from mouseforge.gui import theme  # noqa: E402
from mouseforge.gui.action_dialog import ActionDialog  # noqa: E402
from mouseforge.gui.macro_editor import MacroSteps, rows_from  # noqa: E402
from mouseforge.remap import actions  # noqa: E402

check = Checker()
theme.apply(app)

# --- keyboard layout
os.environ["XDG_CURRENT_DESKTOP"] = "KDE"
rc = Path(os.environ["XDG_CONFIG_HOME"]) / "kxkbrc"
rc.write_text("[Layout]\nLayoutList=de,us\nVariantList=nodeadkeys,\nUse=true\n")
os.environ["XKB_DEFAULT_LAYOUT"] = "gb"
check("KDE's own layout wins, also over the environment", keyboard.layout() == ("de", "nodeadkeys"), keyboard.layout())
del os.environ["XKB_DEFAULT_LAYOUT"]
rc.write_text("[Layout]\nLayoutList=de\nUse=false\n")
keyboard.SYSTEM_FILES = [Path(cfg) / "kb"]
(Path(cfg) / "kb").write_text('XKBLAYOUT="fr"\n')
check("not used by KDE: the system's", keyboard.layout() == ("fr", ""), keyboard.layout())
(Path(cfg) / "kb").write_text('  Option "XkbLayout" "gb,us"\n')
check("X11 config file format", keyboard.layout() == ("gb", ""), keyboard.layout())
(Path(cfg) / "kb").unlink()
check("nothing set: us", keyboard.layout() == ("us", ""))
os.environ["XKB_DEFAULT_LAYOUT"] = "gb"
S = "KEY_LEFTSHIFT"
us, gb = keyboard.char_keys("us", ""), keyboard.char_keys("gb", "")
check("us: letters, digits, symbols", us["a"] == ["KEY_A"] and us["A"] == [S, "KEY_A"] and us["1"] == ["KEY_1"] and
      us["@"] == [S, "KEY_2"] and us[" "] == ["KEY_SPACE"], us)
check("built-in us table covers ASCII", all(chr(c) in keyboard.US for c in range(32, 127)))
if keyboard.available():
    check("gb: @ and \" are swapped", gb["@"] == [S, "KEY_APOSTROPHE"] and gb['"'] == [S, "KEY_2"], gb.get("@"))
    check("gb: £ and AltGr's €", gb["£"] == [S, "KEY_3"] and gb["€"] == ["KEY_RIGHTALT", "KEY_4"], gb.get("€"))
    check("built-in us table agrees with the library", all(us[ch] == k for ch, k in keyboard.US.items()),
          {ch: (us.get(ch), k) for ch, k in keyboard.US.items() if us.get(ch) != k})
    check("unknown layout falls back", keyboard.char_keys("nonsense", "")["@"] == [S, "KEY_2"])

# --- steps <-> rows
P = actions.parse_macro
rows = rows_from(P("ctrl+c, wait 50, click left, hold shift, a, release shift, h, shift+i, x"), us)
check("rows: one per step, typed characters joined", rows == [
    ("keys", "ctrl+c"), ("wait", 50), ("click", "BTN_LEFT"), ("down", "shift"), ("keys", "a"), ("up", "shift"),
    ("text", "hIx")], rows)
check("only spaces aren't shown as text", [k for k, _v in rows_from(P("space, space"), us)] == ["keys", "keys"])
tricky = [{"op": "down", "keys": ["BTN_LEFT"]}, {"op": "up", "keys": ["BTN_LEFT"]}, {"op": "tap", "keys": ["BTN_TASK"]},
          {"op": "tap", "keys": ["KEY_SLEEP"]}, {"op": "tap", "keys": [S, "KEY_EQUAL"]}, {"op": "wait", "ms": 10000},
          {"op": "tap", "keys": ["KEY_UP"]}, {"op": "tap", "keys": ["KEY_COMMA"]}]
check("text form reads every step back", P(actions.format_macro(tricky)) == tricky, actions.format_macro(tricky))

ed = MacroSteps()
seen = []
ed.changed.connect(lambda: seen.append(1))
ed.resize(560, 260); ed.show(); app.processEvents()
ed.set_steps(tricky)
check("list reads every step back", ed.steps() == tricky, ed.steps())
check("loading isn't a change", not seen, seen)
ed.set_steps([])
check("empty list has no steps", ed.steps() == [])
ed.add("text")


def error():
    try:
        ed.steps()
    except ValueError as e:
        return str(e)
    return ""


check("unfinished step is named", error().startswith("Step 1"), error())
ed.rows[0].text.setText("Hi @")
if keyboard.available():
    check("typed for the user's layout", ed.steps() == [{"op": "tap", "keys": k} for k in (
        [S, "KEY_H"], ["KEY_I"], ["KEY_SPACE"], [S, "KEY_APOSTROPHE"])], ed.steps())
ed.rows[0].text.setText("日")
check("a character the keyboard can't type", "日" in error(), error())
ed.rows[0].text.setText("a" * 201)
check("limit counts typed characters", "200" in error(), error())
ed.set_steps(P("a, wait 20, click left, ctrl+v"))
ed.move(0, 2)
check("reordering", actions.format_macro(ed.steps()) == "wait 20, click left, a, ctrl+v", ed.steps())
ed.rows[3].handle.setFocus(); QTest.keyClick(ed.rows[3].handle, Qt.Key.Key_Up)
check("handle: arrow keys move a step", actions.format_macro(ed.steps()) == "wait 20, click left, ctrl+v, a")
h = ed.rows[0].handle
QTest.mousePress(h, Qt.MouseButton.LeftButton, pos=h.rect().center())
QTest.mouseMove(h, QPoint(5, 3000)); QTest.mouseRelease(h, Qt.MouseButton.LeftButton); app.processEvents()
check("handle: dragging to the bottom", actions.format_macro(ed.steps()) == "click left, ctrl+v, a, wait 20", ed.steps())
ed.rows[1].delete.click()
check("✕ removes a step", actions.format_macro(ed.steps()) == "click left, a, wait 20")
ed.rows[1].kind.setCurrentIndex(ed.rows[1].kind.findData("down"))
check("changing kind keeps the keys", actions.format_macro(ed.steps()) == "click left, hold a, wait 20", ed.steps())
sp = ed.rows[2].ms
sp.clearFocus()
app.sendEvent(sp, QWheelEvent(QPointF(5, 5), sp.mapToGlobal(QPointF(5, 5)), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                              Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
check("scrolling over a value doesn't change it", sp.value() == 20, sp.value())
ed.close()

# --- in the dialog
act = {"type": "macro", "mode": "repeat", "steps": P("ctrl+c, wait 50")}


def ok(d):
    d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()


d = ActionDialog(None, "Back", act, [], 4); d.show(); app.processEvents()
check("opens as a list", d.steps.isVisible() and not d.macro.isVisible() and len(d.steps.rows) == 2)
d.steps.rows[1].ms.setValue(70)
d.macro_switch.click(); app.processEvents()
check("switch to text carries edits over", d.macro.isVisible() and d.macro.toPlainText() == "ctrl+c, wait 70", d.macro.toPlainText())
check("view remembered", settings.load()["ui"]["macro_view"] == "text")
d.macro.setPlainText("ctrl+c, wait soon")
d.macro_switch.click(); app.processEvents()
check("a mistake in the text keeps you in the text", d.macro.isVisible() and "wait" in d.macro_info.text())
d.macro.setPlainText("click left, wait 30, click left")
d.macro_switch.click(); app.processEvents()
check("back to the list", d.steps.isVisible() and len(d.steps.rows) == 3)
d.steps.add("keys")
d.macro_switch.click(); app.processEvents()
check("an unfinished step keeps you in the list", d.steps.isVisible() and "Step 4" in d.macro_info.text(), d.macro_info.text())
ok(d)
check("...and can't be saved", d.result_action is None)
d.steps.rows[3].keys.setText("ctrl+v")
ok(d)
check("saved in the same format", d.result_action == {"type": "macro", "mode": "repeat",
      "steps": P("click left, wait 30, click left, ctrl+v")}, d.result_action)
d = ActionDialog(None, "Back", None, [], 4)
d.type.setCurrentIndex(d.type.findData("macro")); d.show(); app.processEvents()
d.macro_preset.setCurrentIndex(1); d._apply_preset(1)
check("presets fill the list", len(d.steps.rows) == 2 and d.macro_mode.currentData() == "repeat")
d.reject()
c = settings.load(); c["ui"]["macro_view"] = "text"; settings.save(c)
d = ActionDialog(None, "Back", act, [], 4); d.show(); app.processEvents()
check("text view opens if used last", d.macro.isVisible() and d.macro.toPlainText() == "ctrl+c, wait 50")
d.macro.setPlainText("a, b"); ok(d)
check("saving from the text view", d.result_action["steps"] == P("a, b"))
check.finish()
