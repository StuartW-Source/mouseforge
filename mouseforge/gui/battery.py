"""Battery polling, low-battery notifications and the tray icon badge."""

from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QObject, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

from .. import battery_history, settings
from ..backends import context_for

GREEN, AMBER, RED = QColor("#27ae60"), QColor("#f67400"), QColor("#da4453")


def level_color(pct: int | None, low: int, critical: int) -> QColor:
    if pct is None:
        return QColor("#7f8c8d")
    if pct <= critical:
        return RED
    if pct <= low:
        return AMBER
    return GREEN


def describe(b: dict | None) -> str:
    if not b:
        return "no battery"
    if b.get("status") == "asleep":
        return "mouse asleep"
    if b.get("percent") is None:
        return b.get("status", "unknown")
    return f"{b['percent']}%" + (" (charging)" if b.get("charging") else "")


def badge_icon(base: QIcon, b: dict | None, low: int, critical: int, size: int = 64) -> QIcon:
    """The app icon with a small battery gauge along the bottom."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    base.paint(p, 0, 0, size, int(size * 0.78))
    if b and b.get("percent") is not None:
        pct = b["percent"]
        h = size * 0.22
        body = QRectF(size * 0.04, size - h - 1, size * 0.84, h)
        tip = QRectF(body.right(), body.top() + h * 0.3, size * 0.08, h * 0.4)
        p.setPen(QPen(QColor("#ffffff"), max(1.0, size / 32)))
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(body, 3, 3)
        p.setBrush(QColor("#ffffff"))
        p.drawRect(tip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(level_color(pct, low, critical))
        inner = body.adjusted(2.5, 2.5, -2.5, -2.5)
        inner.setWidth(max(2.0, inner.width() * pct / 100))
        p.drawRoundedRect(inner, 2, 2)
        if b.get("charging"):
            p.setPen(QPen(QColor("#ffffff")))
            f = p.font()
            f.setPixelSize(int(h * 0.95))
            f.setBold(True)
            p.setFont(f)
            p.drawText(body, Qt.AlignmentFlag.AlignCenter, "⚡")
    p.end()
    return QIcon(pm)


class BatteryMonitor(QObject):
    """Polls every wireless mouse's battery off the GUI thread."""

    updated = pyqtSignal()                 # levels changed
    alert = pyqtSignal(str, str, bool)     # title, body, critical

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mice = []
        self.levels: dict[str, dict | None] = {}     # mouse.group -> battery dict
        self.names: dict[str, str] = {}
        self.checked_at: dict[str, float] = {}
        self._ctx = {}
        self._warned: dict[str, int] = {}           # group -> 0 none / 1 low / 2 critical
        self._busy = threading.Lock()
        self._results = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.collect = QTimer(self)
        self.collect.setInterval(200)
        self.collect.timeout.connect(self._collect)
        self.reconfigure()

    def reconfigure(self):
        self.cfg = settings.load()["battery"]
        self.timer.start(max(15, int(self.cfg.get("interval", 60))) * 1000)

    def set_mice(self, mice):
        self.mice = list(mice)
        groups = {m.group for m in self.mice}
        for g in list(self.levels):
            if g not in groups:
                self.levels.pop(g, None)
                self._ctx.pop(g, None)
        self.poll()

    def poll(self):
        if not self._busy.acquire(blocking=False):
            return
        mice = list(self.mice)

        def work():
            out = []
            try:
                for m in mice:
                    ctx = self._ctx.get(m.group)
                    if ctx is None:
                        ctx = self._ctx[m.group] = context_for(m)
                    try:
                        out.append((m, ctx.battery()))
                    except Exception as e:
                        out.append((m, {"percent": None, "charging": False, "status": f"error: {e}"}))
            finally:
                self._results = out
                self._busy.release()

        threading.Thread(target=work, daemon=True).start()
        self.collect.start()

    def _collect(self):
        if self._busy.locked():
            return
        self.collect.stop()
        results, self._results = self._results, []
        now = time.time()
        for m, b in results:
            self.names[m.group] = m.label
            if b is None:
                self.levels.pop(m.group, None)
                continue
            prev = self.levels.get(m.group)
            # Keep the last good reading while the mouse sleeps
            if b.get("percent") is None and prev and prev.get("percent") is not None:
                b = dict(prev, status=b.get("status", "asleep"), stale=True)
            self.levels[m.group] = b
            self.checked_at[m.group] = now
            try:
                battery_history.record(m.id, b, now)
            except OSError:
                pass
            self._maybe_alert(m, b)
        self.updated.emit()

    def _maybe_alert(self, m, b):
        pct = b.get("percent")
        if pct is None or b.get("stale"):
            return
        low, crit = int(self.cfg.get("low", 20)), int(self.cfg.get("critical", 10))
        level = 2 if pct <= crit else 1 if pct <= low else 0
        warned = self._warned.get(m.group, 0)
        if b.get("charging") or pct > low + 5:
            self._warned[m.group] = 0
            return
        if level > warned:
            self._warned[m.group] = level
            if self.cfg.get("notify", True):
                if level == 2:
                    self.alert.emit(f"{m.label}: battery critical ({pct}%)", "Plug in the charging cable soon.", True)
                else:
                    self.alert.emit(f"{m.label}: battery low ({pct}%)", "Time to charge your mouse.", False)

    def primary(self) -> dict | None:
        """Lowest battery among connected mice (what the tray icon shows)."""
        vals = [b for b in self.levels.values() if b and b.get("percent") is not None]
        return min(vals, key=lambda b: b["percent"]) if vals else None


