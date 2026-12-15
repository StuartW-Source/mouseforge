""""Detect a button": press anything on the mouse to see which button it is and what it does.

It stays open and changes nothing; "Change what it does…" closes it with result_name set.
"""

from __future__ import annotations

import html

from PyQt6.QtCore import QSocketNotifier, Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import buttonprobe, devices
from .press_watch import outputs


def _own_job(action: dict | None) -> bool:
    """Does the button (also) still send itself?"""
    if not action or action.get("type") in (None, "default"):
        return True
    return action["type"] in ("taphold", "gesture") and (action.get("tap") or {}).get("type") in (None, "default")


def pressed(name: str, twin: bool, buttons: dict, chords=()) -> list[str]:
    """The inputs that may have been pressed for `name` to arrive ("A+B" for a chord). While the remap
    service holds the mouse (twin) a changed button arrives as whatever it was set to send."""
    if not twin:
        return [name]
    out = [name] if _own_job(buttons.get(name)) else []
    out += [c for c, a in buttons.items() if name in outputs(a) and c not in out]
    out += ["+".join(c["buttons"]) for c in chords if name in outputs(c["action"])]
    if len(out) > 1 and name.startswith("KEY_") and out[0] == name:
        del out[0]   # far likelier the button set to send this key than one that always does
    return out or [name]


class DetectButtonDialog(QDialog):
    """buttons and chords: what's set now. about(code) -> (what it does, can it be changed)."""

    def __init__(self, parent, mouse, buttons: dict | None = None, chords=(), about=None):
        super().__init__(parent)
        self.setWindowTitle("Detect a button")
        self.setMinimumWidth(460)
        self.buttons, self.chords = buttons or {}, chords
        self.about = about or (lambda code: ("", True))
        self.code: str | None = None          # the button last pressed, when it's certain which
        self.result_name: str | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        self.msg = QLabel("Press any button on your mouse, or turn the wheel, to see which one it is and what it "
                          "does. Nothing is changed. To try left click, click on an empty part of this window.")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.name = QLabel("Waiting for a press…")
        self.name.setObjectName("pageTitle")
        self.name.setWordWrap(True)
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.does = QLabel("If nothing shows up, the button is handled inside the mouse (like most DPI buttons), or "
                           "you've set it to something that sends nothing, like sniper or a command.")
        self.does.setWordWrap(True)
        self.does.setTextFormat(Qt.TextFormat.RichText)
        self.does.setMinimumHeight(3 * self.fontMetrics().lineSpacing())
        self.does.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.name)
        lay.addWidget(self.does)
        row = QHBoxLayout()
        self.change = QPushButton("Change what it does…")
        self.change.setEnabled(False)
        self.change.clicked.connect(self._change)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        row.addWidget(self.change)
        row.addStretch(1)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        for b in (self.change, self.close_btn):   # a side panel may send Enter or Space
            b.setAutoDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus()
        self.listener = None
        self.notifiers = []
        try:
            self.listener = buttonprobe.Listener(mouse, ignore=set())
        except Exception as e:
            self._failed(f"Can't listen to the mouse: {e}")
            return
        if not self.listener.devs:
            self._failed("Can't open the mouse's input devices. Run Setup check to see what's missing.")
            return
        for fd in self.listener.fds():
            n = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
            n.activated.connect(self._readable)
            self.notifiers.append(n)

    def _failed(self, why: str):
        self.msg.setText(why)
        self.name.hide()
        self.does.hide()
        self.change.hide()

    def _readable(self, *_):
        if not self.listener:
            return
        events = self.listener.read()
        if self.listener.lost:   # its file stays "readable" forever
            self._stop()
            self.code = None
            self.change.setEnabled(False)
            self.name.setText("The mouse was disconnected")
            self.does.setText("Close this window and open it again.")
            return
        for name, twin in events:
            if name == "BTN_LEFT" and (self.change.underMouse() or self.close_btn.underMouse()):
                continue   # that click is for this window
            self._show(pressed(name, twin, self.buttons, self.chords))

    def _show(self, codes: list[str]):
        label = lambda code: " + ".join(devices.code_label(c) for c in code.split("+"))  # noqa: E731
        self.name.setText(" or ".join(label(c) for c in codes))
        self.code = codes[0] if len(codes) == 1 and "+" not in codes[0] else None
        if self.code:
            text, can_change = self.about(self.code)
            self.does.setText(html.escape(text) + f"<br><small>Sends {html.escape(self.code)}</small>"
                              if text == NORMAL else html.escape(text))
        else:
            can_change = False
            self.does.setText("Two buttons pressed together (a chord)." if len(codes) == 1 else
                              "These send the same thing, so they can't be told apart by pressing them. To change "
                              "one, close this and click it on the page.")
        self.change.setEnabled(can_change)

    def _change(self):
        self.result_name = self.code
        self.accept()

    def _stop(self):
        for n in self.notifiers:
            n.setEnabled(False)
        self.notifiers = []
        if self.listener:
            self.listener.close()
            self.listener = None

    def done(self, r):
        self._stop()
        super().done(r)


NORMAL = "Does its normal job (not changed)."
