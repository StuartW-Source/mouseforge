"""Record a macro by doing it: keys and clicks are captured system-wide, then shown as editable steps."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                             QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from ..remap import actions, recorder


class _Bridge(QObject):
    stopped = pyqtSignal()   # recorder thread -> GUI thread


class MacroRecordDialog(QDialog):
    """Press Record, do the thing, press Esc (or Stop). result_text() holds the macro."""

    KEY_EVENTS = (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride)

    def __init__(self, parent=None, devices=None):
        super().__init__(parent)
        self.setWindowTitle("Record a macro")
        self.setMinimumWidth(460)
        self._devices = devices   # tests pass fake devices
        self.rec: recorder.Recorder | None = None
        self.events: list = []
        self.by_button = False
        self.bridge = _Bridge()
        self.bridge.stopped.connect(self._finished)

        v = QVBoxLayout(self)
        intro = QLabel("Press <b>Record</b>, then type and click as you want the macro to. "
                       "Press <b>Esc</b> or <b>Stop</b> when done. Keys still reach your apps while "
                       "recording, so you can record in a game or editor.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(intro)

        opts = QHBoxLayout()
        self.include_mouse = QCheckBox("Include mouse clicks")
        self.include_mouse.setChecked(True)
        self.timing = QComboBox()
        self.timing.addItem("Timing as recorded", "recorded")
        self.timing.addItem("Fixed gap", "fixed")
        self.timing.addItem("No waits", "none")
        self.gap = QSpinBox()
        self.gap.setRange(10, 2000)
        self.gap.setSingleStep(10)
        self.gap.setSuffix(" ms")
        self.gap.setValue(50)
        for w in (self.include_mouse, self.timing, self.gap):
            opts.addWidget(w)
        opts.addStretch(1)
        v.addLayout(opts)
        self.include_mouse.toggled.connect(self._refresh)
        self.timing.currentIndexChanged.connect(self._refresh)
        self.gap.valueChanged.connect(self._refresh)

        row = QHBoxLayout()
        self.record_btn = QPushButton("● Record")
        self.record_btn.setAutoDefault(False)
        self.record_btn.clicked.connect(self._toggle)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        row.addWidget(self.record_btn)
        row.addWidget(self.status, 1)
        v.addLayout(row)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(96)
        self.preview.setPlaceholderText("Recorded steps appear here.")
        v.addWidget(self.preview)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Use these steps")
        for b in self.buttons.buttons():
            b.setAutoDefault(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)
        self._show_state()

    # ---- recording ------------------------------------------------------------------------
    def _toggle(self):
        if self.rec:
            self.by_button = True
            self.rec.stop()
        else:
            self.start()

    def start(self):
        try:
            self.rec = recorder.Recorder(stop_keys=("KEY_ESC",), on_stop=self.bridge.stopped.emit,
                                         devices=self._devices)
        except ImportError:
            self._error("python-evdev isn't installed, so keys can't be recorded.")
            return
        if not self.rec.devices:
            hint = (" Add yourself to the <b>input</b> group and log in again." if self.rec.denied
                    else "")
            self.rec = None
            self._error("No keyboard or mouse could be read." + hint)
            return
        self.events, self.by_button = [], False
        QApplication.instance().installEventFilter(self)
        self.rec.start()
        self.timer.start()
        self._show_state()

    def _tick(self):
        if self.rec:
            self.events = self.rec.snapshot()
            self._refresh(live=True)

    def _finished(self):
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)
        if self.rec:
            self.events = self.rec.snapshot()
            self.rec.join(1)
        self.rec = None
        self._refresh()
        self._show_state()

    def _error(self, msg):
        self.status.setText(f"<span style='color:#da4453'>{msg}</span>")

    # ---- result ---------------------------------------------------------------------------
    def _steps(self, live=False):
        cleaned = recorder.clean_events(self.events, include_mouse=self.include_mouse.isChecked(),
                                        drop_last_click=self.by_button and not live)
        mode = self.timing.currentData()
        return recorder.events_to_steps(cleaned, delays=mode == "recorded",
                                        fixed_ms=self.gap.value() if mode == "fixed" else 0)

    def _refresh(self, *_a, live=False):
        self.gap.setVisible(self.timing.currentData() == "fixed")
        steps, truncated = self._steps(live=live is True)
        self.steps = steps
        self.preview.setPlainText(actions.format_macro(steps) if steps else "")
        if not self.rec:
            if truncated:
                self.status.setText(f"Kept the first {actions.MAX_MACRO_STEPS} steps.")
            elif steps:
                total = sum(s["ms"] for s in steps if s["op"] == "wait")
                self.status.setText(f"✓ {len(steps)} step(s), {total} ms of waits.")
        self.ok.setEnabled(bool(steps) and not self.rec)

    def _show_state(self):
        recording = self.rec is not None
        self.record_btn.setText("■ Stop" if recording else ("● Record again" if self.events else "● Record"))
        for w in (self.include_mouse, self.timing, self.gap):
            w.setEnabled(not recording)
        if recording:
            self.status.setText("<b style='color:#da4453'>Recording…</b> press Esc or Stop to finish.")
        elif not self.events:
            self.status.setText("")
        self.ok.setEnabled(bool(getattr(self, "steps", None)) and not recording)

    def result_text(self) -> str:
        return actions.format_macro(self.steps) if getattr(self, "steps", None) else ""

    # While recording, keys belong to the macro: don't let Enter accept, Esc cancel or Space press
    # a focused button. Filtered app-wide because key events go to the focused child first.
    def eventFilter(self, obj, e):
        if self.rec and e.type() in self.KEY_EVENTS:
            return True
        return False

    def done(self, r):
        if self.rec:
            self.rec.on_stop = None
            self.rec.stop()
            self.rec = None
            self.timer.stop()
            QApplication.instance().removeEventFilter(self)
        super().done(r)
