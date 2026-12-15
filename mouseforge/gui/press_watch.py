"""Reports button presses on the real mouse while the Buttons page is open."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QSocketNotifier, pyqtSignal

from .. import buttonprobe


def outputs(value) -> set[str]:
    """Every key, button and wheel step that actions can send. Seen on the remap service's virtual mouse,
    these say nothing about which button was pressed."""
    if isinstance(value, dict):
        out = {f"WHEEL_{str(value.get('direction', 'up')).upper()}"} if value.get("type") == "scroll" else set()
        return out.union(*(outputs(v) for v in value.values()))
    if isinstance(value, (list, tuple)):
        return set().union(*(outputs(v) for v in value))
    return {value} if isinstance(value, str) and value.startswith(("KEY_", "BTN_")) else set()


class PressWatch(QObject):
    pressed = pyqtSignal(str, bool)    # input name, seen on the remap service's virtual mouse

    def __init__(self, parent=None):
        super().__init__(parent)
        self.listener = None
        self.notifiers: list[QSocketNotifier] = []
        self.mouse = None

    @property
    def active(self) -> bool:
        return self.listener is not None

    def start(self, mouse):
        if self.active and self.mouse is mouse:
            return
        self.stop()
        try:
            listener = buttonprobe.Listener(mouse, ignore=set())
        except Exception:   # no python-evdev, or the mouse just left: the page works by clicking
            return
        if not listener.devs:
            listener.close()
            return
        self.listener, self.mouse = listener, mouse
        for fd in listener.fds():
            n = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
            n.activated.connect(self._readable)
            self.notifiers.append(n)

    def stop(self):
        for n in self.notifiers:
            n.setEnabled(False)
            n.deleteLater()
        self.notifiers = []
        if self.listener:
            self.listener.close()
        self.listener = self.mouse = None

    def _readable(self, *_):
        listener = self.listener
        if not listener:
            return
        events = listener.read()
        if listener.lost:    # unplugged: its file stays "readable" forever
            self.stop()
        for name, twin in events:
            self.pressed.emit(name, twin)
