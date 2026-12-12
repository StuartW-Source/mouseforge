"""Mouse tester: real polling rate vs the setting, DPI accuracy, and click chatter (worn-switch double clicks)."""

from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QHeaderView,
                             QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                             QWidget)

from .. import devices
from ..hzmeter import HzMonitor, nearest_rate, verdict



def button_label(code: int) -> str:
    return devices.code_label(devices.code_name(code))

VERDICT_COLORS = {"ok": "#27ae60", "low": "#da4453", "high": "#f67400", "unknown": "palette(placeholder-text)"}


class ClickMeter:
    """Counts clicks per button and flags presses that come suspiciously soon after a release."""

    def __init__(self, threshold_ms: int = 60):
        self.threshold = threshold_ms / 1000
        self.reset()

    def reset(self):
        self.stats: dict[int, dict] = {}
        self.last_release: dict[int, float] = {}

    def key(self, code: int, value: int, ts: float):
        st = self.stats.setdefault(code, {"clicks": 0, "chatter": 0, "min_gap": None})
        if value == 1:
            st["clicks"] += 1
            rel = self.last_release.get(code)
            if rel is not None:
                gap = ts - rel
                st["min_gap"] = gap if st["min_gap"] is None else min(st["min_gap"], gap)
                if gap < self.threshold:
                    st["chatter"] += 1
        elif value == 0:
            self.last_release[code] = ts


