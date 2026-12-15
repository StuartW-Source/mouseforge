"""A macro as a list of steps: pick what each one does, drag them into order."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
                             QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import keyboard
from ..remap import actions
from .widgets import guard_wheel

KINDS = [("click", "Click"), ("keys", "Press keys"), ("down", "Hold down"), ("up", "Let go of"), ("text", "Type text"),
         ("wait", "Wait")]
CLICKS = {code: label for code, label in actions.MOUSE_BUTTONS}


def rows_from(steps: list[dict], chars: dict[str, list[str]]) -> list[tuple[str, object]]:
    """[(kind, value)] to show for a macro. Characters typed one after the other become one Type text row."""
    typed = {tuple(keys): ch for ch, keys in chars.items()}
    out, run = [], []

    def end_run():
        text = "".join(ch for ch, _keys in run)
        if len(run) > 1 and text.strip():
            out.append(("text", text))
        else:
            out.extend(("keys", actions.shortcut_text(keys)) for _ch, keys in run)
        run.clear()
    for st in steps:
        keys = st.get("keys", [])
        if st["op"] == "tap" and tuple(keys) in typed:
            run.append((typed[tuple(keys)], keys))
            continue
        end_run()
        if st["op"] == "wait":
            out.append(("wait", int(st["ms"])))
        elif st["op"] == "tap" and len(keys) == 1 and keys[0] in CLICKS:
            out.append(("click", keys[0]))
        else:
            out.append(("keys" if st["op"] == "tap" else st["op"], actions.shortcut_text(keys)))
    end_run()
    return out


class _Handle(QLabel):
    """Drag to move the step; with the keyboard, the up and down arrows."""

    def __init__(self, row):
        super().__init__("⠿")
        self.row = row
        self.setObjectName("handle")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Drag to move this step (or press the up and down arrow keys)")
        self.setAccessibleName("Move step")
        self.setFixedWidth(20)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.row.owner.drag_to(self.row, self.mapToGlobal(e.position()).y())

    def mouseReleaseEvent(self, e):
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def keyPressEvent(self, e):
        by = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(e.key())
        if by is None:
            return super().keyPressEvent(e)
        i = self.row.owner.rows.index(self.row)
        self.row.owner.move(i, i + by)
        self.setFocus()


class _Row(QWidget):
    def __init__(self, owner: "MacroSteps", kind: str, value=None):
        super().__init__()
        from .action_dialog import KeyRecorder
        self.owner = owner
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.handle = _Handle(self)
        self.kind = QComboBox()
        for k, label in KINDS:
            self.kind.addItem(label, k)
        self.click = QComboBox()
        for code, label in CLICKS.items():
            self.click.addItem(label, code)
        self.keys = KeyRecorder()
        rec = QPushButton("Record")
        rec.setToolTip("Press this, then the key or shortcut")
        rec.setAutoDefault(False)
        rec.clicked.connect(self.keys.start)
        keys = QWidget()
        kl = QHBoxLayout(keys)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.addWidget(self.keys, 1)
        kl.addWidget(rec)
        self.text = QLineEdit()
        self.text.setPlaceholderText("What to type")
        self.ms = QSpinBox()
        self.ms.setRange(1, 10000)
        self.ms.setSingleStep(10)
        self.ms.setSuffix(" ms")
        self.ms.setValue(50)
        self.stack = QStackedWidget()
        self.pages = {"click": self.click, "keys": keys, "down": keys, "up": keys, "text": self.text, "wait": self.ms}
        for w in (self.click, keys, self.text, self.ms):
            self.stack.addWidget(w)
        self.delete = QPushButton("✕")
        self.delete.setObjectName("cross")
        self.delete.setAutoDefault(False)
        self.delete.setToolTip("Remove this step")
        self.delete.setAccessibleName("Remove this step")
        self.delete.setFixedWidth(32)
        self.delete.clicked.connect(lambda: owner.remove(self))
        for w in (self.handle, self.kind):
            h.addWidget(w)
        h.addWidget(self.stack, 1)
        h.addWidget(self.delete)
        for w in (self.kind, self.click, self.ms):
            guard_wheel(w)

        self.kind.setCurrentIndex(self.kind.findData(kind))
        if value is not None:
            if kind == "click":
                self.click.setCurrentIndex(self.click.findData(value))
            elif kind == "text":
                self.text.setText(value)
            elif kind == "wait":
                self.ms.setValue(value)
            else:
                self.keys.setText(value)
        self._show_kind()
        self.kind.currentIndexChanged.connect(self._show_kind)
        for sig in (self.kind.currentIndexChanged, self.click.currentIndexChanged, self.keys.textChanged,
                    self.text.textChanged, self.ms.valueChanged):
            sig.connect(lambda *_: owner.changed.emit())

    def _show_kind(self, *_):
        self.stack.setCurrentWidget(self.pages[self.kind.currentData()])

    def steps(self, chars) -> list[dict]:
        k = self.kind.currentData()
        if k == "click":
            return [{"op": "tap", "keys": [self.click.currentData()]}]
        if k == "wait":
            return [{"op": "wait", "ms": self.ms.value()}]
        if k == "text":
            if not self.text.text():
                raise ValueError("enter the text to type")
            bad = [ch for ch in self.text.text() if ch not in chars]
            if bad:
                raise ValueError(f"your keyboard layout has no key for {bad[0]!r}")
            return [{"op": "tap", "keys": list(chars[ch])} for ch in self.text.text()]
        if not self.keys.text().strip():
            raise ValueError("press Record, or enter a key or shortcut")
        return [{"op": "tap" if k == "keys" else k, "keys": actions.parse_shortcut(self.keys.text())}]


class MacroSteps(QWidget):
    """The list. steps() raises ValueError naming the first step that isn't finished."""

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.layout_name = keyboard.layout()
        self.chars = keyboard.char_keys(*self.layout_name)
        self.rows: list[_Row] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFixedHeight(254)
        self.setMinimumWidth(460)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 6, 0)
        self.lay.setSpacing(6)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.empty = QLabel("No steps yet. Add one below, pick a preset, or press Record and do it once.")
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        self.lay.addWidget(self.empty)
        self.scroll.setWidget(inner)
        v.addWidget(self.scroll)
        self.add_btn = QPushButton("+ Add step")
        self.add_btn.setAutoDefault(False)
        menu = QMenu(self.add_btn)
        for k, label in KINDS:
            menu.addAction(label, lambda k=k: self.add(k))
        self.add_btn.setMenu(menu)

    def _insert(self, kind, value=None) -> _Row:
        row = _Row(self, kind, value)
        self.rows.append(row)
        self.lay.addWidget(row)
        self.empty.hide()
        return row

    def set_steps(self, steps: list[dict]):
        for row in self.rows:
            row.hide()
            row.deleteLater()
        self.rows = []
        for kind, value in rows_from(steps, self.chars):
            self._insert(kind, value)
        self.empty.setVisible(not self.rows)

    def steps(self) -> list[dict]:
        out: list[dict] = []
        for i, row in enumerate(self.rows, 1):
            try:
                out += row.steps(self.chars)
            except ValueError as e:
                raise ValueError(f"Step {i}: {e}") from None
        if len(out) > actions.MAX_MACRO_STEPS:
            raise ValueError(f"macros are limited to {actions.MAX_MACRO_STEPS} steps (each typed character is one)")
        return out

    def has_text(self) -> bool:
        return any(r.kind.currentData() == "text" for r in self.rows)

    def add(self, kind: str):
        row = self._insert(kind)
        row.stack.currentWidget().setFocus()
        if kind in ("keys", "down", "up"):
            row.keys.setFocus()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))
        self.changed.emit()

    def remove(self, row: _Row):
        self.rows.remove(row)
        row.hide()
        row.deleteLater()
        self.empty.setVisible(not self.rows)
        self.changed.emit()

    def move(self, i: int, to: int):
        to = max(0, min(len(self.rows) - 1, to))
        if i == to:
            return
        row = self.rows.pop(i)
        self.rows.insert(to, row)
        self.lay.removeWidget(row)
        self.lay.insertWidget(to + 1, row)   # +1: the "no steps" label comes first
        self.lay.activate()
        self.scroll.ensureWidgetVisible(row, 0, 10)
        self.changed.emit()

    def drag_to(self, row: _Row, global_y: float):
        """Move `row` past every neighbour whose middle the pointer has crossed."""
        i = self.rows.index(row)
        y = global_y - self.scroll.widget().mapToGlobal(self.scroll.widget().rect().topLeft()).y()
        others = [r for r in self.rows if r is not row]
        self.move(i, sum(y > r.y() + r.height() / 2 for r in others))