class BatteryGraph(QWidget):
    """The last few days of battery readings: green while discharging, blue while charging."""

    DAYS = 7

    def __init__(self, parent=None):
        super().__init__(parent)
        self.samples: list[dict] = []
        self.low, self.critical = 20, 10
        self.setMinimumHeight(170)

    def set_samples(self, samples, low=20, critical=10):
        self.samples, self.low, self.critical = list(samples), low, critical
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.PlaceholderText)
        left, right, top, bottom = 40, self.width() - 10, 10, self.height() - 24
        w, h = right - left, bottom - top
        now = time.time()
        t0 = now - self.DAYS * 86400
        x = lambda t: left + (t - t0) / (now - t0) * w  # noqa: E731
        y = lambda pct: bottom - pct / 100 * h  # noqa: E731
        grid = QColor(text)
        grid.setAlpha(60)
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.85))
        p.setFont(f)
        for pct in (0, 25, 50, 75, 100):
            p.setPen(QPen(grid, 1))
            p.drawLine(int(left), int(y(pct)), int(right), int(y(pct)))
            p.setPen(text)
            p.drawText(QRectF(0, y(pct) - 8, left - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{pct}%")
        for pct, col in ((self.low, AMBER), (self.critical, RED)):
            c = QColor(col)
            c.setAlpha(140)
            p.setPen(QPen(c, 1, Qt.PenStyle.DashLine))
            p.drawLine(int(left), int(y(pct)), int(right), int(y(pct)))
        day = time.mktime(time.localtime(t0)[:3] + (0, 0, 0, 0, 0, -1)) + 86400
        while day < now:
            p.setPen(QPen(grid, 1))
            p.drawLine(int(x(day)), int(top), int(x(day)), int(bottom))
            label = time.strftime("%a", time.localtime(day))
            if x(day) + 3 + p.fontMetrics().horizontalAdvance(label) <= self.width():   # no clipped "Su"
                p.setPen(text)
                p.drawText(QRectF(x(day) + 3, bottom + 4, 60, 16), Qt.AlignmentFlag.AlignLeft, label)
            day += 86400
        pts = [s for s in self.samples if s["t"] >= t0]
        if not pts:
            p.setPen(text)
            p.drawText(QRectF(left, top, w, h), Qt.AlignmentFlag.AlignCenter,
                       "No history yet. MouseForge records the level every 5 minutes\n"
                       "while its service (or the tray icon) is running.")
            p.end()
            return
        for a, b in zip(pts, pts[1:]):
            if b["t"] - a["t"] > 6 * 3600:   # a long gap (computer off): don't draw a misleading line
                continue
            p.setPen(QPen(QColor("#3daee9") if b["c"] else level_color(b["p"], self.low, self.critical), 2))
            p.drawLine(int(x(a["t"])), int(y(a["p"])), int(x(b["t"])), int(y(b["p"])))
        last = pts[-1]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3daee9") if last["c"] else level_color(last["p"], self.low, self.critical))
        p.drawEllipse(QRectF(x(last["t"]) - 3.5, y(last["p"]) - 3.5, 7, 7))
        p.end()