class MouseTester(QDialog):
    def __init__(self, parent, mouse, expected_dpi: int | None = None, expected_hz: int | None = None,
                 expected_note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(f"Test mouse: {mouse.name}")
        self.resize(620, 480)
        self.expected_dpi = expected_dpi
        self.expected_hz, self.expected_note = expected_hz, expected_note
        self.clicks = ClickMeter()
        self.clicks_lock = threading.Lock()
        self.clicks_changed = False
        self.monitor = HzMonitor(mouse, on_key=self._on_key)
        self.rate = self.monitor.rate      # kept for callers/tests that look at the meter directly

        v = QVBoxLayout(self)
        self.source = QLabel()
        self.source.setWordWrap(True)
        self.source.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.source)
        tabs = QTabWidget()
        v.addWidget(tabs, 1)

        # polling rate
        w = QWidget(); f = QVBoxLayout(w)
        f.addWidget(QLabel("Move the mouse quickly in circles. The rate shown is how often the mouse actually "
                           "reports, measured from the kernel's timestamps.", wordWrap=True))
        self.rate_big = QLabel("–")
        self.rate_big.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rate_big.setStyleSheet("font-size: 32pt; font-weight: bold;")
        f.addWidget(self.rate_big)
        self.rate_detail = QLabel("")
        self.rate_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f.addWidget(self.rate_detail)
        self.rate_verdict = QLabel("")
        self.rate_verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rate_verdict.setWordWrap(True)
        self.rate_verdict.setTextFormat(Qt.TextFormat.RichText)
        f.addWidget(self.rate_verdict)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset_rate)
        f.addWidget(reset, 0, Qt.AlignmentFlag.AlignCenter)
        f.addStretch()
        tabs.addTab(w, "Polling rate")

        # DPI
        w = QWidget(); f = QFormLayout(w)
        f.addRow(QLabel("Place a ruler along the mouse's path, then:<br>"
                        "<b>1.</b> Choose the distance and press <b>Start measuring</b>.<br>"
                        "<b>2.</b> Line the mouse up with the ruler, <b>hold the left button</b> and drag the mouse "
                        "that distance to the right.<br>"
                        "<b>3.</b> <b>Let go</b>: the result appears straight away.<br>"
                        "<small>No mouse button handy? Press <b>Space</b> to start, and Space again to stop. "
                        "Pointer speed and acceleration don't affect this: it counts the sensor's raw movement."
                        "</small>", wordWrap=True, textFormat=Qt.TextFormat.RichText))
        self.distance = QDoubleSpinBox()
        self.distance.setRange(1, 100)
        self.distance.setValue(10)
        self.distance.setSuffix(" cm")
        f.addRow("Distance", self.distance)
        row = QHBoxLayout()
        self.dpi_btn = QPushButton("Start measuring")
        self.dpi_btn.clicked.connect(self._dpi_arm)
        row.addWidget(self.dpi_btn)
        self.dpi_state = QLabel("")
        self.dpi_state.setWordWrap(True)
        row.addWidget(self.dpi_state, 1)
        f.addRow("", row)
        self.dpi_live = QLabel("–")
        f.addRow("Counts", self.dpi_live)
        self.dpi_result = QLabel("")
        self.dpi_result.setStyleSheet("font-size: 16pt; font-weight: bold;")
        self.dpi_result.setWordWrap(True)
        f.addRow("Measured", self.dpi_result)
        self.tabs = tabs
        self.dpi_tab = tabs.addTab(w, "DPI check")
        self._dpi_shown = None

        # clicks
        w = QWidget(); f = QVBoxLayout(w)
        f.addWidget(QLabel("Click each button normally for a while. Worn switches sometimes register one click as "
                           "two: those show up as suspicious double clicks. Raising the click debounce (Advanced "
                           "tab, where supported) usually fixes it.", wordWrap=True))
        row = QHBoxLayout()
        row.addWidget(QLabel("Flag a press that comes sooner than"))
        self.threshold = QSpinBox()
        self.threshold.setRange(10, 200)
        self.threshold.setValue(60)
        self.threshold.setSuffix(" ms after a release")
        self.threshold.valueChanged.connect(self._set_threshold)
        row.addWidget(self.threshold)
        row.addStretch()
        f.addLayout(row)
        self.click_table = QTableWidget(0, 4)
        self.click_table.setHorizontalHeaderLabels(["Button", "Clicks", "Suspicious", "Shortest gap"])
        self.click_table.horizontalHeaderItem(2).setToolTip("Presses that came sooner after a release than the "
                                                            "limit above: likely double clicks from a worn switch")
        self.click_table.verticalHeader().setVisible(False)
        self.click_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.click_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        f.addWidget(self.click_table)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset_clicks)
        f.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        tabs.addTab(w, "Click test")

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

        if not self.monitor.start():
            detail = "; ".join(self.monitor.errors) or "no input nodes"
            hint = "" if self.monitor.via == "blocked" else "<br>You need to be in the <code>input</code> group."
            self.source.setText(f"<b>Can't read the mouse:</b> {detail}{hint}")
        else:
            color = "#f67400" if self.monitor.via == "remapper" else "palette(window-text)"
            self.source.setText(f"<span style='color:{color}'>{self.monitor.note}</span>")
        self.reader = self.monitor.thread
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh)
        self.timer.start(150)

    # -- data from the reader thread -----------------------------------------
    def _on_key(self, code, value, ts):
        if devices.is_mouse_button(code):
            with self.clicks_lock:
                self.clicks.key(code, value, ts)
                self.clicks_changed = True

    @property
    def dropped(self):
        return self.monitor.dropped

    # -- UI ---------------------------------------------------------------------
    def _reset_rate(self):
        self.monitor.reset()
        self.rate_big.setText("–")
        self.rate_detail.setText("")
        self.rate_verdict.setText("")

    def _reset_clicks(self):
        with self.clicks_lock:
            self.clicks.reset()
        self._refresh_clicks()

    def _set_threshold(self, ms):
        with self.clicks_lock:
            self.clicks.threshold = ms / 1000

    def _refresh(self):
        snap = self.monitor.snapshot()
        hz, peak = snap["hz"], snap["peak"]
        with self.clicks_lock:
            clicks_changed, self.clicks_changed = self.clicks_changed, False
        if clicks_changed:
            self._refresh_clicks()
        if hz:
            self.rate_big.setText(f"{hz:,.0f} Hz")
            detail = f"peak {peak:,.0f} Hz"
            if self.expected_hz:
                detail += f" · expected {self.expected_hz:,} Hz ({self.expected_note})"
            else:
                detail += f" · looks like a {nearest_rate(peak)} Hz setting"
            self.rate_detail.setText(detail)
            kind, msg = verdict(peak, self.expected_hz)
            if self.expected_hz:
                mark = {"ok": "✓", "low": "✗", "high": "!"}.get(kind, "")
                self.rate_verdict.setText(f"<span style='color:{VERDICT_COLORS[kind]}'><b>{mark} {msg}</b></span>")
        self._refresh_dpi()
        if snap["dropped"] and not getattr(self, "_drop_warned", False):
            self._drop_warned = True
            self.source.setText(self.source.text() + "<br><span style='color:#da4453'>Some events were dropped "
                                "because the system was busy, so results may be off. Close heavy apps and press "
                                "Reset.</span>")

    def _dpi_arm(self):
        self.monitor.arm_dpi()
        self.dpi_result.setText("")
        self.dpi_live.setText("–")
        self._refresh_dpi()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Space and self.tabs.currentIndex() == self.dpi_tab:
            self.monitor.toggle_dpi_manual()
            self._refresh_dpi()
            return
        super().keyPressEvent(e)

    def _dpi_toggle(self):   # used by tests: start / stop counting without a button press
        self.monitor.toggle_dpi_manual()
        self._refresh_dpi()

    def _refresh_dpi(self):
        with self.monitor.lock:
            state, counts, result = self.monitor.dpi_state, self.monitor.counts_x, self.monitor.dpi_result_counts
        cm = self.distance.value()
        if state == "armed":
            self.dpi_state.setText(f"<b>Ready.</b> Hold the left button, drag {cm:g} cm to the right, let go.")
            self.dpi_btn.setText("Start measuring")
        elif state == "measuring":
            self.dpi_state.setText(f"<b>Measuring…</b> let go (or press Space) after {cm:g} cm.")
            self.dpi_live.setText(f"{abs(counts or 0):,}")
        elif state == "done" and self._dpi_shown != (result, cm):
            self._dpi_shown = (result, cm)
            self.dpi_btn.setText("Measure again")
            self.dpi_state.setText("")
            self.dpi_live.setText(f"{result:,}")
            dpi = result / (cm / 2.54)
            text = f"{dpi:,.0f} DPI"
            if result < 50:
                text = "Hardly any movement recorded. Press Start measuring and try again."
            elif self.expected_dpi:
                diff = (dpi - self.expected_dpi) / self.expected_dpi * 100
                verdict = "matches" if abs(diff) <= 5 else ("lower than" if diff < 0 else "higher than")
                text += f"  ({diff:+.0f}%: {verdict} the {self.expected_dpi} DPI stage)"
            self.dpi_result.setText(text)

    def _refresh_clicks(self):
        with self.clicks_lock:
            rows = sorted((k, dict(v)) for k, v in self.clicks.stats.items())
        self.click_table.setRowCount(len(rows))
        for r, (code, st) in enumerate(rows):
            gap = f"{st['min_gap'] * 1000:.0f} ms" if st["min_gap"] is not None else "–"
            vals = [button_label(code), str(st["clicks"]), str(st["chatter"]), gap]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c == 2 and st["chatter"]:
                    it.setForeground(Qt.GlobalColor.red)
                self.click_table.setItem(r, c, it)

    def done(self, r):
        self.monitor.stop()
        super().done(r)
