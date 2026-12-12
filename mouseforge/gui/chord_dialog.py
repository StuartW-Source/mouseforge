"""Dialog for one chord: which two buttons, and what pressing them together does."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                             QSpinBox, QVBoxLayout)

from .. import chords
from ..remap import actions
from .action_dialog import ActionDialog


class ChordDialog(QDialog):
    def __init__(self, parent, inputs: list[tuple[str, str]], chord: dict | None, taken: set,
                 profile_names: list[str], dpi_stages: int):
        """inputs: (code, label) of the mouse's buttons; taken: chord keys already used by other chords."""
        super().__init__(parent)
        self.setWindowTitle("Chord: two buttons together")
        self.setMinimumWidth(440)
        self._taken, self._profiles, self._stages = taken, profile_names, dpi_stages
        chord = chord or {}
        self.action = chord.get("action")
        self.result: dict | None = None

        v = QVBoxLayout(self)
        intro = QLabel("Press both buttons at the same time to run the action. Pressed on their own, they keep "
                       "doing their normal job (a few milliseconds later, while MouseForge waits to see if the "
                       "other one follows).")
        intro.setWordWrap(True)
        v.addWidget(intro)
        f = QFormLayout()
        buttons = chord.get("buttons") or []
        self.a, self.b = QComboBox(), QComboBox()
        usable = [(c, l) for c, l in inputs if not c.startswith("WHEEL_")]
        for combo, want, fallback in ((self.a, buttons[:1], 0), (self.b, buttons[1:2], 1)):
            for code, label in usable:
                combo.addItem(label, code)
            i = combo.findData(want[0]) if want else min(fallback, combo.count() - 1)
            combo.setCurrentIndex(max(0, i))
            combo.currentIndexChanged.connect(self._check)
        f.addRow("First button", self.a)
        f.addRow("Second button", self.b)
        row = QHBoxLayout()
        self.action_label = QLabel()
        self.action_label.setTextFormat(Qt.TextFormat.PlainText)
        set_btn = QPushButton("Set…")
        set_btn.clicked.connect(self._set_action)
        row.addWidget(self.action_label, 1)
        row.addWidget(set_btn)
        f.addRow("Together", row)
        self.ms = QSpinBox()
        self.ms.setRange(chords.MIN_MS, chords.MAX_MS)
        self.ms.setSingleStep(10)
        self.ms.setSuffix(" ms")
        self.ms.setValue(int(chord.get("ms", chords.CHORD_MS)))
        self.ms.setToolTip("How long to wait for the second button. Longer is easier to hit, but the buttons' "
                           "normal clicks are delayed by up to this much.")
        f.addRow("Window", self.ms)
        v.addLayout(f)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color: #da4453;")
        v.addWidget(self.warn)
        self.box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.box.accepted.connect(self._accept)
        self.box.rejected.connect(self.reject)
        v.addWidget(self.box)
        self._check()

    def _pair(self):
        return chords.key([self.a.currentData(), self.b.currentData()])

    def _check(self):
        self.action_label.setText(actions.describe(self.action) if self.action else "(not set)")
        a, b = self.a.currentData(), self.b.currentData()
        msg = ""
        if a == b:
            msg = "Pick two different buttons."
        elif self._pair() in self._taken:
            msg = "Those two buttons already have a chord."
        elif not self.action:
            msg = "Choose what the chord does (Set…)."
        elif "BTN_LEFT" in (a, b):
            self.warn.setStyleSheet("color: palette(placeholder-text);")
            self.warn.setText("Note: left clicks will be delayed by the window below.")
            self.box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
            return
        self.warn.setStyleSheet("color: #da4453;")
        self.warn.setText(msg)
        self.box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not msg)

    def _set_action(self):
        label = f"{self.a.currentText()} + {self.b.currentText()}"
        dlg = ActionDialog(self, label, self.action, self._profiles, self._stages, chord=True)
        if dlg.exec() and dlg.result_action is not None:
            self.action = dlg.result_action
            self._check()

    def _accept(self):
        entry = {"buttons": list(self._pair()), "action": self.action}
        if self.ms.value() != chords.CHORD_MS:
            entry["ms"] = self.ms.value()
        cleaned = chords.clean([entry])
        if not cleaned:
            self._check()
            return
        self.result = cleaned[0]
        self.accept()
