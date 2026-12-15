"""Widgets generated from backend capabilities."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QTextLayout, QTextOption
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QGridLayout,
                             QHBoxLayout, QLabel, QPushButton, QRadioButton, QSlider, QSpinBox, QToolButton,
                             QSizePolicy, QVBoxLayout, QWidget)


class _WheelGuard(QObject):
    """Changes apply by themselves, so scrolling a page must not change the control under the pointer:
    the wheel only works on a control that has focus, and scrolls the page otherwise."""

    def eventFilter(self, w, ev):
        if ev.type() == QEvent.Type.Wheel and not w.hasFocus():
            ev.ignore()
            return True
        return False


_guard = None


def guard_wheel(w):
    global _guard
    if _guard is None:
        _guard = _WheelGuard()
    w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)   # the default also takes focus from the wheel itself
    w.installEventFilter(_guard)


class TwoLineLabel(QLabel):
    """Text on at most two lines; what doesn't fit ends in "…"."""

    def __init__(self, text=""):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)   # never widens its parent
        self.full = ""
        self.setText(text)

    def setText(self, text: str):
        self.full = text
        self._fit()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit()

    def _lines(self, text: str) -> list[str]:
        lay = QTextLayout(text, self.font())
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        lay.setTextOption(opt)
        out = []
        lay.beginLayout()
        while (line := lay.createLine()).isValid():
            line.setLineWidth(max(40, self.contentsRect().width()))
            out.append(text[line.textStart():line.textStart() + line.textLength()].strip())
        lay.endLayout()
        return out

    def _fit(self):
        self.ensurePolished()   # the stylesheet's font
        lines = self._lines(self.full)
        if len(lines) > 2:
            rest = self.full[self.full.index(lines[1], len(lines[0])):]
            lines = [lines[0], self.fontMetrics().elidedText(rest, Qt.TextElideMode.ElideRight,
                                                             max(40, self.contentsRect().width()))]
        text = "\n".join(lines)
        if text != self.text():
            super().setText(text)


class ColorButton(QToolButton):
    changed = pyqtSignal()

    def __init__(self, color="#ffffff"):
        super().__init__()
        self.setFixedSize(32, 26)
        self.setToolTip("Stage indicator colour")
        self.clicked.connect(self._pick)
        self.set(color)

    def set(self, color):
        self._color = color
        self.setStyleSheet(f"QToolButton {{ background: {color}; border: 1px solid palette(mid); border-radius: 4px; }}")

    def get(self):
        return self._color

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._color), self, "Stage colour")
        if c.isValid():
            self.set(c.name())
            self.changed.emit()


