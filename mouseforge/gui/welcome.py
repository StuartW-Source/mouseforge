"""First-run walkthrough: your mouse, its driver, button remapping, a starter profile.

It sits on top of the main window, which does the detecting and applying. Nothing is changed without a
click, and commands that need an administrator are only shown, with Copy.
"""

from __future__ import annotations

import html
import re
import subprocess

from PyQt6.QtCore import QRect, QSize, Qt, QTimer
from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                             QPushButton, QStackedWidget, QStyledItemDelegate, QVBoxLayout, QWidget)

from .. import doctor, paths, profiles, settings, sharing
from .device_page import DRIVERS, MARKS

POLL = 1500   # ms between looks for a mouse being plugged in
MARK = {**MARKS, doctor.FAIL: "<span style='color:#da4453'>✗</span>"}
COMMAND = re.compile(r"(sudo|systemctl|pipx?|yay|paru|flatpak)\s")


def needed() -> bool:
    """Nothing set up yet, and it hasn't been finished or skipped before."""
    return not (settings.load()["ui"]["welcomed"] or settings.SETTINGS_FILE.exists() or paths.ACTIVE_FILE.exists()
                or any(paths.PROFILES_DIR.glob("*/*.json")))


def start_service() -> str:
    """Turn on the remap service now and at every login; returns what went wrong ("" if nothing)."""
    try:
        r = subprocess.run(["systemctl", "--user", "enable", "--now", doctor.SERVICE], capture_output=True, text=True,
                           timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return "" if r.returncode == 0 else r.stderr.strip() or "systemctl failed"


def _label(text="", hint=False) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    if hint:
        lab.setObjectName("hint")
    return lab


class _Cards(QStyledItemDelegate):
    """Sizes the profile cards: Qt wraps their text without counting the style's padding, and cuts it short."""

    def sizeHint(self, option, index):
        lst = self.parent()
        w = lst.viewport().width() - 2 * lst.spacing()
        text = lst.fontMetrics().boundingRect(QRect(0, 0, w - 34, 10000), int(Qt.TextFlag.TextWordWrap), index.data())
        return QSize(w, text.height() + 18)


class Welcome(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.imported: str | None = None    # starter profile already added, so Back and Next don't repeat it
        self.chosen = ""                    # its name in the profile list
        self.setWindowTitle("Welcome to MouseForge")
        self.setMinimumSize(600, 560)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)
        self.step = _label(hint=True)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        v.addWidget(self.step)
        v.addWidget(self.title)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        row = QHBoxLayout()
        self.skip, self.back, self.next = QPushButton("Skip setup"), QPushButton("Back"), QPushButton("Next")
        self.skip.setAutoDefault(False)
        self.back.setAutoDefault(False)
        self.next.setDefault(True)
        self.skip.clicked.connect(self.reject)
        self.back.clicked.connect(lambda: self._go(self.stack.currentIndex() - 1))
        self.next.clicked.connect(self._next)
        row.addWidget(self.skip)
        row.addStretch(1)
        row.addWidget(self.back)
        row.addWidget(self.next)
        v.addLayout(row)

        # 1: the mouse
        lay = self._page()
        self.mouse_text = _label()
        self.pick = QComboBox()
        self.pick.activated.connect(self._picked)
        lay.addWidget(self.mouse_text)
        lay.addWidget(self.pick, 0, Qt.AlignmentFlag.AlignLeft)
        # 2: its driver
        lay = self._page()
        self.driver_box = QVBoxLayout()
        lay.addLayout(self.driver_box)
        self.again = QPushButton("Check again")
        self.again.setAutoDefault(False)
        self.again.clicked.connect(self._check_again)
        lay.addWidget(self.again, 0, Qt.AlignmentFlag.AlignLeft)
        # 3: the service
        lay = self._page()
        lay.addWidget(_label("To make a button do something else, MouseForge runs a small background service that sits "
                             "between your mouse and the desktop. It also switches profiles per app. It runs as you, "
                             "not as administrator, and starts when you log in."))
        self.service_box = QVBoxLayout()
        lay.addLayout(self.service_box)
        self.turn_on = QPushButton("Turn on button remapping")
        self.turn_on.setAutoDefault(False)
        self.turn_on.clicked.connect(self._turn_on)
        lay.addWidget(self.turn_on, 0, Qt.AlignmentFlag.AlignLeft)
        self.input_box = QVBoxLayout()
        lay.addLayout(self.input_box)
        # 4: a profile
        lay = self._page()
        lay.addWidget(_label("A profile holds your settings, and you can have several. Start with one of these and "
                             "change anything later."))
        self.list = QListWidget()
        self.list.setObjectName("choices")
        self.list.setWordWrap(True)
        self.list.setSpacing(3)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)   # so the width is known
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setItemDelegate(_Cards(self.list))
        lay.addWidget(self.list, 1)
        # 5: done
        lay = self._page()
        self.done_text = _label()
        lay.addWidget(self.done_text)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(POLL)
        self._go(0)

    def _page(self) -> QVBoxLayout:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.stack.addWidget(w)
        return lay

    # -- moving about -----------------------------------------------------------------------
    def _go(self, i: int):
        self.stack.setCurrentIndex(i)
        self.title.setText(("Your mouse", "Settings on the mouse", "Button remapping", "A starter profile",
                            "You're ready")[i])
        last = self.stack.count() - 1
        self.step.setText(f"Step {i + 1} of {last}" if i < last else "Done")
        self.back.setVisible(i > 0)
        self.skip.setVisible(i < last)
        self.next.setText("Finish" if i == last else "Next")
        self.next.setEnabled(self.win.ctx is not None)
        (self._fill_mouse, self._fill_driver, self._fill_service, self._fill_profiles, self._fill_done)[i]()

    def _next(self):
        i = self.stack.currentIndex()
        if i == self.stack.count() - 1:
            return self.accept()
        if self.stack.widget(i).isAncestorOf(self.list):
            self._use_profile()
        self._go(i + 1)

    def done(self, r):   # finished, skipped or closed: don't show it again
        self.timer.stop()
        c = settings.load()
        c["ui"]["welcomed"] = True
        settings.save(c)
        super().done(r)

    def poll(self):
        """Notice a mouse being plugged in or out (the window itself doesn't look while a dialog is open)."""
        sig = self.win._node_sig()
        if sig == self.win._last_nodes:
            return
        self.win._last_nodes = sig
        from .. import devices
        if self.win._mice_sig(devices.detect()) != self.win._last_sig:
            self.win.rescan()
            self._go(self.stack.currentIndex() if self.win.ctx else 0)

    # -- 1: the mouse -----------------------------------------------------------------------
    def _fill_mouse(self):
        ctx, mice = self.win.ctx, self.win.mice
        self.pick.setVisible(len(mice) > 1)
        if not ctx:
            self.mouse_text.setText("Plug in your mouse, or switch it on. It'll show up here by itself.")
            return
        self.pick.clear()
        for m in mice:
            self.pick.addItem(m.label)
        self.pick.setCurrentIndex(self.win.device_combo.currentIndex())
        self.mouse_text.setText(
            f"{MARK['ok']} Found your <b>{html.escape(ctx.mouse.label)}</b>.<br><br>The next steps check what works "
            "with it and get you started. It takes about a minute, and you can skip it." if len(mice) == 1 else
            f"{MARK['ok']} Found {len(mice)} mice. Which one do you want to set up first?")

    def _picked(self, i: int):
        self.win.device_combo.setCurrentIndex(i)
        self._fill_mouse()

    # -- 2: its driver ----------------------------------------------------------------------
    @staticmethod
    def _clear(box):
        while box.count():
            w = box.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()

    def _show_check(self, box, c: doctor.Check):
        text = f"{MARK[c.status]} <b>{html.escape(c.title)}</b>"
        if c.detail:
            text += f"<br>{html.escape(c.detail)}"
        box.addWidget(_label(text))
        if not c.fix:
            return
        if not COMMAND.match(c.fix):
            box.addWidget(_label(f"To fix it: {html.escape(c.fix)}"))
            return
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        code = _label("<code>" + html.escape(c.fix).replace("\n", "<br>") + "</code>")
        code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy = QPushButton("Copy")
        copy.setAutoDefault(False)
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(c.fix), copy.setText("✓ Copied")))
        row.addWidget(code, 1)
        row.addWidget(copy)
        box.addWidget(_label("Run this in a terminal:"))
        box.addWidget(w)

    def _fill_driver(self):
        ctx = self.win.ctx
        self._clear(self.driver_box)
        c = doctor.hardware_check(ctx.mouse, ctx)
        if c.status == doctor.OK:
            name = DRIVERS.get(ctx.hardware.name, ctx.hardware.name)
            c = doctor.Check(doctor.OK, f"Ready, using {'the ' if name.endswith(' driver') else ''}{name}",
                             f"You can change: {c.detail}." if c.detail else "")
        self._show_check(self.driver_box, c)
        if c.status != doctor.OK:
            self.driver_box.addWidget(_label("You can carry on without it: button remapping, pointer speed and "
                                             "profiles work either way.", hint=True))
        self.again.setVisible(c.status in (doctor.WARN, doctor.FAIL))

    def _check_again(self):
        self.win.rescan()
        self._go(1 if self.win.ctx else 0)

    # -- 3: the service ---------------------------------------------------------------------
    def _fill_service(self, error=""):
        self._clear(self.service_box)
        self._clear(self.input_box)
        on = doctor.service_state() == "active"
        self.turn_on.setVisible(not on)
        self.service_box.addWidget(_label(f"{MARK['ok']} Button remapping is on." if on else
                                          f"{MARK['info']} Button remapping is off."))
        if error:
            self.service_box.addWidget(_label(f"<span style='color:#da4453'>Couldn't turn it on: "
                                              f"{html.escape(error)}</span>"))
        for c in doctor.input_checks():
            if c.status != doctor.OK:
                self._show_check(self.input_box, c)

    def _turn_on(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            error = start_service()
        finally:
            QApplication.restoreOverrideCursor()
        if not error:
            self.win.rescan()   # its pages say whether the service runs
        self._fill_service(error)

    # -- 4: a profile -----------------------------------------------------------------------
    def _fill_profiles(self):
        from ..backends.desktop import _desktop
        mid = self.win.ctx.mouse.id
        entries = sharing.for_device(sharing.library_index(online=False)[0], mid)
        self.entries = [None] + [e for e in entries if _desktop() == "kde" or not e["name"].startswith("KDE")]
        self.list.clear()
        have = [n for n in profiles.list_profiles(mid) if n != self.imported]
        self.list.addItem("Keep my own profiles\nAdd nothing." if have else
                          "Start blank\nEverything stays as it is until you change it.")
        for e in self.entries[1:]:
            self.list.addItem(QListWidgetItem(f"{e['name']}\n{e.get('description', '')}"))
        names = [e["name"] if e else "" for e in self.entries]
        self.list.setCurrentRow(names.index(self.chosen) if self.chosen in names else 0)

    def _use_profile(self):
        entry = self.entries[max(0, self.list.currentRow())]
        name = entry["name"] if entry else ""
        ctx = self.win.ctx
        if not entry or (name == self.chosen and self.imported in profiles.list_profiles(ctx.mouse.id)):
            return
        try:
            data = sharing.library_profile(entry, online=False)
            final, _notes = profiles.import_data(ctx.mouse.id, data, device_name=ctx.mouse.name)
        except (ValueError, OSError) as e:
            self.win.say(f"ERROR: {e}")
            return
        self.chosen, self.imported = name, final
        self.win._refresh_profiles()
        self.win.switch_profile(ctx, final)

    # -- 5: done ----------------------------------------------------------------------------
    def _fill_done(self):
        active = profiles.get_active(self.win.ctx.mouse.id)
        self.done_text.setText(
            (f"{MARK['ok']} Your mouse uses the profile <b>{html.escape(active)}</b>.<br><br>" if active else "")
            + "Good to know:<ul>"
            "<li>On the <b>Buttons</b> page, press a button on your mouse to change what it does.</li>"
            "<li>Changes apply by themselves. <b>Undo</b> takes the last one back.</li>"
            "<li><b>Automation</b> switches profiles when you open an app or game.</li>"
            "<li>If something doesn't work, <b>Setup check</b> says why. You can open this walkthrough again from "
            "there.</li></ul>")
