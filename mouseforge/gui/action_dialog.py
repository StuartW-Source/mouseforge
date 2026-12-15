"""Dialog for choosing what a mouse button does."""

from __future__ import annotations

import html

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout,
                             QWidget)

from .. import settings
from ..remap import actions
from .macro_editor import MacroSteps


class KeyRecorder(QLineEdit):
    """Type a shortcut like ctrl+shift+t, or press Record and hit the keys.

    Recording uses the native scan code (evdev code + 8 on Linux) so any key, media keys
    included, maps exactly to its evdev name.
    """

    def __init__(self):
        super().__init__()
        self.setPlaceholderText("e.g. ctrl+c, super+e, playpause, f13")
        self.recording = False
        self._down: list[int] = []
        self._combo: list[int] = []

    def start(self):
        self.recording = True
        self._down, self._combo = [], []
        self.setText("")
        self.setPlaceholderText("Press the key combination…")
        self.setFocus()
        self.grabKeyboard()

    def _stop(self):
        self.recording = False
        self.releaseKeyboard()
        self.setPlaceholderText("e.g. ctrl+c, super+e, playpause, f13")

    def keyPressEvent(self, e):
        if not self.recording:
            return super().keyPressEvent(e)
        code = e.nativeScanCode() - 8
        if code > 0 and not e.isAutoRepeat():
            if code not in self._down:
                self._down.append(code)
            if code not in self._combo:
                self._combo.append(code)
            self.setText(actions.shortcut_text(self._names(self._combo)))

    def keyReleaseEvent(self, e):
        if not self.recording:
            return super().keyReleaseEvent(e)
        if e.isAutoRepeat():
            return
        code = e.nativeScanCode() - 8
        if code in self._down:
            self._down.remove(code)
        if not self._down and self._combo:
            names = self._names(self._combo)
            mods = [n for n in names if n in actions._MODS]
            rest = [n for n in names if n not in actions._MODS]
            self.setText(actions.shortcut_text(mods + rest))
            self._stop()

    @staticmethod
    def _names(codes):
        from evdev import ecodes
        out = []
        for c in codes:
            n = ecodes.KEY.get(c, f"KEY_{c}")
            out.append(n[0] if isinstance(n, list) else n)
        return out