class DpiStagesEditor(QWidget):
    """Edits dpi_stages and (optionally) active_stage together."""
    changed = pyqtSignal()

    def __init__(self, cap, active_cap=None):
        super().__init__()
        self.cap, self.active_cap = cap, active_cap
        self.p = cap.params
        self.rows: list[tuple] = []
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        hdr = QHBoxLayout()
        for text, w in (("Active", 60), ("Stage", 50), ("DPI", 130)):
            lab = QLabel(f"<b>{text}</b>")
            lab.setFixedWidth(w)
            hdr.addWidget(lab)
        if self.p.get("colors"):
            hdr.addWidget(QLabel("<b>Colour</b>"))
        hdr.addStretch()
        self.v.addLayout(hdr)
        self.grid = QVBoxLayout()
        self.v.addLayout(self.grid)
        self.add_btn = QPushButton("+ Add stage")
        self.add_btn.clicked.connect(lambda: (self._add_row({"dpi": self._next_dpi()}), self._refresh(), self.changed.emit()))
        row = QHBoxLayout()
        row.addWidget(self.add_btn)
        row.addStretch()
        rng = QLabel(f"{self.p['min']}–{self.p['max']} DPI in steps of {self.p['step']}, up to {self.p['max_stages']} stages")
        rng.setStyleSheet("color: palette(placeholder-text);")
        row.addWidget(rng)
        self.v.addLayout(row)

    def _next_dpi(self):
        if not self.rows:
            return 800
        return min(self.p["max"], self.rows[-1][2].value() * 2)

    def _add_row(self, stage):
        if len(self.rows) >= self.p["max_stages"]:
            return
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        radio = QRadioButton()
        radio.setFixedWidth(60)
        radio.setEnabled(self.active_cap is not None)
        self.group.addButton(radio)
        radio.toggled.connect(lambda on: on and self.changed.emit())
        num = QLabel()
        num.setFixedWidth(50)
        spin = QSpinBox()
        spin.setRange(self.p["min"], self.p["max"])
        spin.setSingleStep(self.p["step"])
        spin.setSuffix(" DPI")
        spin.setFixedWidth(130)
        spin.setValue(int(stage.get("dpi", 800)))
        spin.setKeyboardTracking(False)
        guard_wheel(spin)
        spin.valueChanged.connect(self.changed.emit)
        h.addWidget(radio)
        h.addWidget(num)
        h.addWidget(spin)
        color = None
        if self.p.get("colors"):
            color = ColorButton(stage.get("color") or "#ffffff")
            color.changed.connect(self.changed.emit)
            h.addWidget(color)
        rm = QToolButton()
        rm.setObjectName("icon")
        rm.setText("✕")
        rm.setToolTip("Remove stage")
        rm.clicked.connect(lambda: self._remove(w))
        h.addWidget(rm)
        h.addStretch()
        self.grid.addWidget(w)
        self.rows.append((w, radio, spin, color, num, rm))

    def _remove(self, w):
        if len(self.rows) <= self.p.get("min_stages", 1):
            return
        for i, r in enumerate(self.rows):
            if r[0] is w:
                was_checked = r[1].isChecked()
                self.group.removeButton(r[1])
                r[0].deleteLater()
                self.rows.pop(i)
                if was_checked and self.rows:
                    self.rows[min(i, len(self.rows) - 1)][1].setChecked(True)
                break
        self._refresh()
        self.changed.emit()

    def _refresh(self):
        for i, r in enumerate(self.rows):
            r[4].setText(str(i + 1))
            r[5].setEnabled(len(self.rows) > self.p.get("min_stages", 1))
        self.add_btn.setEnabled(len(self.rows) < self.p["max_stages"])
        if self.rows and not any(r[1].isChecked() for r in self.rows):
            self.rows[0][1].setChecked(True)

    def set(self, stages, active=1):
        for r in self.rows:
            self.group.removeButton(r[1])
            r[0].deleteLater()
        self.rows = []
        for s in stages or [{"dpi": 800}]:
            self._add_row(s if isinstance(s, dict) else {"dpi": s})
        idx = max(1, min(len(self.rows), int(active or 1))) - 1
        self.rows[idx][1].setChecked(True)
        self._refresh()

    def get(self):
        out = []
        for r in self.rows:
            s = {"dpi": r[2].value()}
            if r[3]:
                s["color"] = r[3].get()
            out.append(s)
        return out

    def active(self):
        for i, r in enumerate(self.rows):
            if r[1].isChecked():
                return i + 1
        return 1


class FloatSlider(QWidget):
    changed = pyqtSignal()

    def __init__(self, lo, hi, step):
        super().__init__()
        self.lo, self.step = lo, step
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, round((hi - lo) / step))
        self.spin = QDoubleSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(2)
        self.spin.setFixedWidth(90)
        self.spin.setKeyboardTracking(False)
        guard_wheel(self.slider)
        guard_wheel(self.spin)
        h.addWidget(self.slider, 1)
        h.addWidget(self.spin)
        self.slider.valueChanged.connect(lambda v: self._from_slider(v))
        self.slider.sliderReleased.connect(self.changed.emit)
        self.spin.valueChanged.connect(lambda v: self._from_spin(v))
        self._lock = False

    def _from_slider(self, v):
        if self._lock:
            return
        self._lock = True
        self.spin.setValue(self.lo + v * self.step)
        self._lock = False
        if not self.slider.isSliderDown():   # while dragging, only the release counts
            self.changed.emit()

    def _from_spin(self, v):
        if self._lock:
            return
        self._lock = True
        self.slider.setValue(round((v - self.lo) / self.step))
        self._lock = False
        self.changed.emit()

    def set(self, v):
        self._lock = True
        self.spin.setValue(float(v))
        self.slider.setValue(round((float(v) - self.lo) / self.step))
        self._lock = False

    def get(self):
        return round(self.spin.value(), 3)


