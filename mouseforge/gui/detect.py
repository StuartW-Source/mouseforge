""""Detect a button": press any button on the mouse and find out what it sends."""

from __future__ import annotations

from PyQt6.QtCore import QSocketNotifier, Qt, QTimer
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from .. import buttonprobe, devices


class DetectButtonDialog(QDialog):
    """Listens on every event node of the mouse; result_name is the pressed input's profile name."""

    def __init__(self, parent, mouse):
        super().__init__(parent)
        self.setWindowTitle("Detect a button")
        self.result_name: str | None = None
        lay = QVBoxLayout(self)
        self.msg = QLabel("Press the button you want to set up (any button except left click).\n\n"
                          "This also finds buttons that send keyboard keys, such as MMO side-panel buttons.")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.listener = None
        self.notifiers = []
        try:
            self.listener = buttonprobe.Listener(mouse)
        except Exception as e:
            self.msg.setText(f"Can't listen to the mouse: {e}")
            return
        if not self.listener.devs:
            self.msg.setText("Can't open the mouse's input devices. Run `mouseforge doctor` to check permissions.")
            return
        for fd in self.listener.fds():
            n = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
            n.activated.connect(self._readable)
            self.notifiers.append(n)

    def _readable(self, *_):
        names = self.listener.poll() if self.listener else []
        if names and self.result_name is None:
            self.result_name = names[0]
            self.msg.setText(f"Got it: <b>{devices.code_label(names[0])}</b> ({names[0]})")
            self.msg.setTextFormat(Qt.TextFormat.RichText)
            QTimer.singleShot(600, self.accept)

    def done(self, r):
        for n in self.notifiers:
            n.setEnabled(False)
        if self.listener:
            self.listener.close()
            self.listener = None
        super().done(r)
