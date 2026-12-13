"""Sensitivity calculator: eDPI, cm per full turn, and the same feel in another game."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                             QGroupBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout)

from .. import sens

CUSTOM = "custom"


def game_combo(installed: set[str]) -> QComboBox:
    c = QComboBox()
    keys = sorted(sens.YAW, key=lambda k: (k not in installed, sens.NAMES[k].lower()))
    for k in keys:
        c.addItem(sens.NAMES[k] + ("  (installed)" if k in installed else ""), k)
    c.addItem("Custom (enter yaw)", CUSTOM)
    return c


class SensDialog(QDialog):
    def __init__(self, parent=None, dpi: int | None = None, multiplier: float = 1.0, installed: set[str] = frozenset()):
        super().__init__(parent)
        self.setWindowTitle("Sensitivity calculator")
        self.setMinimumWidth(520)
        self.multiplier = multiplier
        v = QVBoxLayout(self)

        top = QGroupBox("Your setup")
        f = QFormLayout(top)
        self.dpi = QSpinBox()
        self.dpi.setRange(50, 64000)
        self.dpi.setSingleStep(50)
        self.dpi.setValue(int(round((dpi or 800) * multiplier)))
        self.dpi.setSuffix(" DPI")
        f.addRow("Effective DPI", self.dpi)
        dpi_note = (f"Your mouse's current stage{f' ({dpi} DPI)' if dpi else ''}"
                    + (f" × MouseForge's {multiplier:g}× sensitivity multiplier" if abs(multiplier - 1) > 1e-6 else "")
                    + "." if dpi else "Enter your mouse's DPI.")
        note = QLabel(f"<small>{dpi_note} Games see the counts after MouseForge's multiplier, so this is the DPI "
                      "they act on.</small>")
        note.setMinimumHeight(note.fontMetrics().lineSpacing() * 3)   # wrapped text in a form row gets clipped
        note.setWordWrap(True)
        note.setTextFormat(Qt.TextFormat.RichText)
        f.addRow("", note)
        self.game = game_combo(installed)
        self.yaw = self._yaw_box()
        row = QHBoxLayout(); row.addWidget(self.game, 1); row.addWidget(self.yaw)
        f.addRow("Game", row)
        self.sens = QDoubleSpinBox()
        self.sens.setDecimals(4)
        self.sens.setRange(0.0001, 1000)
        self.sens.setSingleStep(0.05)
        self.sens.setValue(1.0)
        f.addRow("In-game sensitivity", self.sens)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.RichText)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f.addRow("", self.result)
        v.addWidget(top)

        conv = QGroupBox("Same feel in another game")
        f = QFormLayout(conv)
        self.to_game = game_combo(installed)
        self.to_yaw = self._yaw_box()
        row = QHBoxLayout(); row.addWidget(self.to_game, 1); row.addWidget(self.to_yaw)
        f.addRow("Game", row)
        self.to_dpi = QSpinBox()
        self.to_dpi.setRange(0, 64000)
        self.to_dpi.setSingleStep(50)
        self.to_dpi.setSpecialValueText("Same DPI")
        self.to_dpi.setSuffix(" DPI")
        f.addRow("At DPI", self.to_dpi)
        out = QHBoxLayout()
        self.converted = QLabel()
        self.converted.setTextFormat(Qt.TextFormat.RichText)
        self.converted.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.copy = QPushButton("Copy")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self._converted_text))
        out.addWidget(self.converted, 1); out.addWidget(self.copy)
        f.addRow("Sensitivity", out)
        v.addWidget(conv)

        aim = QGroupBox("Or start from a distance")
        f = QFormLayout(aim)
        self.cm = QDoubleSpinBox()
        self.cm.setRange(5, 200)
        self.cm.setDecimals(1)
        self.cm.setSuffix(" cm per 360°")
        self.cm.setValue(35)
        f.addRow("Turn distance", self.cm)
        self.for_cm = QLabel()
        self.for_cm.setTextFormat(Qt.TextFormat.RichText)
        self.for_cm.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f.addRow("Sensitivity", self.for_cm)
        v.addWidget(aim)
        hint = QLabel("<small>For hipfire with raw input; fewer cm per 360° = faster turning. Games with "
                      "field-of-view-scaled sliders, like Fortnite and Rainbow Six Siege, need their own "
                      "converter.</small>")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(hint)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        v.addWidget(box)

        for w in (self.dpi, self.sens, self.to_dpi, self.cm, self.yaw, self.to_yaw):
            w.valueChanged.connect(self._update)
        for c in (self.game, self.to_game):
            c.currentIndexChanged.connect(self._update)
        first = sens.YAW.get(self.game.currentData())
        for i in range(self.to_game.count()):   # default to a game where the number actually changes
            if sens.YAW.get(self.to_game.itemData(i)) not in (None, first):
                self.to_game.setCurrentIndex(i)
                break
        self._update()

    @staticmethod
    def _yaw_box():
        y = QDoubleSpinBox()
        y.setDecimals(6)
        y.setRange(0.000001, 10)
        y.setSingleStep(0.001)
        y.setValue(0.022)
        y.setPrefix("yaw ")
        y.setToolTip("Degrees the camera turns per mouse count at sensitivity 1")
        return y

    def _yaw_of(self, combo, box) -> float:
        k = combo.currentData()
        box.setVisible(k == CUSTOM)
        return box.value() if k == CUSTOM else sens.YAW[k]

    def _update(self, *_):
        dpi, s = self.dpi.value(), self.sens.value()
        yaw, to_yaw = self._yaw_of(self.game, self.yaw), self._yaw_of(self.to_game, self.to_yaw)
        cm = sens.cm_per_360(dpi, s, yaw)
        self.result.setText(f"eDPI <b>{sens.edpi_text(dpi, s)}</b> · <b>{cm:.1f} cm</b> per 360° "
                            f"({cm / sens.CM_PER_INCH:.1f} in)")
        to_dpi = self.to_dpi.value() or dpi
        conv = sens.convert(s, yaw, to_yaw, dpi, to_dpi)
        self._converted_text = sens.nice(conv)
        self.converted.setText(f"<b style='font-size:13pt'>{self._converted_text}</b> "
                               f"(eDPI {sens.edpi_text(to_dpi, conv)})")
        target = sens.sens_for_cm(self.cm.value(), dpi, yaw)
        self.for_cm.setText(f"<b>{sens.nice(target)}</b> in {self.game.currentText().split('  (')[0]}")