class CapWidget:
    """Wraps a Qt widget with get()/set() for one Capability."""

    def __init__(self, cap, on_change):
        self.cap = cap
        p = cap.params
        if cap.kind == "bool":
            self.w = QCheckBox()
            self.w.toggled.connect(on_change)
            self.get = self.w.isChecked
            self.set = lambda v: self.w.setChecked(bool(v))
        elif cap.kind == "int":
            self.w = QSpinBox()
            self.w.setRange(p.get("min", 0), p.get("max", 100))
            self.w.setSingleStep(p.get("step", 1))
            if p.get("suffix"):
                self.w.setSuffix(" " + p["suffix"])
            if p.get("off"):
                self.w.setSpecialValueText(p["off"])   # shown at the minimum (0)
            self.w.setKeyboardTracking(False)
            guard_wheel(self.w)
            self.w.valueChanged.connect(on_change)
            self.get = self.w.value
            self.set = lambda v: self.w.setValue(int(v))
        elif cap.kind == "float":
            self.w = FloatSlider(p.get("min", 0.0), p.get("max", 1.0), p.get("step", 0.05))
            self.w.changed.connect(on_change)
            self.get = self.w.get
            self.set = self.w.set
        elif cap.kind == "choice":
            self.w = QComboBox()
            guard_wheel(self.w)
            for val, label in p["options"]:
                self.w.addItem(label, val)
            self.w.currentIndexChanged.connect(on_change)
            self.get = self.w.currentData

            def _set(v):
                for i in range(self.w.count()):
                    if str(self.w.itemData(i)) == str(v):
                        self.w.setCurrentIndex(i)
                        return
            self.set = _set
        elif cap.kind == "color":
            self.w = ColorButton("#ffffff")
            self.w.setFixedSize(56, 26)
            self.w.changed.connect(on_change)
            self.get = self.w.get
            self.set = lambda v: self.w.set(v or "#ffffff")
        else:
            raise ValueError(cap.kind)


class MoreSection(QWidget):
    """"More settings": a heading that shows or hides the less-used settings added to `lay`."""

    toggled = pyqtSignal(bool)

    def __init__(self, names: list[str], opened=False, title="More settings"):
        super().__init__()
        self.title = title
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        row = QHBoxLayout()
        self.head = QPushButton()
        self.head.setObjectName("more")
        self.head.setCheckable(True)
        self.head.setChecked(opened)
        self.names = QLabel(", ".join(names))
        self.names.setObjectName("hint")
        self.names.setWordWrap(True)
        row.addWidget(self.head)
        row.addWidget(self.names, 1)
        v.addLayout(row)
        self.body = QWidget()
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.body)
        self._show(opened)
        self.head.toggled.connect(self._show)
        self.head.toggled.connect(self.toggled)

    def is_open(self) -> bool:
        return self.head.isChecked()

    def _show(self, on: bool):
        self.head.setText(("▾" if on else "▸") + "  " + self.title)
        self.names.setVisible(not on)
        self.body.setVisible(on)


def form_grid(parent_layout):
    g = QGridLayout()
    g.setColumnStretch(1, 1)
    g.setHorizontalSpacing(18)
    g.setVerticalSpacing(10)
    parent_layout.addLayout(g)
    return g