class ActionDialog(QDialog):
    def __init__(self, parent, input_label: str, action: dict | None, profile_names: list[str], dpi_stages: int,
                 in_layer: bool = False, holdable: bool = True, nested: bool | str = False, chord: bool = False):
        """holdable=False for wheel directions (nothing hold-only); nested=True for a gesture's parts or a tap
        half, nested="hold" for the hold half of a tap/hold button (sniper and shift allowed);
        chord=True for what two buttons do together (no "default", shift, gesture or tap/hold)."""
        super().__init__(parent)
        self._profiles, self._stages = profile_names, dpi_stages
        self.setWindowTitle(f"Remap: {input_label}")
        self.setMinimumWidth(460)
        action = action or {"type": "default"}
        v = QVBoxLayout(self)
        form = QFormLayout()
        self.type = QComboBox()
        excluded = ({"gesture", "taphold"} if nested == "hold" else
                    set(actions.HOLD_ONLY) if nested or not holdable else set())
        if chord:
            from ..chords import NOT_FOR_CHORDS
            excluded |= NOT_FOR_CHORDS
            if action.get("type") in NOT_FOR_CHORDS:
                action = {"type": "keys", "keys": []}
        types = [t for t in actions.ACTION_TYPES
                 if (t[0] != "dpi" or dpi_stages) and not (t[0] == "layer" and in_layer) and t[0] not in excluded]
        for key, label in types:
            self.type.addItem(label, key)
        form.addRow("Action", self.type)
        v.addLayout(form)

        self.stack = QStackedWidget()
        self.pages = {}

        def page(key, w=None):
            if w is None:
                w = QWidget()
            self.pages[key] = self.stack.addWidget(w)
            return w

        page("default", QLabel("The button behaves normally."))
        page("disabled", QLabel("The button does nothing."))

        self.btn = QComboBox()
        for k, label in actions.MOUSE_BUTTONS:
            self.btn.addItem(label, k)
        w = QWidget(); f = QFormLayout(w); f.addRow("Acts as", self.btn); page("button", w)

        w = QWidget(); f = QFormLayout(w)
        row = QHBoxLayout()
        self.keys = KeyRecorder()
        rec = QPushButton("Record")
        rec.clicked.connect(self.keys.start)
        row.addWidget(self.keys, 1)
        row.addWidget(rec)
        f.addRow("Shortcut", row)
        self.keys_err = QLabel("")
        self.keys_err.setStyleSheet("color: #d33;")
        f.addRow("", self.keys_err)
        page("keys", w)

        self.scroll = QComboBox()
        for k, label in actions.SCROLL_DIRS:
            self.scroll.addItem(label, k)
        w = QWidget(); f = QFormLayout(w); f.addRow("Direction", self.scroll); page("scroll", w)

        self.command = QLineEdit()
        self.command.setPlaceholderText("e.g. spectacle -r   or   playerctl play-pause")
        w = QWidget(); f = QFormLayout(w); f.addRow("Command", self.command)
        f.addRow("", QLabel("<small>Runs through the shell on button press.</small>"))
        page("command", w)

        self.prof = QComboBox()
        self.prof.addItem("Next profile", "next")
        self.prof.addItem("Previous profile", "prev")
        for n in profile_names:
            self.prof.addItem(f"Profile: {n}", n)
        w = QWidget(); f = QFormLayout(w); f.addRow("Switch to", self.prof); page("profile", w)

        self.dpi = QComboBox()
        self.dpi.addItem("Next stage (cycle)", "next")
        self.dpi.addItem("Previous stage", "prev")
        for i in range(1, dpi_stages + 1):
            self.dpi.addItem(f"Stage {i}", str(i))
        w = QWidget(); f = QFormLayout(w); f.addRow("DPI", self.dpi)
        f.addRow("", QLabel("<small>Changes the stage on the mouse itself (hardware driver).</small>"))
        page("dpi", w)

        # sniper
        self.sniper = QSpinBox()
        self.sniper.setRange(5, 95)
        self.sniper.setSingleStep(5)
        self.sniper.setSuffix(" %")
        self.sniper.setValue(30)
        self.sniper_toggle = QCheckBox("Toggle: press once for slow, again for normal (precision mode)")
        w = QWidget(); f = QFormLayout(w); f.addRow("Pointer speed", self.sniper); f.addRow("", self.sniper_toggle)
        hint = QLabel("<small>Slows the pointer instantly while the button is held (or until pressed again, with "
                      "Toggle), for precise aiming or steadier pointing. "
                      "Works on every desktop and doesn't touch the mouse's DPI.</small>")
        hint.setWordWrap(True)
        f.addRow("", hint)
        page("sniper", w)

        # macro
        w = QWidget(); f = QFormLayout(w)
        self.macro_preset = QComboBox()
        self.macro_preset.addItem("Start from a preset…", None)
        for label, mode, text in actions.MACRO_PRESETS:
            self.macro_preset.addItem(label, (mode, text))
        self.macro_preset.activated.connect(self._apply_preset)
        f.addRow("Preset", self.macro_preset)
        self.macro_mode = QComboBox()
        for k, label in actions.MACRO_MODES:
            self.macro_mode.addItem(label, k)
        f.addRow("Mode", self.macro_mode)
        self.steps = MacroSteps()
        self.steps.changed.connect(self._check_macro)
        self.macro = QPlainTextEdit()
        self.macro.setPlaceholderText("ctrl+c, wait 50, click left, hold shift, a, release shift")
        self.macro.setFixedHeight(84)
        self.macro.textChanged.connect(self._check_macro)
        both = QVBoxLayout()
        both.addWidget(self.steps)
        both.addWidget(self.macro)
        f.addRow("Steps", both)
        self.macro_record = QPushButton("● Record…")
        self.macro_record.setToolTip("Do the keys and clicks once and MouseForge writes the steps")
        self.macro_record.clicked.connect(self._record_macro)
        self.macro_record.setAutoDefault(False)
        self.macro_switch = QPushButton()
        self.macro_switch.setAutoDefault(False)
        self.macro_switch.clicked.connect(self._switch_macro_view)
        rec_row = QHBoxLayout()
        for b in (self.steps.add_btn, self.macro_record):
            rec_row.addWidget(b)
        rec_row.addStretch(1)
        rec_row.addWidget(self.macro_switch)
        f.addRow("", rec_row)
        self.macro_info = QLabel()
        self.macro_info.setWordWrap(True)
        self.macro_info.setTextFormat(Qt.TextFormat.RichText)
        f.addRow(self.macro_info)   # full width
        page("macro", w)
        self._show_macro_view("text" if settings.load()["ui"]["macro_view"] == "text" else "list")
        self._check_macro()

        page("layer", QLabel("While this button is held, the other buttons use their <b>shift layer</b> "
                             "mappings.<br>Edit them on the Buttons tab under <b>While shift is held</b>.",
                             textFormat=Qt.TextFormat.RichText, wordWrap=True))

        # gestures
        w = QWidget(); f = QFormLayout(w)
        self.gesture_preset = QComboBox()
        self.gesture_preset.addItem("Start from a preset…", None)
        self.gesture_preset.addItem("Desktop: overview, show desktop, switch desktops (KDE Plasma)", "kde")
        self.gesture_preset.addItem("Media: volume, tracks, play/pause", "media")
        self.gesture_preset.activated.connect(self._apply_gesture_preset)
        f.addRow("Preset", self.gesture_preset)
        self.gesture = {}
        self.gesture_labels = {}
        for d, label in actions.GESTURE_DIRS:
            row = QHBoxLayout()
            lab = QLabel()
            lab.setMinimumWidth(200)
            setb = QPushButton("Set…")
            setb.clicked.connect(lambda _=False, d=d: self._edit_gesture_part(d))
            row.addWidget(lab, 1)
            row.addWidget(setb)
            self.gesture_labels[d] = lab
            f.addRow(label, row)
        hint = QLabel("<small>Hold the button and move the mouse, then let go. The pointer stays still while "
                      "it's held. A press without moving does the click action.</small>")
        hint.setWordWrap(True)
        f.addRow(hint)
        page("gesture", w)
        self._show_gesture()

        # tap / hold
        w = QWidget(); f = QFormLayout(w)
        self.taphold = {}
        self.taphold_labels = {}
        for k, label in (("tap", "Tap (quick press)"), ("hold", "Hold")):
            row = QHBoxLayout()
            lab = QLabel()
            lab.setMinimumWidth(200)
            setb = QPushButton("Set…")
            setb.clicked.connect(lambda _=False, k=k: self._edit_taphold_part(k))
            row.addWidget(lab, 1)
            row.addWidget(setb)
            self.taphold_labels[k] = lab
            f.addRow(label, row)
        self.taphold_ms = QSpinBox()
        self.taphold_ms.setRange(80, 1000)
        self.taphold_ms.setSingleStep(20)
        self.taphold_ms.setSuffix(" ms")
        self.taphold_ms.setValue(actions.TAPHOLD_MS)
        f.addRow("Hold after", self.taphold_ms)
        hint = QLabel("<small>A press shorter than this is a tap. Pressing another button while this one is down "
                      "counts as a hold straight away, so <i>hold = Shift layer</i> works without waiting.</small>")
        hint.setWordWrap(True)
        f.addRow(hint)
        page("taphold", w)
        self._show_taphold()

        v.addWidget(self.stack)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

        self.type.currentIndexChanged.connect(lambda: self._show_page(self.type.currentData()))
        self._load(action)
        self._show_page(self.type.currentData())
        self.result_action = None

    def _show_page(self, key):
        """Size the dialog to the chosen page, not the tallest one."""
        idx = self.pages.get(key, 0)
        for i in range(self.stack.count()):
            self.stack.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred if i == idx else QSizePolicy.Policy.Ignored,
                                               QSizePolicy.Policy.Preferred if i == idx else QSizePolicy.Policy.Ignored)
        self.stack.setCurrentIndex(idx)
        self.stack.adjustSize()
        self.adjustSize()

    def _select(self, combo, value):
        i = combo.findData(value)
        if i >= 0:
            combo.setCurrentIndex(i)

    def _load(self, a):
        t = a.get("type", "default")
        self._select(self.type, t)
        self.stack.setCurrentIndex(self.pages.get(t, 0))
        if t == "button":
            self._select(self.btn, a.get("button"))
        elif t == "keys":
            self.keys.setText(actions.shortcut_text(a.get("keys", [])))
        elif t == "scroll":
            self._select(self.scroll, a.get("direction"))
        elif t == "command":
            self.command.setText(a.get("command", ""))
        elif t == "profile":
            self._select(self.prof, a.get("target", "next"))
        elif t == "dpi":
            self._select(self.dpi, str(a.get("target", "next")))
        elif t == "sniper":
            self.sniper.setValue(round(float(a.get("factor", 0.3)) * 100))
            self.sniper_toggle.setChecked(bool(a.get("toggle")))
        elif t == "macro":
            self._select(self.macro_mode, a.get("mode", "once"))
            self._set_macro(a.get("steps", []))
        elif t == "gesture":
            self.gesture = {d: a[d] for d, _ in actions.GESTURE_DIRS if a.get(d)}
            self._show_gesture()
        elif t == "taphold":
            self.taphold = {k: a[k] for k in ("tap", "hold") if a.get(k)}
            self.taphold_ms.setValue(int(a.get("ms", actions.TAPHOLD_MS)))
            self._show_taphold()

    def _show_taphold(self):
        for k, lab in self.taphold_labels.items():
            part = self.taphold.get(k)
            lab.setText(actions.describe(part) if part else ("Normal click" if k == "tap" else "Normal hold"))

    def _edit_taphold_part(self, k):
        dlg = ActionDialog(self, "Tap" if k == "tap" else "Hold", self.taphold.get(k), self._profiles,
                           self._stages, nested=True if k == "tap" else "hold")
        if dlg.exec() and dlg.result_action is not None:
            a = dlg.result_action
            if a["type"] == "default":
                self.taphold.pop(k, None)
            else:
                self.taphold[k] = a
            self._show_taphold()

    def _show_gesture(self):
        for d, lab in self.gesture_labels.items():
            part = self.gesture.get(d)
            lab.setText(actions.describe(part) if part else ("Normal click" if d == "tap" else "Nothing"))

    def _apply_gesture_preset(self, _idx):
        key = self.gesture_preset.currentData()
        if key:
            import copy
            self.gesture = copy.deepcopy(actions.GESTURE_PRESETS[key])
            self._show_gesture()

    def _edit_gesture_part(self, d):
        label = dict(actions.GESTURE_DIRS)[d]
        dlg = ActionDialog(self, label, self.gesture.get(d), self._profiles, self._stages, nested=True)
        if dlg.exec() and dlg.result_action is not None:
            a = dlg.result_action
            if a["type"] == "default":
                self.gesture.pop(d, None)
            else:
                self.gesture[d] = a
            self._show_gesture()

    def _apply_preset(self, _idx):
        data = self.macro_preset.currentData()
        if data:
            mode, text = data
            self._select(self.macro_mode, mode)
            self._set_macro(actions.parse_macro(text))

    def _record_macro(self):
        from .macro_recorder import MacroRecordDialog
        dlg = MacroRecordDialog(self)
        if dlg.exec() and dlg.result_text():
            self._set_macro(actions.parse_macro(dlg.result_text()))

    def _set_macro(self, steps: list[dict]):
        """Show these steps in both views."""
        self.steps.set_steps(steps)
        self.macro.setPlainText(actions.format_macro(steps))
        self._check_macro()

    def _show_macro_view(self, view: str):
        self.macro_view = view
        self.steps.setVisible(view == "list")
        self.steps.add_btn.setVisible(view == "list")
        self.macro.setVisible(view == "text")
        self.macro_switch.setText("Edit as text" if view == "list" else "Edit as a list")

    def _switch_macro_view(self):
        steps = self._check_macro()
        if steps is None and (self.steps.rows if self.macro_view == "list" else self.macro.toPlainText().strip()):
            return   # unfinished or mistyped: the message says what, and switching would lose it
        view = "text" if self.macro_view == "list" else "list"
        self._show_macro_view(view)
        self._set_macro(steps or [])
        self._show_page("macro")
        c = settings.load()
        c["ui"]["macro_view"] = view
        settings.save(c)

    def _check_macro(self):
        """The steps in the view shown, or None (with a message) if there are none or something's wrong."""
        if self.macro_view == "list":
            return self._check_list()
        text = self.macro.toPlainText().strip()
        if not text:
            self.macro_info.setText("<small>Comma-separated steps: a key or shortcut (<code>ctrl+c</code>), "
                                    "<code>click left</code>, <code>wait 50</code> (ms), <code>hold shift</code> "
                                    "/ <code>release shift</code>.</small>")
            return None
        try:
            steps = actions.parse_macro(text)
        except ValueError as e:
            self.macro_info.setText(f"<span style='color:#da4453'>{html.escape(str(e))}</span>")
            return None
        self._macro_ok(steps)
        return steps

    def _check_list(self):
        try:
            steps = self.steps.steps()
        except ValueError as e:
            self.macro_info.setText(f"<span style='color:#da4453'>{html.escape(str(e))}</span>")
            return None
        if not steps:
            self.macro_info.setText("")
            return None
        self._macro_ok(steps, f" Text is typed for your keyboard layout ({html.escape(self.steps.layout_name[0])})."
                       if self.steps.has_text() else "")
        return steps

    def _macro_ok(self, steps, extra=""):
        total = sum(st["ms"] for st in steps if st["op"] == "wait")
        self.macro_info.setText(f"<small>✓ {len(steps)} step(s), {total} ms of waits per run.{extra}</small>")

    def _accept(self):
        t = self.type.currentData()
        if t in ("default", "disabled"):
            a = {"type": t}
        elif t == "button":
            a = {"type": "button", "button": self.btn.currentData()}
        elif t == "keys":
            try:
                a = {"type": "keys", "keys": actions.parse_shortcut(self.keys.text())}
            except ValueError as e:
                self.keys_err.setText(str(e))
                return
        elif t == "scroll":
            a = {"type": "scroll", "direction": self.scroll.currentData()}
        elif t == "command":
            if not self.command.text().strip():
                return
            a = {"type": "command", "command": self.command.text().strip()}
        elif t == "profile":
            a = {"type": "profile", "target": self.prof.currentData()}
        elif t == "sniper":
            a = {"type": "sniper", "factor": round(self.sniper.value() / 100, 2)}
            if self.sniper_toggle.isChecked():
                a["toggle"] = True
        elif t == "macro":
            steps = self._check_macro()
            if not steps:
                return
            a = {"type": "macro", "mode": self.macro_mode.currentData(), "steps": steps}
        elif t == "layer":
            a = {"type": "layer"}
        elif t == "gesture":
            if not self.gesture:
                return
            a = {"type": "gesture", **self.gesture}
        elif t == "taphold":
            if not self.taphold:
                return
            a = {"type": "taphold", **self.taphold}
            if self.taphold_ms.value() != actions.TAPHOLD_MS:
                a["ms"] = self.taphold_ms.value()
        else:
            a = {"type": "dpi", "target": self.dpi.currentData()}
        self.result_action = a
        self.accept()
