"""The Buttons page's drawing: a mouse with a label for each button saying what it does.

Only buttons whose place is certain are on the drawing (left, right, wheel, back, forward). The rest are
listed under it, because a picture that points at the wrong button is worse than no picture.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QTransform
from PyQt6.QtWidgets import QGridLayout, QGroupBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from . import theme

FLASH_MS = 400
MMO = re.compile(r"naga|scimitar|\bg600\b|aerox 9|\bmmo\b", re.I)   # mice known to have a thumb grid
SLOTS = {"BTN_LEFT": "left", "BTN_RIGHT": "right", "BTN_MIDDLE": "middle", "WHEEL_UP": "up", "WHEEL_DOWN": "down",
         "WHEEL_LEFT": "tilt_left", "WHEEL_RIGHT": "tilt_right"}
LEFT_COLUMN = ("left", "tilt_left", "forward", "back")                 # top to bottom, so lines don't cross
RIGHT_COLUMN = ("right", "up", "tilt_right", "middle", "down")


@dataclass
class Entry:
    """One input as shown: kind is "default", "set" (changed), "same" (follows the profile) or "locked"."""
    code: str
    label: str
    text: str
    kind: str = "default"


def has_grid(name: str, codes) -> bool:
    """Draw a thumb grid? Not judged by the number of buttons: many mice report more than they have."""
    return bool(MMO.search(name or "")) or sum(c.startswith("KEY_") for c in codes) >= 6


def place(codes, grid: bool) -> tuple[dict[str, str], list[str]]:
    """({code: place on the drawing}, codes whose place isn't certain)."""
    slots = dict(SLOTS)
    if not grid:
        codes = list(codes)
        pair = ("BTN_SIDE", "BTN_EXTRA") if {"BTN_SIDE", "BTN_EXTRA"} & set(codes) else ("BTN_BACK", "BTN_FORWARD")
        slots[pair[0]], slots[pair[1]] = "back", "forward"
    return {c: slots[c] for c in codes if c in slots}, [c for c in codes if c not in slots]


class Callout(QPushButton):
    """A two-line button: the input, and what it does."""
    hovered = pyqtSignal(bool)

    def __init__(self, entry: Entry, parent=None):
        super().__init__(parent)
        self.setObjectName("callout")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.lit = False
        self.set_entry(entry)

    def set_entry(self, e: Entry):
        self.entry = e
        self.setEnabled(e.kind != "locked")
        self.setAccessibleName(f"{e.label}: {e.text}")
        self.setToolTip(f"{e.label}: {e.text}")
        self.update()

    def set_lit(self, on: bool):
        self.lit = on
        self.update()

    def sizeHint(self):
        return QSize(150, 2 * self.fontMetrics().height() + 14)

    def minimumSizeHint(self):
        return QSize(90, self.sizeHint().height())

    def enterEvent(self, ev):
        super().enterEvent(ev)
        self.hovered.emit(True)

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        self.hovered.emit(False)

    def paintEvent(self, ev):
        super().paintEvent(ev)
        c = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.lit or self.hasFocus():
            p.setPen(QPen(QColor(c.accent), 2))
            p.setBrush(QColor(c.accent_soft) if self.lit else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)
        box = self.rect().adjusted(11, 5, -11, -5)
        small = self.font()
        small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85))
        half = box.height() // 2
        p.setFont(small)
        p.setPen(QColor(c.muted))
        p.drawText(box.adjusted(0, 0, 0, -half), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.entry.label, Qt.TextElideMode.ElideRight, box.width()))
        font = self.font()
        font.setBold(self.entry.kind == "set")
        p.setFont(font)
        p.setPen(QColor(c.text if self.entry.kind == "set" else c.muted))
        p.drawText(box.adjusted(0, half, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.entry.text, Qt.TextElideMode.ElideRight, box.width()))


def _body() -> QPainterPath:
    p = QPainterPath(QPointF(100, 0))
    p.cubicTo(165, 0, 188, 40, 186, 110)
    p.cubicTo(184, 160, 196, 200, 194, 240)
    p.cubicTo(190, 300, 150, 320, 100, 320)
    p.cubicTo(50, 320, 10, 300, 6, 240)
    p.cubicTo(4, 200, 16, 160, 14, 110)
    p.cubicTo(12, 40, 35, 0, 100, 0)
    return p


def _rounded(x, y, w, h, r) -> QPainterPath:
    p = QPainterPath()
    p.addRoundedRect(QRectF(x, y, w, h), r, r)
    return p


def _chevron(x, y, dx, dy) -> QPainterPath:
    """A small arrow head at x, y pointing along dx, dy."""
    p = QPainterPath(QPointF(x - 5 * dy - 3 * dx, y - 5 * dx - 3 * dy))
    p.lineTo(x + 3 * dx, y + 3 * dy)
    p.lineTo(x + 5 * dy - 3 * dx, y + 5 * dx - 3 * dy)
    return p


BODY = _body()
W, H = 200, 320                       # the drawing's own units; shapes below use them too
_gap = _rounded(84, 18, 32, 140, 12)  # the wheel's well, cut out of the main buttons
SHAPES = {
    "left": BODY.intersected(_rounded(-20, -20, 118, 158, 14)).subtracted(_gap),
    "right": BODY.intersected(_rounded(102, -20, 118, 158, 14)).subtracted(_gap),
    "middle": _rounded(92, 46, 16, 56, 8),
    "up": _chevron(100, 33, 0, -1), "down": _chevron(100, 115, 0, 1),
    "tilt_left": _chevron(78, 74, -1, 0), "tilt_right": _chevron(122, 74, 1, 0),
    "forward": _rounded(5, 146, 17, 40, 7), "back": _rounded(3, 192, 17, 44, 7),
}
LINES = ("up", "down", "tilt_left", "tilt_right")     # drawn as lines, clicked in a box around them
HIT = {k: (_rounded(*(s.boundingRect().adjusted(-7, -6, 7, 6).getRect()), 3) if k in LINES else s)
       for k, s in SHAPES.items()}
ANCHORS = {"left": (50, 62), "right": (150, 34), "middle": (100, 84), "up": (100, 33), "down": (100, 115),
           "tilt_left": (78, 74), "tilt_right": (122, 74), "forward": (13, 166), "back": (11, 214)}
GRID = [_rounded(14 + col * 17, 146 + row * 23, 14, 19, 4) for row in range(4) for col in range(3)]


class MouseDrawing(QWidget):
    """The mouse, with room for labels on both sides and lines to them."""
    clicked = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.slots: dict[str, str] = {}
        self.callouts: dict[str, Callout] = {}
        self.grid = False
        self.lit: str | None = None     # pressed on the real mouse just now
        self.hover: str | None = None
        self.setFixedHeight(344)
        self.setMinimumWidth(440)
        self.setMouseTracking(True)

    def set_buttons(self, slots: dict[str, str], callouts: dict[str, Callout], grid: bool):
        self.slots, self.callouts, self.grid = slots, callouts, grid
        self.hover = None
        self._arrange()
        self.update()

    # -- geometry
    def _transform(self) -> QTransform:
        s = (self.height() - 20) / H
        return QTransform().translate((self.width() - W * s) / 2, 10).scale(s, s)

    def body_rect(self):
        return self._transform().mapRect(BODY.boundingRect()).toRect()

    def anchors(self) -> dict[str, QPointF]:
        t = self._transform()
        return {c: t.map(QPointF(*ANCHORS[s])) for c, s in self.slots.items()}

    def _arrange(self):
        body = self.body_rect()
        width = max(90, min(260, body.left() - 24))
        by_slot = {s: self.callouts[c] for c, s in self.slots.items() if c in self.callouts}
        for column, x in ((LEFT_COLUMN, body.left() - 24 - width), (RIGHT_COLUMN, body.right() + 24)):
            rows = [by_slot[s] for s in column if s in by_slot]
            if not rows:
                continue
            h = rows[0].sizeHint().height()
            gap = min(26, (self.height() - h * len(rows)) // len(rows))
            y = (self.height() - h * len(rows) - gap * (len(rows) - 1)) // 2
            for c in rows:
                c.setGeometry(x, y, width, h)
                y += h + gap

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._arrange()

    # -- mouse
    def _at(self, pos) -> str | None:
        back, ok = self._transform().inverted()
        p = back.map(QPointF(pos))
        for slot in (*LINES, "middle", "forward", "back", "left", "right"):
            if HIT[slot].contains(p):
                return next((c for c, s in self.slots.items() if s == slot), None)
        return None

    def _enabled(self, code) -> bool:
        return code in self.callouts and self.callouts[code].isEnabled()

    def set_hover(self, code: str | None):
        if code != self.hover:
            self.hover = code
            self.update()

    def mouseMoveEvent(self, ev):
        code = self._at(ev.position())
        self.set_hover(code)
        self.setCursor(Qt.CursorShape.PointingHandCursor if code and self._enabled(code)
                       else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, ev):
        self.set_hover(None)

    def mouseReleaseEvent(self, ev):
        code = self._at(ev.position())
        if ev.button() == Qt.MouseButton.LeftButton and code and self._enabled(code):
            self.clicked.emit(code)

    # -- painting
    def paintEvent(self, _ev):
        c = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        line = QColor(c.muted)
        line.setAlpha(150)
        edge = QPen(line, 1.5)
        edge.setCapStyle(Qt.PenCapStyle.RoundCap)
        accent = QPen(QColor(c.accent), 2)
        accent.setCapStyle(Qt.PenCapStyle.RoundCap)
        code_at = {s: code for code, s in self.slots.items()}
        p.save()
        p.setTransform(self._transform(), True)
        p.setPen(edge)
        p.setBrush(QColor(c.card))
        p.drawPath(BODY)
        for slot, shape in SHAPES.items():
            code = code_at.get(slot)
            if code is None and slot not in ("left", "right", "middle"):
                continue   # this mouse doesn't have it
            lit, hover = code and code == self.lit, code and code == self.hover
            changed = code in self.callouts and self.callouts[code].entry.kind == "set"
            p.setPen(accent if lit or hover or (changed and slot in LINES) else edge)
            if slot in LINES:
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                p.setBrush(QColor(c.accent if lit else c.accent_soft if hover or changed else c.field))
            p.drawPath(shape)
        if self.grid:
            p.setPen(edge)
            p.setBrush(QColor(c.field))
            for cell in GRID:
                p.drawPath(cell)
        p.restore()
        for code, at in self.anchors().items():
            box = self.callouts[code].geometry() if code in self.callouts else None
            if box is None:
                continue
            on = code in (self.lit, self.hover)
            left = box.center().x() < at.x()
            start = QPointF(box.right() + 1 if left else box.left(), box.center().y())
            bend = QPointF(start.x() + (12 if left else -12), start.y())
            p.setPen(QPen(QColor(c.accent), 2) if on else QPen(line, 1))
            p.drawLine(start, bend)
            p.drawLine(bend, at)
            if self.slots[code] in LINES:
                continue   # a dot would hide the arrow
            p.setBrush(QColor(c.accent if on else c.muted))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(at, 3, 3)


class ButtonsView(QWidget):
    """The drawing plus the buttons whose place isn't known. clicked(code) when one is chosen."""
    clicked = pyqtSignal(str)

    def __init__(self, mouse_name: str = ""):
        super().__init__()
        self.mouse_name = mouse_name
        self.callouts: dict[str, Callout] = {}
        self.placed: dict[str, Callout] = {}
        self.others: dict[str, Callout] = {}
        self._layout_key = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.mouse = MouseDrawing()
        self.mouse.clicked.connect(self.clicked)
        lay.addWidget(self.mouse)
        self.other_box = QGroupBox("Other buttons")
        self.other_grid = QGridLayout(self.other_box)
        self.other_grid.setSpacing(8)
        lay.addWidget(self.other_box)
        self._flash = QTimer(self)
        self._flash.setSingleShot(True)
        self._flash.setInterval(FLASH_MS)
        self._flash.timeout.connect(lambda: self._light(None))

    def set_entries(self, entries: list[Entry]):
        codes = [e.code for e in entries]
        grid = has_grid(self.mouse_name, codes)
        if (codes, grid) != self._layout_key:
            self._rebuild(entries, grid)
            self._layout_key = (codes, grid)
        for e in entries:
            self.callouts[e.code].set_entry(e)
        self.mouse.update()

    def _rebuild(self, entries: list[Entry], grid: bool):
        for c in self.callouts.values():
            c.hide()
            c.deleteLater()
        slots, others = place([e.code for e in entries], grid)
        self.callouts = {}
        for e in entries:
            c = self.callouts[e.code] = Callout(e, self.mouse if e.code in slots else self.other_box)
            c.clicked.connect(lambda _=False, code=e.code: self.clicked.emit(code))
            if e.code in slots:
                c.hovered.connect(lambda on, code=e.code: self.mouse.set_hover(code if on else None))
            c.show()
        self.placed = {code: self.callouts[code] for code in slots}
        self.others = {code: self.callouts[code] for code in others}
        for i, c in enumerate(self.others.values()):
            self.other_grid.addWidget(c, i // 3, i % 3)
        self.other_box.setVisible(bool(others))
        self.mouse.set_buttons(slots, self.placed, grid)

    def _light(self, code: str | None):
        for c, w in self.callouts.items():
            if w.lit != (c == code):
                w.set_lit(c == code)
        self.mouse.lit = code
        self.mouse.update()

    def flash(self, code: str):
        """Show that this button was pressed on the real mouse."""
        if code in self.callouts:
            self._light(code)
            self._flash.start()
