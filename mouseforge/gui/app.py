"""MouseForge main window and tray icon."""

from __future__ import annotations

import copy
import html
import os
import shutil
import subprocess
import sys

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtGui import QAction, QActionGroup, QGuiApplication, QIcon, QKeySequence
from PyQt6.QtWidgets import (QApplication, QCheckBox, QListWidget, QStackedWidget, QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog,
                             QLabel, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                             QSizePolicy, QSpinBox, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QToolButton,
                             QVBoxLayout, QWidget)

from .. import APP_NAME, __version__, chords, devices, motion, paths, profiles, settings
from ..backends import BackendError, context_for
from ..remap import actions
from .action_dialog import ActionDialog
from .automation import AutomationTab
from .buttons_view import ButtonsView, Entry
from .battery import BatteryMonitor, badge_icon, describe as describe_battery, level_color
from . import device_page, pointer_page, theme
from .nav import NavPages
from .press_watch import PressWatch, outputs
from .widgets import CapWidget, DpiStagesEditor, MoreSection, TwoLineLabel, form_grid

SERVICE = "mouseforge-remap.service"
APPLY_DELAY = 400        # ms without another change before changes are applied
UNDO_STEPS = 20
PRESS_OPENS = 250        # ms between a press on the mouse (which flashes) and its dialog
USES_PAGE = {"BTN_LEFT", "BTN_RIGHT", "WHEEL_UP", "WHEEL_DOWN", "WHEEL_LEFT", "WHEEL_RIGHT"}   # only flash
RETRY_FIRST, RETRY_MAX = 5000, 60000   # ms between tries when the mouse doesn't take a change
PARTS = ("hardware", "pointer", "buttons", "buttons_shift", "motion", "app_buttons", "chords")


_ICON = None


def app_icon() -> QIcon:
    """The system 'mouseforge' theme icon, else the copy shipped inside the package."""
    global _ICON
    if _ICON is None:
        _ICON = QIcon.fromTheme("mouseforge")
        if _ICON.isNull():
            _ICON = QIcon(os.path.join(os.path.dirname(__file__), "mouseforge.svg"))   # shipped with the package
    return _ICON


def _banner(text: str, kind: str = "warn") -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setStyleSheet(theme.notice_style(theme.current(), kind))
    return lab


def remap_service_state() -> str:
    if not shutil.which("systemctl"):
        return "unknown"
    r = subprocess.run(["systemctl", "--user", "is-active", SERVICE], capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._colors = theme.current()   # what this window was built with
        self._theme_timer = QTimer(self)
        self._theme_timer.setSingleShot(True)
        self._theme_timer.timeout.connect(self._follow_theme)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1060, 760)
        self.setMinimumSize(860, 600)
        self.mice = []
        self.ctx = None
        self.buttons_view: ButtonsView | None = None
        self.presses = PressWatch(self)
        self.presses.pressed.connect(self._pressed)
        self._press_timer = QTimer(self)
        self._press_timer.setSingleShot(True)
        self._press_timer.setInterval(PRESS_OPENS)
        self._press_timer.timeout.connect(self._press_open)
        self._press_code = ""
        self.hw_widgets: dict[str, CapWidget] = {}
        self.ptr_widgets: dict[str, CapWidget] = {}
        self.motion_widgets: dict[str, CapWidget] = {}
        self.learned_buttons: list[str] = []
        self.dpi_editor: DpiStagesEditor | None = None
        self.buttons_map: dict[str, dict] = {}
        self.shift_map: dict[str, dict] = {}      # mappings used while a "shift layer" button is held
        self.editing_shift = False
        self.app_rules: list[dict] = []           # per-app button overrides of this profile
        self.editing_app: int | None = None       # index into app_rules while the "In an app" view is shown
        self.chord_list: list[dict] = []          # two-button chords of this profile
        self._loading = False
        self._base: dict | None = None            # what the controls showed when they matched the mouse
        self._undo: list[dict] = []               # applied changes, newest last
        self._unsent: dict[str, dict] = {}        # mouse id -> settings it didn't take yet
        self._apply_timer = QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.setInterval(APPLY_DELAY)
        self._apply_timer.timeout.connect(self.apply)
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.setInterval(RETRY_FIRST)
        self._retry_timer.timeout.connect(self._retry)
        self.tray = None
        self.really_quit = False
        self.automation: AutomationTab | None = None
        self.battery = BatteryMonitor(self)
        self.battery.updated.connect(self._battery_updated)
        self._active_mtime = self._mtime(paths.ACTIVE_FILE)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------------------------------------------------------- sidebar
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(264)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 18, 16, 14)
        sl.setSpacing(12)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(28, 28))
        brand.addWidget(logo)
        title = QLabel(APP_NAME)
        title.setObjectName("brand")
        brand.addWidget(title, 1)
        rescan = QToolButton()
        rescan.setObjectName("icon")
        rescan.setIcon(QIcon.fromTheme("view-refresh"))
        rescan.setToolTip("Rescan for mice")
        rescan.clicked.connect(self.rescan)
        brand.addWidget(rescan)
        sl.addLayout(brand)

        card = QFrame()
        card.setObjectName("deviceCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 12)
        cl.setSpacing(4)
        self.device_name = TwoLineLabel()
        self.device_name.setObjectName("deviceName")
        name_row = QHBoxLayout()
        name_row.setSpacing(4)
        name_row.addWidget(self.device_name, 1)
        self.rename_btn = QToolButton()
        self.rename_btn.setObjectName("flat")
        self.rename_btn.setIcon(QIcon.fromTheme("document-edit", QIcon.fromTheme("edit-rename")))
        self.rename_btn.setToolTip("Give this mouse a nickname")
        self.rename_btn.setAutoRaise(True)
        self.rename_btn.clicked.connect(self.rename_mouse)
        self.rename_btn.setEnabled(False)
        name_row.addWidget(self.rename_btn, 0, Qt.AlignmentFlag.AlignTop)
        cl.addLayout(name_row)
        self.device_combo = QComboBox()
        self.device_combo.setToolTip("Choose which mouse to configure")
        self.device_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.device_combo.setMinimumContentsLength(10)
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        self.device_combo.setVisible(False)
        cl.addWidget(self.device_combo)
        self.device_sub = QLabel()   # only for "plug in a mouse"
        self.device_sub.setObjectName("hint")
        self.device_sub.setWordWrap(True)
        cl.addWidget(self.device_sub)
        pills = QHBoxLayout()
        pills.setContentsMargins(0, 4, 0, 0)
        self.battery_label = QLabel()
        self.battery_label.setObjectName("pill")
        self.battery_label.setToolTip("Mouse battery (refreshed every minute)")
        self.battery_label.setVisible(False)
        pills.addWidget(self.battery_label)
        self.profile_pill = QLabel()
        self.profile_pill.setObjectName("pill")
        self.profile_pill.setToolTip("Active profile")
        pills.addWidget(self.profile_pill)
        pills.addStretch()
        cl.addLayout(pills)
        sl.addWidget(card)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sl.addWidget(self.nav, 1)

        foot_box = QVBoxLayout()
        foot_box.setSpacing(2)
        sl.addLayout(foot_box)

        def side_button(icon, text, tip, slot, checkable=False):
            b = QToolButton()
            b.setObjectName("flat")
            b.setIcon(QIcon.fromTheme(icon))
            b.setText(text)
            b.setToolTip(tip)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setCheckable(checkable)
            b.clicked.connect(slot)
            foot_box.addWidget(b)
            return b
        side_button("measure", "Test mouse", "Measure the real polling rate and DPI, and check the "
                    "switches for double clicks", self.show_tester)
        side_button("accessories-calculator", "Sensitivity calc", "eDPI, cm per 360°, and the same sensitivity "
                    "in another game", self.show_sens)
        side_button("dialog-ok-apply", "Setup check", "Check permissions, services and drivers, with fixes",
                    self.show_doctor)
        self.activity_btn = side_button("view-list-text", "Activity", "Show or hide the activity log",
                                        lambda on: self.log.setVisible(on), checkable=True)
        root.addWidget(side)

        # ---------------------------------------------------------------- content
        content = QFrame()
        content.setObjectName("content")
        ml = QVBoxLayout(content)
        ml.setContentsMargins(28, 22, 28, 18)
        ml.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(8)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        self.page_title = QLabel("")
        self.page_title.setObjectName("pageTitle")
        tcol.addWidget(self.page_title)
        self.page_sub = QLabel("")
        self.page_sub.setObjectName("muted")
        self.page_sub.setWordWrap(True)   # in a narrow window
        tcol.addWidget(self.page_sub)
        head.addLayout(tcol, 1)
        self.profile_label = QLabel("Profile:")
        self.profile_label.setObjectName("muted")
        head.addWidget(self.profile_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.profile_combo = QComboBox()
        self.profile_label.setBuddy(self.profile_combo)
        self.profile_combo.setMinimumWidth(200)
        self.profile_combo.setPlaceholderText("Choose a profile")
        self.profile_combo.setToolTip("Profile: picking one applies it")
        self.profile_combo.activated.connect(self._profile_selected)
        head.addWidget(self.profile_combo, 0, Qt.AlignmentFlag.AlignVCenter)
        self.btn_more = QToolButton()
        self.btn_more.setText("⋯")
        self.btn_more.setToolTip("More profile actions")
        self.btn_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more = QMenu(self.btn_more)
        self.act_undo = more.addAction(QIcon.fromTheme("edit-undo"), "Undo last change", self.undo)
        self.act_undo.setShortcut(QKeySequence(QKeySequence.StandardKey.Undo))
        self.addAction(self.act_undo)   # so Ctrl+Z works without opening the menu
        more.aboutToShow.connect(lambda: self.act_undo.setEnabled(bool(self._undo) or self.dirty))
        more.aboutToHide.connect(lambda: self.act_undo.setEnabled(True))
        act = more.addAction(QIcon.fromTheme("view-refresh"), "Send all settings again", self.send_all)
        act.setToolTip("If the mouse doesn't do what MouseForge shows")
        more.addSeparator()
        self.btn_saveas = more.addAction(QIcon.fromTheme("document-save-as"), "Save as new profile…",
                                         self.save_profile_as)
        self.act_dup = more.addAction(QIcon.fromTheme("edit-copy"), "Duplicate…", self.duplicate_profile)
        self.btn_rename = more.addAction(QIcon.fromTheme("edit-rename"), "Rename…", self.rename_profile)
        more.addSeparator()
        self.act_share = more.addAction(QIcon.fromTheme("document-share"), "Share…", self.share_profile)
        self.act_export = more.addAction(QIcon.fromTheme("document-export"), "Export to file…", self.export_profile)
        more.addAction(QIcon.fromTheme("document-import"), "Import (code, link or file)…", self.import_profile)
        more.addAction(QIcon.fromTheme("folder-download"), "Profile library…", lambda: self.import_profile(True))
        more.addSeparator()
        self.btn_delete = more.addAction(QIcon.fromTheme("edit-delete"), "Delete…", self.delete_profile)
        self.btn_more.setMenu(more)
        head.addWidget(self.btn_more, 0, Qt.AlignmentFlag.AlignVCenter)
        ml.addLayout(head)

        self.banner_box = QVBoxLayout()
        self.banner_box.setSpacing(8)
        ml.addLayout(self.banner_box)

        self.stack = QStackedWidget()
        self.stack.setObjectName("pages")
        ml.addWidget(self.stack, 1)
        self.tabs = NavPages(self.nav, self.stack, on_change=self._page_changed)

        self.log = QPlainTextEdit()
        self.log.setObjectName("activity")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setPlaceholderText("Activity log")
        self.log.setFixedHeight(140)
        self.log.setVisible(False)
        ml.addWidget(self.log)

        # footer: debug readout + toast
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.debug_label = QLabel()
        self.debug_label.setTextFormat(Qt.TextFormat.RichText)
        self.debug_label.setObjectName("muted")
        self.debug_label.setToolTip("Debug: the polling rate the mouse is really sending, measured from kernel "
                                    "timestamps, compared with its setting. Turn off on the Device page.")
        self.debug_label.setVisible(False)
        foot.addWidget(self.debug_label)
        self.toast = QLabel()
        self.toast.setObjectName("toast")
        self.toast.setTextFormat(Qt.TextFormat.RichText)
        self.toast.setVisible(False)
        self.toast.linkActivated.connect(self._toast_link)
        foot.addWidget(self.toast)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(lambda: self.toast.setVisible(False))
        foot.addStretch()
        ml.addLayout(foot)
        root.addWidget(content, 1)

        self._shown_active = None
        self.hz_monitor = None
        self._hz_logged = (None, None)
        self.hz_timer = QTimer(self)
        self.hz_timer.timeout.connect(self._update_debug_hz)
        self._last_nodes = self._node_sig()
        self.rescan()
        self._last_sig = self._mice_sig(self.mice)
        # Hotplug and profile switches made elsewhere (service, CLI, tray): react to file-system
        # events instead of polling. The short delay batches the burst of events a plug-in makes.
        self.hotplug = QTimer(self)
        self.hotplug.setSingleShot(True)
        self.hotplug.setInterval(400)
        self.hotplug.timeout.connect(self._poll_hotplug)
        from PyQt6.QtCore import QFileSystemWatcher
        paths.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.fs_watch = QFileSystemWatcher([str(paths.CONFIG_DIR), "/dev/input"], self)
        self.fs_watch.directoryChanged.connect(lambda _p: self.hotplug.start())
        if len(self.fs_watch.directories()) < 2:   # no inotify: fall back to polling
            self.hotplug.setSingleShot(False)
            self.hotplug.setInterval(3000)
            self.hotplug.start()

    # ------------------------------------------------------------------ devices
    @staticmethod
    def _mice_sig(mice):
        return tuple(sorted(m.group for m in mice))

    @staticmethod
    def _mtime(path):
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    def _poll_active(self):
        """The service may switch profiles (per-app rules, mouse button): follow it in the UI."""
        mt = self._mtime(paths.ACTIVE_FILE)
        if mt == self._active_mtime or not self.ctx:
            return
        self._active_mtime = mt
        active = profiles.get_active(self.ctx.mouse.id)
        if active != self._shown_active:
            self.apply()   # a waiting change belongs to the profile that was shown
            self._unsent.pop(self.ctx.mouse.id, None)   # the switch sent the new profile's settings
            self.say(f"Active profile is now '{active}'")
            self._refresh_profiles()
            if active:
                self._show_profile(active)

    @staticmethod
    def _node_sig():
        """Cheap fingerprint of connected input devices (two directory listings, no file reads)."""
        try:
            return tuple(sorted(os.listdir(devices.SYS_INPUT))) + tuple(sorted(os.listdir(devices.SYS_HIDRAW)))
        except OSError:
            return ()

    def _poll_hotplug(self):
        if QApplication.activeModalWidget():   # don't rebuild the pages under an open dialog
            self.hotplug.start()
            return
        self._poll_active()
        sig = self._node_sig()
        if sig == self._last_nodes:
            return
        self._last_nodes = sig
        self.presses.stop()   # the service may have taken or released the mouse: listen in the right place
        self._watch_presses()
        if self._mice_sig(devices.detect()) != self._last_sig:
            self.say("Mouse connected/disconnected - rescanning")
            self.rescan()

    def rescan(self):
        self.apply()
        cur = self.ctx.mouse.group if self.ctx else None
        self.mice = devices.detect()
        self._last_sig = self._mice_sig(self.mice)
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        self._name_mice()
        idx = max(0, self.device_combo.findData(cur)) if cur else 0
        if self.mice:
            self.device_combo.setCurrentIndex(idx)
        self.device_combo.blockSignals(False)
        if self.mice:
            self._device_changed(idx)
        else:
            self.ctx = self._base = None
            self._clear_tabs()
            self.profile_combo.clear()
            self.profile_pill.setText("")
            self.page_title.setText("")
            self.page_sub.setText("")
            self.device_sub.setText("Plug in a mouse, or press ⟳")
            self.device_sub.setVisible(True)
            self.device_combo.setVisible(False)
            self.device_name.setToolTip("")
            self.device_name.setText("No mouse detected")
        for w in (self.profile_combo, self.btn_more, self.rename_btn):
            w.setEnabled(bool(self.mice))
        for m in self.mice:   # changes another mouse missed while it was away
            if m.id in self._unsent and m.id != self.ctx.mouse.id:
                self._send(context_for(m), {})
        self.battery.set_mice(self.mice)
        if self.tray:
            self.tray.rebuild()

    def _name_mice(self):
        """Fill the mouse drop-down, or rename what's in it. Short names, unless two mice share one."""
        short = [m.short_label for m in self.mice]
        for i, m in enumerate(self.mice):
            text = short[i] if short.count(short[i]) == 1 else m.label
            if i < self.device_combo.count():
                self.device_combo.setItemText(i, text)
            else:
                self.device_combo.addItem(text, m.group)
            self.device_combo.setItemData(i, m.name, Qt.ItemDataRole.ToolTipRole)

    def _show_name(self, m):
        self.device_name.setText(m.short_label)
        self.device_name.setToolTip(m.name if m.short_label != m.name else "")

    def rename_mouse(self):
        if not self.ctx:
            return
        from .. import nicknames
        m = self.ctx.mouse
        text, ok = QInputDialog.getText(self, "Nickname", f"Nickname for {m.name}\n(leave empty to use its own name):",
                                        text=nicknames.get(m.id))
        if not ok:
            return
        nick = nicknames.set_nickname(m.id, text)
        self._name_mice()
        self._show_name(m)
        self.say(f"{m.name}: nickname {repr(nick) if nick else 'cleared'}")
        if getattr(self, "info_label", None) is not None:
            try:
                self._fill_info(False)
            except RuntimeError:   # the Device page was rebuilt meanwhile
                pass
        if self.tray:
            self.tray.rebuild()

    def _device_changed(self, idx):
        if idx < 0 or idx >= len(self.mice):
            return
        m = self.mice[idx]
        if self.ctx and self.ctx.mouse.group != m.group:
            self.apply()
        self.ctx = context_for(m)
        self._base = None
        self._retry_timer.stop()
        missed = m.id in self._unsent
        error = self._send(self.ctx, {}) if missed else ""
        self._show_name(m)
        self.device_combo.setVisible(len(self.mice) > 1)
        self.device_sub.setVisible(False)
        self._build_tabs()
        self._refresh_profiles()
        self.load_current()
        if missed:
            self._report(error)
        self._battery_updated()
        self._restart_debug_hz()

    # ------------------------------------------------------------------ UI build
    def _clear_tabs(self):
        self.presses.stop()
        self.buttons_view = None
        # hide right away: deleteLater() only runs once control returns to the event loop, and until
        # then the old banners would still paint underneath the new ones. (Don't setParent(None):
        # that hands ownership to Python, which frees the widget before the deferred delete runs.)
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            w.hide()
            w.deleteLater()
        while self.banner_box.count():
            it = self.banner_box.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()

    def _scroll_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setWidget(page)
        return sa, lay

    def _more(self, page: str, scroll, lay, names: list[str], title="More settings") -> QVBoxLayout:
        """Add a "More settings" section, open or closed as it was left; returns its layout. `page` is the name
        it's remembered by."""
        stored = settings.load()["ui"]["more_open"]
        sec = self.more[page] = MoreSection(names, isinstance(stored, list) and page in stored, title)

        def toggled(on):
            c = settings.load()
            pages = c["ui"]["more_open"] if isinstance(c["ui"]["more_open"], list) else []
            c["ui"]["more_open"] = [p for p in pages if p != page] + ([page] if on else [])
            settings.save(c)
            if on:   # near the bottom of the page it would otherwise open out of sight
                QTimer.singleShot(0, reveal)

        def reveal():
            bar, bottom = scroll.verticalScrollBar(), sec.y() + sec.height()
            if bottom > bar.value() + scroll.viewport().height():
                bar.setValue(min(sec.y(), bottom - scroll.viewport().height()))
        sec.toggled.connect(toggled)
        lay.addWidget(sec)
        return sec.lay

    def _caps_box(self, lay, title: str, caps, store) -> QVBoxLayout:
        box = QGroupBox(title)
        bl = QVBoxLayout(box)
        self._add_caps(bl, caps, store)
        lay.addWidget(box)
        return bl

    def _add_caps(self, lay, caps, store):
        g = form_grid(lay)
        row = 0
        for c in caps:
            cw = CapWidget(c, self._mark_dirty)
            store[c.key] = cw
            label = QLabel(c.label + (" <span style='color:#f67400'>(experimental)</span>" if c.experimental else ""))
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
            g.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            if c.kind == "float":   # sliders use the full width; everything else sits next to its label
                g.addWidget(cw.w, row, 1)
            else:
                g.addWidget(cw.w, row, 1, Qt.AlignmentFlag.AlignLeft)
            if c.help:
                cw.w.setToolTip(c.help)
                h = QLabel(c.help)
                h.setWordWrap(True)
                h.setStyleSheet("color: palette(placeholder-text); font-size: 9pt;")
                g.addWidget(h, row + 1, 1)
                row += 1
            row += 1

    def _build_tabs(self):
        self._clear_tabs()
        self.hw_widgets, self.ptr_widgets, self.dpi_editor = {}, {}, None
        self.motion_widgets, self.learned_buttons = {}, []
        self.more: dict[str, MoreSection] = {}
        self.battery_graph = self.battery_history = None   # rebuilt with the Device page
        ctx = self.ctx
        hw, ptr = ctx.hardware, ctx.pointer

        for n in ctx.notes:
            self.banner_box.addWidget(_banner(n, "info"))
        razer_access = None
        if ctx.mouse.vendor == 0x1532:   # Razer: OpenRazer needs the user in its group
            from .. import vendors
            razer_access = vendors.openrazer_access()
            if razer_access:
                self.banner_box.addWidget(self._group_banner(razer_access))
        if ctx.advice and not razer_access:
            self.banner_box.addWidget(self._advice_banner(ctx.advice))
        if hw:
            for p in hw.problems():
                if razer_access and p == razer_access["message"]:
                    continue   # already explained by the group banner
                b = _banner(f"<b>Hardware settings unavailable:</b> {html.escape(p)}{device_page.CHECK}", "error")
                b.linkActivated.connect(lambda _: self.show_doctor())
                self.banner_box.addWidget(b)

        hw_caps = hw.capabilities() if hw else []
        perf = [c for c in hw_caps if c.group == "performance"]
        light = [c for c in hw_caps if c.group == "lighting"]
        adv = [c for c in hw_caps if c.group == "advanced"]

        # Performance tab
        page, lay = self._scroll_page()
        if hw and hw.write_only:
            note = QLabel("This mouse can't report its settings, so these are the last values MouseForge sent "
                          "(factory defaults until you change something). If the mouse does something else, use "
                          "⋯ → Send all settings again.")
            note.setObjectName("hint")
            note.setWordWrap(True)
            lay.addWidget(note)
        if hw:
            caps = {c.key: c for c in perf}
            if "dpi_stages" in caps:
                box = QGroupBox("DPI stages")
                bl = QVBoxLayout(box)
                self.dpi_editor = DpiStagesEditor(caps["dpi_stages"], caps.get("active_stage"))
                self.dpi_editor.changed.connect(self._mark_dirty)
                bl.addWidget(self.dpi_editor)
                if caps["dpi_stages"].help:
                    h = QLabel(caps["dpi_stages"].help)
                    h.setStyleSheet("color: palette(placeholder-text); font-size: 9pt;")
                    bl.addWidget(h)
                lay.addWidget(box)
            rest = [c for c in perf if c.key not in ("dpi_stages", "active_stage")]
            if rest:
                self._caps_box(lay, "Polling and response", rest, self.hw_widgets)
            if adv:
                into = self._more("Performance", page, lay, [c.label for c in adv]) if perf else lay
                self._caps_box(into, "Fine-tuning on the mouse", adv, self.hw_widgets)
        else:
            lay.addWidget(QLabel("This mouse has no hardware driver, so DPI and polling rate can't be changed on the "
                                 "device.\nUse the Pointer page to adjust sensitivity in software."))
        self.tabs.addTab(page, QIcon.fromTheme("speedometer", QIcon.fromTheme("input-mouse")), "Performance")

        # Lighting tab
        if light:
            page, lay = self._scroll_page()
            box = QGroupBox("Lighting")
            bl = QVBoxLayout(box)
            self._add_caps(bl, light, self.hw_widgets)
            lay.addWidget(box)
            self.tabs.addTab(page, QIcon.fromTheme("color-management", QIcon.fromTheme("preferences-desktop-color")),
                             "Lighting")

        # Pointer tab
        page, lay = self._scroll_page()
        ptr_caps = ptr.capabilities() if ptr else []
        keys = {c.key for c in ptr_caps}
        main, self._main_motion = pointer_page.main_caps(ptr_caps)
        used = {c.key for c in main + self._main_motion}
        more_ptr = [c for c in ptr_caps if c.key not in used]
        more_motion = [c for c in motion.CAPS if c.key not in used and c.key not in motion.ACCESS]
        access = [c for c in motion.CAPS if c.key in motion.ACCESS]
        state = self._service = remap_service_state()
        if self._main_motion and state != "active":
            what = " and ".join(c.label.lower() for c in self._main_motion).capitalize()
            lay.addWidget(_banner(f"The remap service is <b>{state}</b>. {what} can only be changed while it runs. "
                                  f"<br>Start it with: <code>systemctl --user enable --now {SERVICE}</code>", "warn"))
        box = QGroupBox("Speed")
        bl = QVBoxLayout(box)
        for caps, store in ((main, self.ptr_widgets), (self._main_motion, self.motion_widgets)):
            if caps:
                self._add_caps(bl, caps, store)
        self.speed_note = QLabel()
        self.speed_link = QLabel("<a href='how'>How is this applied?</a>")
        self.speed_how = QLabel(pointer_page.explain(ptr, self._main_motion))
        self.speed_link.linkActivated.connect(lambda _: self.speed_how.setVisible(self.speed_how.isHidden()))
        for lab in (self.speed_note, self.speed_link, self.speed_how):
            lab.setObjectName("hint")
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.TextFormat.RichText)
            bl.addWidget(lab)
        self.speed_link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                                | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.speed_note.hide()
        self.speed_how.hide()
        lay.addWidget(box)
        more = self._more("Pointer", page, lay, [c.label for c in more_ptr + more_motion + access])
        if more_ptr:
            self._caps_box(more, "Desktop pointer settings", more_ptr, self.ptr_widgets)
        if "accel_profile" in keys:
            tip = QLabel("Tip: effective sensitivity = hardware DPI × pointer speed. For consistent aim, pick your DPI "
                         "on the Performance page and use a <b>flat</b> profile with speed 0.")
            tip.setWordWrap(True)
            tip.setTextFormat(Qt.TextFormat.RichText)
            tip.setObjectName("hint")
            more.addWidget(tip)
        if more_motion:
            self._caps_box(more, "Applied by MouseForge (any desktop)", more_motion, self.motion_widgets)
        bl = self._caps_box(more, "Accessibility (any desktop)", access, self.motion_widgets)
        tip = QLabel("<small>For slow, precise pointing, set a button to <b>Sniper</b> with <b>Toggle</b> ticked "
                     "on the Buttons page: one press for precision mode, another to go back.</small>")
        tip.setWordWrap(True)
        tip.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(tip)
        self.tabs.addTab(page, QIcon.fromTheme("transform-move"), "Pointer")

        # Buttons tab
        page, lay = self._scroll_page()
        if state != "active":
            lay.addWidget(_banner(
                f"The remap service is <b>{state}</b>. Button remaps only work while it runs. "
                f"<br>Start it with: <code>systemctl --user enable --now {SERVICE}</code>", "warn"))
        layer_row = QHBoxLayout()
        self.layer_normal = QPushButton("Normal")
        self.layer_shift = QPushButton("While shift is held")
        for b, shift in ((self.layer_normal, False), (self.layer_shift, True)):
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, sh=shift: self._set_layer_view(sh))
            layer_row.addWidget(b)
        self.layer_app = QPushButton("In an app")
        self.layer_app.setCheckable(True)
        self.layer_app.setToolTip("Make a few buttons do something else in one app, without switching profile")
        self.layer_app.clicked.connect(lambda: self._set_app_view(self.editing_app or 0))
        layer_row.addWidget(self.layer_app)
        self.app_combo = QComboBox()
        self.app_combo.setMinimumWidth(180)
        self.app_combo.activated.connect(self._app_combo_picked)
        self.app_remove = QPushButton(QIcon.fromTheme("list-remove"), "Remove app")
        self.app_remove.setToolTip("Remove this app's overrides")
        self.app_remove.clicked.connect(self._remove_app)
        layer_row.addWidget(self.app_combo)
        layer_row.addWidget(self.app_remove)
        layer_row.addStretch()
        lay.addLayout(layer_row)
        self.layer_hint = QLabel()
        self.layer_hint.setObjectName("hint")
        self.layer_hint.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.layer_hint, 1)
        self.view_mouse, self.view_list = QPushButton("Mouse"), QPushButton("List")
        for b, view in ((self.view_mouse, "mouse"), (self.view_list, "list")):
            b.setObjectName("small")
            b.setCheckable(True)
            b.setToolTip("Show the buttons on a drawing of a mouse" if view == "mouse" else "Show the buttons as a list")
            b.clicked.connect(lambda _=False, v=view: self._set_buttons_view(v))
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(row)
        self.buttons_view = ButtonsView(self.ctx.mouse.name)
        self.buttons_view.clicked.connect(self._edit_code)
        lay.addWidget(self.buttons_view)
        self.btn_table = QTableWidget(0, 3)
        self.btn_table.setHorizontalHeaderLabels(["Input", "Action", ""])
        self.btn_table.verticalHeader().setVisible(False)
        self.btn_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.btn_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.btn_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.btn_table.horizontalHeader().resizeSection(2, 110)
        self.btn_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.btn_table.setShowGrid(False)
        self.btn_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_table.verticalHeader().setDefaultSectionSize(46)
        self.btn_table.setMinimumHeight(46 * 10)
        self.btn_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.btn_table.cellDoubleClicked.connect(lambda r, _c: self._edit_button(r))
        lay.addWidget(self.btn_table)
        self.press_hint = QLabel()
        self.press_hint.setObjectName("hint")
        self.press_hint.setWordWrap(True)
        lay.addWidget(self.press_hint)
        self._set_buttons_view(settings.load()["ui"]["buttons_view"], remember=False)
        detect_row = QHBoxLayout()
        detect = QPushButton("Detect a button…")
        detect.setToolTip("Press any button to see which one it is and what it does, including buttons "
                          "that send keyboard keys (MMO side panels) or have no standard name")
        detect.clicked.connect(self._detect_button)
        detect_row.addWidget(detect)
        detect_row.addStretch()
        lay.addLayout(detect_row)
        box = QGroupBox("Chords (two buttons together)")
        cl = QVBoxLayout(box)
        self.chord_table = QTableWidget(0, 4)
        self.chord_table.setHorizontalHeaderLabels(["Buttons", "Action", "", ""])
        self.chord_table.verticalHeader().setVisible(False)
        hh = self.chord_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, width in ((2, 110), (3, 44)):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            hh.resizeSection(col, width)
        self.chord_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.chord_table.setShowGrid(False)
        self.chord_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chord_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.chord_table.verticalHeader().setDefaultSectionSize(46)
        self.chord_table.cellDoubleClicked.connect(lambda r, _c: self._edit_chord(r))
        cl.addWidget(self.chord_table)
        self.chord_empty = QLabel("No chords yet. A chord runs an action when two buttons are pressed together, "
                                  "e.g. back + forward = play/pause; each button still works on its own.")
        self.chord_empty.setObjectName("hint")
        self.chord_empty.setWordWrap(True)
        cl.addWidget(self.chord_empty)
        crow = QHBoxLayout()
        add_chord = QPushButton(QIcon.fromTheme("list-add"), "Add chord…")
        add_chord.clicked.connect(lambda: self._edit_chord(None))
        crow.addWidget(add_chord)
        crow.addStretch()
        cl.addLayout(crow)
        lay.addWidget(box)
        note = QLabel("Remaps are software-based (evdev/uinput), work with any mouse, and are saved with the profile. "
                      "Buttons handled inside the mouse (like the DPI button) don't reach the computer and can't be "
                      "remapped this way.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(placeholder-text); font-size: 9pt;")
        lay.addWidget(note)
        self.tabs.addTab(page, QIcon.fromTheme("input-mouse"), "Buttons")

        # Automation tab
        self.automation = AutomationTab(self.ctx.mouse, state)
        self.automation.changed.connect(self.say)
        page, lay = self._scroll_page()
        lay.addWidget(self.automation)
        self.tabs.addTab(page, QIcon.fromTheme("system-run"), "Automation")

        # Info tab
        page, lay = self._scroll_page()
        box = QGroupBox("Your mouse")
        bl = QVBoxLayout(box)
        self.device_summary = QLabel()
        self.device_summary.setTextFormat(Qt.TextFormat.RichText)
        self.device_summary.setWordWrap(True)
        self.device_summary.linkActivated.connect(lambda _: self.show_doctor())
        bl.addWidget(self.device_summary)
        lay.addWidget(box)
        hwbox = QGroupBox()
        hwbox.setObjectName("untitled")
        hl = QVBoxLayout(hwbox)
        self.info_label = QLabel()
        self.info_label.setTextFormat(Qt.TextFormat.RichText)
        self.info_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.info_label.setWordWrap(True)
        hl.addWidget(self.info_label)
        refresh = QPushButton(QIcon.fromTheme("view-refresh"), "Read from the mouse")
        refresh.setToolTip("Ask the mouse for its firmware version and more")
        refresh.clicked.connect(lambda: self._fill_info(probe=True))
        hl.addWidget(refresh, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self._battery_history_box())
        lay.addWidget(self._battery_settings_box())
        lay.addWidget(self._startup_box())
        more = self._more("Device", page, lay, ["On-screen display", "Debug"])
        more.addWidget(self._osd_box())
        more.addWidget(self._debug_box())
        self._more("Technical details", page, lay, ["Ids, device paths, drivers, firmware"],
                   "Technical details").addWidget(hwbox)
        self.tabs.addTab(page, QIcon.fromTheme("help-about"), "Device")
        self._fill_info(probe=False)
        self._fill_summary()

    def _fill_summary(self):
        from .. import battery_history as bh
        hw, m = self.ctx.hardware, self.ctx.mouse
        self.device_summary.setText(device_page.to_html(device_page.lines(
            self.ctx, self.battery.levels.get(m.group), bh.describe_estimate(bh.estimate(bh.load(m.id, 7))),
            self._service, hw.problems() if hw else [])))

    def _group_banner(self, access: dict) -> QWidget:
        """Razer mouse, but OpenRazer can't be used by this login session yet."""
        box = QFrame()
        box.setObjectName("notice")
        box.setStyleSheet(theme.notice_style(theme.current(), "warn"))
        v = QVBoxLayout(box)
        title = ("Log out and back in to use your Razer mouse's hardware settings"
                 if access["status"] == "relogin" else
                 f"Add yourself to the '{access['group']}' group to use your Razer mouse's hardware settings")
        head = QLabel(f"<b>{html.escape(title)}</b><br>{html.escape(access['message'])} Pointer speed and button "
                      "remapping work in the meantime.")
        head.setWordWrap(True)
        head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(head)
        if access["status"] != "relogin":
            cmd = f"sudo gpasswd -a $USER {access['group']}"
            row = QHBoxLayout()
            code = QLabel(f"<code>{html.escape(cmd)}</code>")
            code.setTextFormat(Qt.TextFormat.RichText)
            code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(code, 1)
            copy = QPushButton(QIcon.fromTheme("edit-copy"), "Copy")
            copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(cmd))
            row.addWidget(copy)
            v.addLayout(row)
        return box

    def _advice_banner(self, adv) -> QWidget:
        """No hardware driver claimed this mouse: say why, and how to get one if possible."""
        box = QFrame()
        box.setStyleSheet("QFrame#adv { border: 1px solid #3daee9; background: rgba(61,174,233,0.10); "
                          "border-radius: 6px; }")
        box.setObjectName("adv")
        v = QVBoxLayout(box)
        missing = [t for t in adv["tools"] if not t["installed"]]
        apps = adv.get("apps") or []
        if apps and not adv["tools"]:   # configured in a separate app (e.g. Corsair -> ckb-next)
            a = apps[0]
            text = (f"<b>{html.escape(adv['vendor'])} mouse: DPI, polling rate and lighting are set in "
                    f"{html.escape(a['tool'].name)}</b>, {html.escape(a['tool'].what)}. Pointer speed, button "
                    "remapping and profiles work here as normal.")
            if a["installed"]:
                text += f" {html.escape(a['tool'].name)} is installed: open it to change the hardware settings."
            v.addWidget(QLabel(text, wordWrap=True))
            if not a["installed"]:
                row = QHBoxLayout()
                cmd = QLabel(f"<code>{html.escape(a['command']).replace(chr(10), '<br>')}</code>")
                cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                row.addWidget(cmd, 1)
                copy = QPushButton(QIcon.fromTheme("edit-copy"), "Copy")
                copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(a["command"]))
                row.addWidget(copy)
                v.addLayout(row)
        elif missing:
            t = missing[0]
            head = (f"<b>{html.escape(adv['vendor'])} mouse: install {html.escape(t['tool'].name)} to change DPI, "
                    f"polling rate{' and lighting' if t['tool'].key != 'libratbag' else ''} on the mouse.</b><br>"
                    f"{html.escape(t['tool'].name)} is {html.escape(t['tool'].what)}. Pointer speed and button "
                    "remapping already work.")
            v.addWidget(QLabel(head, wordWrap=True))
            row = QHBoxLayout()
            cmd = QLabel(f"<code>{html.escape(t['command']).replace(chr(10), '<br>')}</code>")
            cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(cmd, 1)
            copy = QPushButton(QIcon.fromTheme("edit-copy"), "Copy")
            copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(t["command"]))
            row.addWidget(copy)
            again = QPushButton(QIcon.fromTheme("view-refresh"), "I've installed it")
            again.clicked.connect(self.rescan)
            row.addWidget(again)
            v.addLayout(row)
        else:
            if adv["tools"]:
                text = (f"<b>{html.escape(adv['vendor'])} mouse: "
                        f"{html.escape(' / '.join(t['tool'].name for t in adv['tools']))} is installed but doesn't "
                        "support this model yet.</b> ")
            else:
                text = f"<b>{html.escape(adv['vendor'])} mouse: there's no Linux driver for its hardware settings.</b> "
            text += html.escape(adv["note"] or "DPI and polling rate stay as set on the mouse.")
            text += " Pointer speed, button remapping and profiles work normally."
            v.addWidget(QLabel(text, wordWrap=True))
        for lab in box.findChildren(QLabel):
            lab.setTextFormat(Qt.TextFormat.RichText)
        return box

    def show_doctor(self):
        from .. import doctor
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            report = doctor.run_all()
        finally:
            QApplication.restoreOverrideCursor()
        icon = {"ok": "<span style='color:#27ae60'>✓</span>", "warn": "<span style='color:#f67400'>!</span>",
                "fail": "<span style='color:#da4453'>✗</span>", "info": "·"}
        parts = []
        for section, checks in report:
            parts.append(f"<h3>{html.escape(section)}</h3><table cellspacing='4'>")
            for c in checks:
                extra = f"<br><span style='color:gray'>{html.escape(c.detail)}</span>" if c.detail else ""
                if c.fix:
                    extra += "<br>Fix: <code>" + html.escape(c.fix).replace("\n", "<br>") + "</code>"
                parts.append(f"<tr><td valign='top'><b>{icon[c.status]}</b></td>"
                             f"<td>{html.escape(c.title)}{extra}</td></tr>")
            parts.append("</table>")
        dlg = QDialog(self)
        dlg.setWindowTitle("Setup check")
        dlg.resize(640, 520)
        v = QVBoxLayout(dlg)
        tb = QTextBrowser()
        tb.setHtml("".join(parts))
        v.addWidget(tb)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(dlg.reject)
        guide = bb.addButton("Open the walkthrough", QDialogButtonBox.ButtonRole.ActionRole)
        guide.clicked.connect(lambda: dlg.done(2))
        v.addWidget(bb)
        if dlg.exec() == 2:
            self.show_welcome()

    def show_welcome(self):
        from .welcome import Welcome
        self.apply()
        Welcome(self).exec()

    def _battery_history_box(self):
        from .battery import BatteryGraph
        box = self.battery_history = QGroupBox("Battery history (last 7 days)")
        v = QVBoxLayout(box)
        self.battery_estimate = QLabel()
        self.battery_estimate.setWordWrap(True)
        self.battery_graph = BatteryGraph()
        v.addWidget(self.battery_estimate)
        v.addWidget(self.battery_graph)
        self._refresh_battery_history()
        return box

    def _refresh_battery_history(self):
        from .. import battery_history as bh
        if not self.ctx or not getattr(self, "battery_graph", None):
            return
        hist = bh.load(self.ctx.mouse.id, 7)
        self.battery_history.setVisible(bool(hist) or bool(self.battery.levels.get(self.ctx.mouse.group)))
        cfg = settings.load()["battery"]
        self.battery_graph.set_samples(hist, int(cfg["low"]), int(cfg["critical"]))
        est = bh.estimate(hist)
        if est:
            per_day = abs(est["rate_per_day"])
            self.battery_estimate.setText(f"<b>{bh.describe_estimate(est).capitalize()}</b> "
                                          f"({'charging' if est['charging'] else 'using'} about {per_day:g}% a day "
                                          "at your recent rate)")
        elif hist:
            self.battery_estimate.setText("Time left appears after a few hours of use since the last charge.")
        else:
            self.battery_estimate.setText("")

    def _battery_settings_box(self):
        cfg = settings.load()
        b = cfg["battery"]
        box = QGroupBox("Battery indicator (all wireless mice)")
        f = QFormLayout(box)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        show = QCheckBox("Show the battery level on the tray icon")
        show.setChecked(bool(b["show_in_tray"]))
        notify = QCheckBox("Notify me when the battery is low")
        notify.setChecked(bool(b["notify"]))
        low = QSpinBox(); low.setRange(5, 50); low.setSuffix(" %"); low.setValue(int(b["low"]))
        crit = QSpinBox(); crit.setRange(1, 30); crit.setSuffix(" %"); crit.setValue(int(b["critical"]))
        interval = QSpinBox(); interval.setRange(15, 900); interval.setSuffix(" s"); interval.setValue(int(b["interval"]))
        f.addRow(show)
        f.addRow(notify)
        f.addRow("Low warning at", low)
        f.addRow("Critical warning at", crit)
        f.addRow("Check every", interval)

        def save(*_):
            c = settings.load()
            c["battery"].update({"show_in_tray": show.isChecked(), "notify": notify.isChecked(),
                                 "low": low.value(), "critical": min(crit.value(), low.value()),
                                 "interval": interval.value()})
            settings.save(c)
            self.battery.reconfigure()
            self._battery_updated()
        for w in (show, notify):
            w.toggled.connect(save)
        for w in (low, crit, interval):
            w.setKeyboardTracking(False)
            w.valueChanged.connect(save)
        return box

    def _osd_box(self):
        from .. import osd
        o = settings.load()["osd"]
        box = QGroupBox("On-screen display")
        box.setCheckable(True)
        box.setChecked(bool(o.get("enabled", True)))
        f = QFormLayout(box)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        hint = QLabel("Shows a short popup when you change something with a mouse button, so you don't have to "
                      "watch the mouse's LED.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text); font-size: 9pt;")
        f.addRow(hint)
        boxes = {}
        for k, (label, default) in osd.KINDS.items():
            boxes[k] = QCheckBox(label)
            boxes[k].setChecked(bool(o.get(k, default)))
            f.addRow(boxes[k])
        style = QComboBox()
        for key, label in osd.STYLES:
            style.addItem(label, key)
        style.setCurrentIndex(max(0, style.findData(o.get("style", "auto"))))
        style.setToolTip("Automatic uses Plasma's own popup on KDE and a notification elsewhere")
        test = QPushButton("Show an example")
        test.clicked.connect(lambda: osd.show("dpi", "1600 DPI", "Stage 2 of 4", force=True))
        row = QHBoxLayout()
        row.addWidget(style)
        row.addWidget(test)
        f.addRow("Show as", row)
        self.osd_widgets = {"enabled": box, "style": style, **boxes}

        def save(*_):
            c = settings.load()
            c["osd"].update({"enabled": box.isChecked(), "style": style.currentData(),
                             **{k: cb.isChecked() for k, cb in boxes.items()}})
            settings.save(c)
        box.toggled.connect(save)
        style.currentIndexChanged.connect(save)
        for cb in boxes.values():
            cb.toggled.connect(save)
        return box

    # ------------------------------------------------------------------ debug readout
    def _startup_box(self):
        from .. import autostart
        box = QGroupBox("Startup")
        f = QVBoxLayout(box)
        cb = QCheckBox("Start MouseForge in the tray when I log in")
        cb.setChecked(autostart.is_enabled())
        cb.setToolTip("Keeps the tray icon (quick profile switching, battery) available after every login")

        def toggled(on):
            autostart.enable() if on else autostart.disable()
            self.say(f"Start at login {'on' if on else 'off'}")
        cb.toggled.connect(toggled)
        f.addWidget(cb)
        return box

    def _debug_box(self):
        box = QGroupBox("Debug")
        f = QVBoxLayout(box)
        cb = QCheckBox("Show the live polling rate (Hz) and compare it with the setting")
        cb.setChecked(bool(settings.load()["debug"].get("live_hz")))
        hint = QLabel("Shows the rate the mouse really sends at the bottom of the window while you move it, and "
                      "writes a line to the activity log when it changes. Use <b>Test mouse</b> for a full check, "
                      "or <code>mouseforge debug hz</code> in a terminal.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        hint.setStyleSheet("color: palette(placeholder-text); font-size: 9pt;")

        def toggled(on):
            c = settings.load()
            c["debug"]["live_hz"] = bool(on)
            settings.save(c)
            self.say(f"[debug] live polling-rate readout {'on' if on else 'off'}")
            self._restart_debug_hz()
        cb.toggled.connect(toggled)
        f.addWidget(cb)
        f.addWidget(hint)
        return box

    def _restart_debug_hz(self):
        from ..hzmeter import HzMonitor
        if self.hz_monitor:
            self.hz_monitor.stop()
            self.hz_monitor = None
        self.hz_timer.stop()
        on = bool(settings.load()["debug"].get("live_hz")) and self.ctx is not None and self.isVisible()
        self.debug_label.setVisible(on)
        if not on:
            return
        self.hz_monitor = HzMonitor(self.ctx.mouse)
        self._hz_logged = (None, None)
        if not self.hz_monitor.start():
            self.debug_label.setText("<span style='color:#da4453'>⏱ can't read the mouse ("
                                     + html.escape("; ".join(self.hz_monitor.errors) or "no input nodes") + ")</span>")
            self.hz_monitor = None
            return
        self.debug_label.setText("⏱ move the mouse…")
        self.hz_timer.start(250)

    def _update_debug_hz(self):
        from ..hzmeter import expected_rate, verdict
        if not self.hz_monitor or not self.ctx:
            return
        snap = self.hz_monitor.snapshot()
        expected, note = expected_rate(self.ctx)
        if snap["hz"] is None:
            return
        kind, msg = verdict(snap["peak"], expected)
        color = {"ok": "#27ae60", "low": "#da4453", "high": "#f67400"}.get(kind)
        text = f"⏱ <b>{snap['hz']:,.0f} Hz</b> (peak {snap['peak']:,.0f})"
        if expected:
            mark = {"ok": "✓", "low": "✗", "high": "!"}.get(kind, "")
            text += f" · set {expected:,} Hz <span style='color:{color}'>{mark}</span>"
        if self.hz_monitor.via == "twin":
            text += " <small>(via MouseForge remap)</small>"
        elif self.hz_monitor.via == "remapper":
            text += " <small>(via another remapper)</small>"
        self.debug_label.setText(text)
        self.debug_label.setToolTip(f"{msg}\nExpected: {note}" +
                                    (f"\n\n{self.hz_monitor.note}" if self.hz_monitor.via != "direct" else ""))
        # log when the measured peak settles somewhere new, or the verdict changes
        last_peak, last_kind = self._hz_logged
        if last_peak is None or abs(snap["peak"] - last_peak) / last_peak > 0.02 or kind != last_kind:
            self._hz_logged = (snap["peak"], kind)
            self.say(f"[debug] polling {snap['hz']:,.0f} Hz, peak {snap['peak']:,.0f} Hz"
                     + (f"; expected {expected} Hz ({note}): {msg}" if expected else ""))

    def changeEvent(self, e):
        if e.type() == QEvent.Type.ActivationChange:
            self._watch_presses()
        super().changeEvent(e)

    def event(self, e):
        if e.type() == QEvent.Type.ApplicationPaletteChange:   # Qt doesn't pass this one to changeEvent
            self._theme_timer.start(0)
        return super().event(e)

    def _follow_theme(self):
        """The desktop switched between light and dark, or changed its accent colour."""
        app = QApplication.instance()
        fresh = theme.colors_from(app.palette())
        if fresh == self._colors:
            return
        if QApplication.activeModalWidget():   # rebuilding the pages would pull them from under the dialog
            self._theme_timer.start(1000)
            return
        page = self.tabs.tabText(self.tabs.currentIndex())
        if self.ctx:
            self.apply()
        self._colors = theme.apply(app)
        if self.ctx:
            self._device_changed(self.device_combo.currentIndex())   # rebuild the pages in the new colours
            names = [self.tabs.tabText(i) for i in range(self.tabs.count())]
            if page in names:
                self.tabs.setCurrentIndex(names.index(page))

    def showEvent(self, e):
        super().showEvent(e)
        if self.ctx and settings.load()["debug"].get("live_hz") and not self.hz_monitor:
            self._restart_debug_hz()
        self._watch_presses()

    def hideEvent(self, e):   # don't keep reading the mouse while the window is in the tray
        super().hideEvent(e)
        self._watch_presses()
        if self.hz_monitor:
            self.hz_monitor.stop()
            self.hz_monitor = None
            self.hz_timer.stop()

    def _battery_updated(self):
        b = self.battery.levels.get(self.ctx.mouse.group) if self.ctx else None
        cfg = self.battery.cfg
        if b:
            col = level_color(b.get("percent"), int(cfg["low"]), int(cfg["critical"])).name()
            icon = "⚡" if b.get("charging") else "🔋"
            short = f"{b['percent']}%" if b.get("percent") is not None else describe_battery(b)
            self.battery_label.setText(f"{icon} <b style='color:{col}'>{short}</b>")
            from .. import battery_history as bh
            est = bh.describe_estimate(bh.estimate(bh.load(self.ctx.mouse.id, 7)))
            self.battery_label.setToolTip(f"Battery: {describe_battery(b)}" + (f", {est}" if est else "") +
                                          " (refreshed every minute)")
            self.battery_label.setVisible(True)
        else:
            self.battery_label.setVisible(False)
        self._refresh_battery_history()
        if self.ctx:
            self._fill_summary()
        if self.tray:
            self.tray.update_battery()
            self.tray.rebuild()

    def _fill_info(self, probe: bool):
        m, hw = self.ctx.mouse, self.ctx.hardware
        rows = [("Name", m.name), ("Nickname", m.label if m.label != m.name else "-"), ("USB ID", m.id),
                ("Connection", m.bus_name), ("Driver", device_page.DRIVERS.get(hw.name, hw.name) if hw else "no hardware driver"),
                ("Serial / uniq", m.uniq or "-"),
                ("Event nodes", ", ".join(f"{e.sysname}{' (pointer)' if e.is_pointer else ''}" for e in m.events)),
                ("hidraw nodes", ", ".join(h["sysname"] for h in m.hidraws) or "-"),
                ("Hardware backend", self.ctx.hardware.description if self.ctx.hardware else "none"),
                ("Pointer backend", self.ctx.pointer.description if self.ctx.pointer else "none"),
                ("Remap service", self._service)]
        if probe and self.ctx.hardware:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                rows += list(self.ctx.hardware.info().items())
            finally:
                QApplication.restoreOverrideCursor()
        table = "<table cellspacing='6'>" + "".join(
            f"<tr><td><b>{html.escape(str(k))}</b></td><td>{html.escape(str(v))}</td></tr>" for k, v in rows) + "</table>"
        self.info_label.setText(table)

    # ------------------------------------------------------------------ buttons
    def _has_layer_button(self) -> bool:
        return any(actions.is_layer(a) for a in self.buttons_map.values())

    def _set_layer_view(self, shift: bool):
        self.editing_shift = shift and self._has_layer_button()
        self.editing_app = None
        self._fill_buttons()

    def _set_app_view(self, index: int):
        self.editing_shift = False
        if not self.app_rules:
            if not self._add_app():
                self._fill_buttons()
                return
            index = len(self.app_rules) - 1
        self.editing_app = max(0, min(index, len(self.app_rules) - 1))
        self._fill_buttons()

    @staticmethod
    def _app_label(rule) -> str:
        if rule.get("field") == "steam":
            from .. import steam
            return steam.rule_label(rule)
        return f"Title: {rule['pattern']}" if rule.get("field") == "title" else rule["pattern"]

    def _app_combo_picked(self, i):
        if i >= len(self.app_rules):   # "Add an app…"
            if self._add_app():
                i = len(self.app_rules) - 1
            else:
                i = self.editing_app or 0
        self._set_app_view(i)

    def _add_app(self) -> bool:
        from .. import autoswitch, steam
        seen, items = set(), []
        games: dict[str, tuple[str, str]] = {}   # list entry -> (app id, name)

        def add_game(appid, name):
            label = f"Steam: {name}"
            if label not in games:
                games[label] = (appid, name)
                items.append(label)

        for w in autoswitch.recent_windows():
            if w.get("steam"):
                add_game(w["steam"], steam.game_name(w["steam"]))
                continue
            c = (w.get("class") or w.get("name") or "").strip()
            if c and c.lower() not in seen and not any(r["pattern"].lower() == c.lower() for r in self.app_rules):
                seen.add(c.lower())
                items.append(c)
        add_game("*", "any game")
        for g in steam.installed_games():
            add_game(g["appid"], g["name"])
        pat, ok = QInputDialog.getItem(self, "Buttons in an app", "App (window class; wildcards like *steam* work)\n"
                                       "or a Steam game. Recently used apps come first:", items, 0, True)
        pat = (pat or "").strip()
        if not ok or not pat:
            return False
        field, name = "class", ""
        if pat in games:
            (pat, name), field = games[pat], "steam"
        for i, r in enumerate(self.app_rules):
            if r["pattern"].lower() == pat.lower() and r.get("field", "class") == field:
                self.editing_app = i
                return True
        rule = {"pattern": pat, "field": field, "buttons": {}}
        if name:
            rule["name"] = "Any Steam game" if pat == "*" else name
        self.app_rules.append(rule)
        self._mark_dirty()
        return True

    def _remove_app(self):
        if self.editing_app is None or self.editing_app >= len(self.app_rules):
            return
        del self.app_rules[self.editing_app]
        self._mark_dirty()
        if self.app_rules:
            self.editing_app = 0
        else:
            self.editing_app = None
        self._fill_buttons()

    def _fill_buttons(self):
        has_layer = self._has_layer_button()
        if not has_layer:
            self.editing_shift = False
        if self.editing_app is not None and self.editing_app >= len(self.app_rules):
            self.editing_app = None
        rule = self.app_rules[self.editing_app] if self.editing_app is not None else None
        self.layer_normal.setChecked(not self.editing_shift and rule is None)
        self.layer_shift.setChecked(self.editing_shift)
        self.layer_shift.setEnabled(has_layer)
        self.layer_app.setChecked(rule is not None)
        self.app_combo.setVisible(rule is not None)
        self.app_remove.setVisible(rule is not None)
        if rule is not None:
            self.app_combo.blockSignals(True)
            self.app_combo.clear()
            for r in self.app_rules:
                self.app_combo.addItem(self._app_label(r))
            self.app_combo.addItem(QIcon.fromTheme("list-add"), "Add an app…")
            self.app_combo.setCurrentIndex(self.editing_app)
            self.app_combo.blockSignals(False)
            self.layer_hint.setText(f"What each input does in <b>{html.escape(self._app_label(rule))}</b>. Grey entries "
                                    "follow the profile; change one to override it in this app only.")
        else:
            self.layer_hint.setText("Showing what each input does while the shift button is held; "
                                    "\"Default\" means its normal mapping." if self.editing_shift else
                                    ("" if has_layer else "Tip: set a button to \"Shift layer (hold)\" to get a "
                                     "second set of mappings."))
        inputs = list(self.ctx.mouse.buttons)
        known = {code for code, _ in inputs}
        app_codes = [k for r in self.app_rules for k in r["buttons"]]
        for code in list(self.buttons_map) + list(self.shift_map) + app_codes + self.learned_buttons:
            if code not in known:   # detected buttons (keyboard-interface keys, unnamed buttons)
                inputs.append((code, devices.code_label(code)))
                known.add(code)
        entries = [self._entry(code, label, rule) for code, label in inputs]
        self.buttons_view.set_entries(entries)
        self.btn_table.setRowCount(len(inputs))
        for r, (code, label) in enumerate(inputs):
            it = QTableWidgetItem(label)
            it.setData(Qt.ItemDataRole.UserRole, code)
            it.setToolTip(code)
            self.btn_table.setItem(r, 0, it)
            e = entries[r]
            ai = QTableWidgetItem(e.text)
            if e.kind in ("same", "locked"):
                ai.setForeground(self.palette().placeholderText())
            elif e.kind == "set":
                f = ai.font()
                f.setBold(True)
                ai.setFont(f)
            self.btn_table.setItem(r, 1, ai)
            b = QPushButton("Change")
            b.setObjectName("small")
            b.setEnabled(e.kind != "locked")
            b.clicked.connect(lambda _=False, row=r: self._edit_button(row))
            if self.btn_table.cellWidget(r, 2):   # Qt deletes it later, and it may show until then
                self.btn_table.cellWidget(r, 2).hide()
            self.btn_table.setCellWidget(r, 2, b)
        self._fill_chords()

    def _entry(self, code: str, label: str, rule: dict | None) -> Entry:
        """What an input does in the view shown (normal, shift or one app)."""
        base = self.buttons_map.get(code)
        if (self.editing_shift or rule is not None) and actions.is_layer(base):
            return Entry(code, label, "(this is the shift button)", "locked")
        if rule is not None:
            own = rule["buttons"].get(code)
            if own is None:
                return Entry(code, label, f"Same as profile ({actions.describe(base) if base else 'normal'})", "same")
            return Entry(code, label, "Normal (not remapped here)" if own.get("type") == "default"
                         else actions.describe(own), "set")
        action = (self.shift_map if self.editing_shift else self.buttons_map).get(code)
        return Entry(code, label, actions.describe(action), "set" if action else "default")

    def _set_buttons_view(self, view: str, remember: bool = True):
        as_list = view == "list"
        self.view_mouse.setChecked(not as_list)
        self.view_list.setChecked(as_list)
        self.buttons_view.setVisible(not as_list)
        self.btn_table.setVisible(as_list)
        if remember:
            cfg = settings.load()
            cfg["ui"]["buttons_view"] = view
            settings.save(cfg)

    # -- presses on the real mouse
    def _watch_presses(self):
        """Listen while the Buttons page is in front, and only then."""
        if (self.ctx and self.buttons_view and self.isVisible() and self.isActiveWindow()
                and not QApplication.activeModalWidget() and self.tabs.tabText(self.tabs.currentIndex()) == "Buttons"):
            self.presses.start(self.ctx.mouse)
            self.press_hint.setText(
                "Click a button to change what it does, or press it on your mouse. A button you've already changed "
                "may not be recognised by pressing it; click it instead." if self.presses.active else
                "Click a button to change what it does.")
        else:
            self.presses.stop()
            self._press_timer.stop()

    def _pressed(self, code: str, twin: bool):
        if not self.buttons_view or code not in self.buttons_view.callouts:
            return   # e.g. a keyboard on the same receiver
        if twin:   # through the remap service: only unchanged buttons come out as themselves
            maps = [self.buttons_map, self.shift_map, *(r["buttons"] for r in self.app_rules)]
            if any(code in m for m in maps) or code in outputs([maps, [c["action"] for c in self.chord_list]]):
                return
        self.buttons_view.flash(code)
        if code not in USES_PAGE and not self._press_timer.isActive():
            self._press_code = code
            self._press_timer.start()

    def _press_open(self):
        if self.buttons_view and self.presses.active and self.buttons_view.callouts[self._press_code].isEnabled():
            self._edit_code(self._press_code)

    def _fill_chords(self):
        self.chord_table.setRowCount(len(self.chord_list))
        for r, c in enumerate(self.chord_list):
            it = QTableWidgetItem(chords.label(c))
            it.setToolTip(" + ".join(c["buttons"]))
            self.chord_table.setItem(r, 0, it)
            ai = QTableWidgetItem(actions.describe(c["action"]))
            f = ai.font()
            f.setBold(True)
            ai.setFont(f)
            self.chord_table.setItem(r, 1, ai)
            b = QPushButton("Change")
            b.setObjectName("small")
            b.clicked.connect(lambda _=False, row=r: self._edit_chord(row))
            self.chord_table.setCellWidget(r, 2, b)
            rm = QToolButton()
            rm.setObjectName("icon")
            rm.setText("✕")
            rm.setToolTip("Remove chord")
            rm.clicked.connect(lambda _=False, row=r: self._remove_chord(row))
            self.chord_table.setCellWidget(r, 3, rm)
        self.chord_table.setVisible(bool(self.chord_list))
        self.chord_table.setFixedHeight(44 + 46 * len(self.chord_list))
        self.chord_empty.setVisible(not self.chord_list)

    def _edit_chord(self, row):
        if not self.ctx:
            return
        from .chord_dialog import ChordDialog
        current = self.chord_list[row] if row is not None else None
        taken = {chords.key(c["buttons"]) for i, c in enumerate(self.chord_list) if i != row}
        inputs = list(self.ctx.mouse.buttons) + [(c, devices.code_label(c)) for c in self.learned_buttons]
        stages = len(self.dpi_editor.get()) if self.dpi_editor else 0
        dlg = ChordDialog(self, inputs, current, taken, profiles.list_profiles(self.ctx.mouse.id), stages)
        if not dlg.exec() or not dlg.result:
            return
        if row is None:
            self.chord_list.append(dlg.result)
        else:
            self.chord_list[row] = dlg.result
        self._fill_chords()
        self._mark_dirty()

    def _remove_chord(self, row):
        if 0 <= row < len(self.chord_list):
            del self.chord_list[row]
            self._fill_chords()
            self._mark_dirty()

    def _detect_button(self):
        if not self.ctx:
            return
        from .detect import NORMAL, DetectButtonDialog
        rule = self.app_rules[self.editing_app] if self.editing_app is not None else None
        where = (f"In {self._app_label(rule)}: " if rule else "While shift is held: " if self.editing_shift else "")

        def about(code):   # in the view the page shows, which is also the one "Change" edits
            e = self._entry(code, "", rule)
            return (where + e.text if where else NORMAL if e.kind == "default" else f"Set to: {e.text}",
                    e.kind != "locked")

        self.apply()   # what the service does is what's shown
        dlg = DetectButtonDialog(self, self.ctx.mouse, self.buttons_map, self.chord_list, about)
        if not dlg.exec() or not dlg.result_name:
            return
        name = dlg.result_name
        if name not in self.learned_buttons:
            self.learned_buttons.append(name)
        self._fill_buttons()
        self._edit_code(name)

    def _edit_button(self, row):
        self._edit_code(self.btn_table.item(row, 0).data(Qt.ItemDataRole.UserRole))

    def _edit_code(self, code: str):
        if not self.ctx:   # no mouse connected
            return
        label = devices.code_label(code)
        if code == "BTN_LEFT":
            if QMessageBox.question(self, APP_NAME, "Remapping the left button can make the mouse hard to use. "
                                    "Continue?") != QMessageBox.StandardButton.Yes:
                return
        stages = len(self.dpi_editor.get()) if self.dpi_editor else 0
        if self.editing_app is not None:
            rule = self.app_rules[self.editing_app]
            base = self.buttons_map.get(code)
            dlg = ActionDialog(self, f"{label} in {self._app_label(rule)}", rule["buttons"].get(code, base),
                               profiles.list_profiles(self.ctx.mouse.id), stages, in_layer=True,
                               holdable=not code.startswith("WHEEL_"))
            if dlg.exec() and dlg.result_action is not None:
                a = dlg.result_action
                if a == base or (a["type"] == "default" and not base):
                    rule["buttons"].pop(code, None)          # same as the profile: just follow it
                else:
                    rule["buttons"][code] = a                # incl. "default" = not remapped in this app
                self._fill_buttons()
                self._mark_dirty()
            return
        target = self.shift_map if self.editing_shift else self.buttons_map
        title = f"{label} (while shift is held)" if self.editing_shift else label
        dlg = ActionDialog(self, title, target.get(code), profiles.list_profiles(self.ctx.mouse.id), stages,
                           in_layer=self.editing_shift, holdable=not code.startswith("WHEEL_"))
        if dlg.exec() and dlg.result_action is not None:
            a = dlg.result_action
            if a["type"] == "default":
                target.pop(code, None)
            else:
                target[code] = a
            self._fill_buttons()
            self._mark_dirty()

    # ------------------------------------------------------------------ state
    def _mark_dirty(self, *_):
        """A control changed: apply it once nothing has changed for a moment."""
        if not self._loading:
            self._update_speed_note()
            self._apply_timer.start()

    def _update_speed_note(self):
        text = pointer_page.note({k: w.get() for k, w in self.motion_widgets.items()}, self._main_motion)
        self.speed_note.setText(text)
        self.speed_note.setVisible(bool(text))

    @property
    def dirty(self) -> bool:
        return self._apply_timer.isActive()

    def _set_clean(self, text=""):
        """The controls now show what's in use: later changes are compared with this."""
        self._apply_timer.stop()
        self._base = copy.deepcopy(self.collect())
        if text:
            self.show_toast(text)

    def show_toast(self, text: str, ms: int = 3500):
        """ms = 0 keeps it up until the next one."""
        self.toast.setText(text)
        self.toast.setToolTip("")
        self.toast.setVisible(True)
        if ms:
            self._toast_timer.start(ms)
        else:
            self._toast_timer.stop()

    def _toast_ok(self, text: str):
        undo = " — <a href='undo'>Undo</a>" if self._undo else ""
        self.show_toast(f"<span style='color:#27ae60'>✓ {html.escape(text)}</span>{undo}", 7000)

    def _toast_failed(self, error: str):
        short = html.escape(error.strip().splitlines()[0][:90] if error.strip() else "unknown error")
        undo = " · <a href='undo'>Undo</a>" if self._undo else ""
        self.show_toast(f"<span style='color:#da4453'><b>Not applied:</b> {short}</span><br>Saved in the profile; "
                        f"will retry when the mouse is back. <a href='retry'>Try now</a>{undo}", 0)
        self.toast.setToolTip(error)

    def _toast_link(self, what: str):
        if what == "undo":
            self.undo()
        elif what == "retry":
            self._retry()

    def _page_changed(self, row):
        self.page_title.setText(self.tabs.tabText(row))
        subs = {"Performance": "Settings stored on the mouse itself",
                "Lighting": "Effects, colours and brightness",
                "Pointer": "How fast the pointer and the wheel move",
                "Buttons": "What every button and wheel direction does",
                "Automation": "Switch profiles automatically per app",
                "Device": "How your mouse is doing, and its battery"}
        self.page_sub.setText(subs.get(self.tabs.tabText(row), ""))
        if self.tabs.tabText(row) == "Device":   # the service may have been started or stopped since
            self._service = remap_service_state()
            self._fill_info(probe=False)
            self._fill_summary()
        self._watch_presses()

    def collect(self) -> dict:
        hw = {k: w.get() for k, w in self.hw_widgets.items()}
        if self.dpi_editor:
            hw["dpi_stages"] = self.dpi_editor.get()
            if self.dpi_editor.active_cap:
                hw["active_stage"] = self.dpi_editor.active()
        ptr = {k: w.get() for k, w in self.ptr_widgets.items()}
        shift = dict(self.shift_map) if self._has_layer_button() else {}
        mot = motion.clean({k: w.get() for k, w in self.motion_widgets.items()})
        from .. import appbuttons
        return {"hardware": hw, "pointer": ptr, "buttons": dict(self.buttons_map), "buttons_shift": shift,
                "motion": mot, "app_buttons": appbuttons.clean(self.app_rules),
                "chords": chords.clean(self.chord_list)}

    def show_values(self, values: dict):
        self._loading = True
        try:
            hw = values.get("hardware", {})
            for k, w in self.hw_widgets.items():
                if k in hw:
                    w.set(hw[k])
            if self.dpi_editor:
                self.dpi_editor.set(hw.get("dpi_stages"), hw.get("active_stage", 1))
            ptr = values.get("pointer", {})
            for k, w in self.ptr_widgets.items():
                if k in ptr:
                    w.set(ptr[k])
            mot = motion.full(values.get("motion"))
            for k, w in self.motion_widgets.items():
                w.set(mot[k])
            self._update_speed_note()
            self.buttons_map = dict(values.get("buttons", {}))
            self.shift_map = dict(values.get("buttons_shift", {}))
            self.app_rules = copy.deepcopy(values.get("app_buttons") or [])
            self.chord_list = copy.deepcopy(values.get("chords") or [])
            self._fill_buttons()
        finally:
            self._loading = False

    def load_current(self):
        if not self.ctx:   # no mouse connected
            return
        cur = profiles.merge_changes(self.ctx.read(), {}, self._unsent.get(self.ctx.mouse.id, {}))
        active = profiles.get_active(self.ctx.mouse.id)
        data = profiles.load(self.ctx.mouse.id, active) if active else None
        cur["buttons"] = (data or {}).get("buttons", {})
        cur["buttons_shift"] = (data or {}).get("buttons_shift", {})
        cur["motion"] = (data or {}).get("motion", {})
        cur["app_buttons"] = (data or {}).get("app_buttons", [])
        cur["chords"] = (data or {}).get("chords", [])
        self.show_values(cur)
        self._set_clean()

    def say(self, text):
        self.log.appendPlainText(text)

    # ------------------------------------------------------------------ apply
    def _send(self, ctx, values) -> str:
        """Send hardware + pointer values, plus any that failed before. Returns "" or what went wrong;
        values that didn't get through are kept for the next try."""
        dev = ctx.mouse.id
        todo = profiles.merge_changes(self._unsent.get(dev, {}), {}, {r: values.get(r) for r in ("hardware", "pointer")})
        if not todo.get("hardware") and not todo.get("pointer"):
            return ""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if (todo.get("hardware") and not ctx.hardware) or (todo.get("pointer") and not ctx.pointer):
                raise BackendError("the mouse's driver isn't available right now")
            for line in ctx.apply(todo):
                self.say(line)
        except Exception as e:   # also D-Bus and driver errors: this runs from timers, where they'd end the app
            self._unsent[dev] = todo
            return str(e) or type(e).__name__
        finally:
            QApplication.restoreOverrideCursor()
        self._unsent.pop(dev, None)
        return ""

    def _report(self, error: str, text: str = "Applied"):
        """Tell the user how it went, and plan another try if it didn't work."""
        if not error:
            self._retry_timer.stop()
            self._toast_ok(text)
            return
        self.say(f"ERROR: {error}")
        self._toast_failed(error)
        self._retry_timer.start(RETRY_FIRST)

    def _retry(self):
        self._retry_timer.stop()
        if not self.ctx or self.ctx.mouse.id not in self._unsent:
            return
        error = self._send(self.ctx, {})
        if error:
            self._toast_failed(error)
            self._retry_timer.start(min(RETRY_MAX, self._retry_timer.interval() * 2))
        else:
            self._report("")

    def _in_use(self, dev: str, name: str) -> bool:
        return (profiles.get_active(dev) or "").lower() == name.lower()

    def _save_data(self, dev: str, name: str, data: dict):
        profiles.save(dev, name, device_name=data.get("device_name") or self.ctx.mouse.name,
                      **{k: data.get(k) or ([] if k in ("app_buttons", "chords") else {}) for k in PARTS})

    def _clean(self, vals: dict) -> dict:
        """collect()ed values, checked by the drivers."""
        out = dict(vals)
        for role, backend in (("hardware", self.ctx.hardware), ("pointer", self.ctx.pointer)):
            try:
                out[role] = backend.clean(vals[role]) if backend else {}
            except Exception:   # the mouse or its driver just went away: the controls only give valid values
                pass
        return out

    def _target_profile(self) -> str:
        """The profile the window shows; a new one holding the current settings if there isn't any."""
        dev = self.ctx.mouse.id
        for name in (self._shown_active, profiles.get_active(dev)):
            if name and profiles.load(dev, name) is not None:
                return name
        name = profiles.unique_name(dev, "Default")
        self._save_data(dev, name, self._clean(self._base))
        profiles.set_active(dev, name)
        self.say(f"Created profile '{name}' to hold your settings")
        self._refresh_profiles()
        return name

    def apply(self) -> bool:
        """Do the waiting changes now: store them in the profile shown and send them to the mouse.
        Only what changed is stored and sent. False if the mouse didn't take them."""
        self._apply_timer.stop()
        if not self.ctx or self._base is None:
            return True
        vals, old = copy.deepcopy(self.collect()), self._base
        if vals == old:
            return True
        dev = self.ctx.mouse.id
        try:
            name = self._target_profile()
            before = profiles.load(dev, name) or {}
            self._save_data(dev, name, profiles.merge_changes(before, self._clean(old), self._clean(vals)))
            after = profiles.load(dev, name) or {}
        except (OSError, ValueError) as e:
            self.say(f"ERROR: {e}")
            self.show_toast("<span style='color:#da4453'><b>Couldn't save the change:</b> "
                            f"{html.escape(str(e))}</span>", 0)
            return False
        self._base = vals
        self._undo.append({"dev": dev, "group": self.ctx.mouse.group, "name": name, "before": before, "after": after,
                           "old": old, "new": vals})
        del self._undo[:-UNDO_STEPS]
        self.say(f"Saved in profile '{name}'")
        if not self._in_use(dev, name):   # the service switched profile in the meantime
            self._toast_ok(f"Saved in '{name}'")
            return True
        error = self._send(self.ctx, self._to_send(old, vals))
        self._report(error)
        return not error

    @staticmethod
    def _to_send(old: dict, new: dict) -> dict:
        """The hardware and pointer settings of `new` that differ from `old`."""
        out = {r: {k: v for k, v in new[r].items() if old[r].get(k) != v} for r in ("hardware", "pointer")}
        if "onboard_slot" in out["hardware"]:   # settings are written to a slot: the new one needs them all
            out["hardware"] = dict(new["hardware"])
        return out

    def undo(self):
        """Take back the last change that was applied."""
        if not self.ctx:
            return
        self.apply()
        while self._undo:
            u = self._undo.pop()
            data = profiles.load(u["dev"], u["name"])
            if data is not None:
                break
        else:
            self.show_toast("Nothing to undo")
            return
        try:
            self._save_data(u["dev"], u["name"], profiles.merge_changes(data, u["after"], u["before"]))
        except OSError as e:
            self._undo.append(u)
            self.show_toast(f"<span style='color:#da4453'>Couldn't undo: {html.escape(str(e))}</span>", 0)
            return
        here = u["dev"] == self.ctx.mouse.id
        if here and (self._shown_active or "").lower() == u["name"].lower():
            shown = {**self.collect(), "app_buttons": self.app_rules}   # with apps that have no overrides yet
            self.show_values(profiles.merge_changes(shown, u["new"], u["old"]))
            self._set_clean()
        if not self._in_use(u["dev"], u["name"]):
            self._toast_ok(f"Undone in '{u['name']}'")
            return
        ctx = self.ctx if here and self.ctx.mouse.group == u["group"] else next(
            (context_for(m) for m in sorted(self.mice, key=lambda m: m.group != u["group"]) if m.id == u["dev"]), None)
        values = self._to_send(u["new"], u["old"])
        if ctx is None:   # unplugged: sent when it's back
            self._unsent[u["dev"]] = profiles.merge_changes(self._unsent.get(u["dev"], {}), {}, values)
            self._toast_ok("Undone; the mouse gets it when it's back")
            return
        self._report(self._send(ctx, values), "Undone")

    def send_all(self):
        """For mice that can't report their settings: make the mouse match what the window shows."""
        if self.ctx:
            self.apply()
            self._report(self._send(self.ctx, self._clean(self.collect())), "Sent all settings")

    # ------------------------------------------------------------------ profiles
    def _show_profile(self, name):
        data = profiles.load(self.ctx.mouse.id, name) or {}
        cur = self.ctx.read()
        for role in ("hardware", "pointer"):
            cur[role].update(data.get(role, {}))
        cur["buttons"] = data.get("buttons", {})
        cur["buttons_shift"] = data.get("buttons_shift", {})
        cur["motion"] = data.get("motion", {})
        cur["app_buttons"] = data.get("app_buttons", [])
        cur["chords"] = data.get("chords", [])
        self.show_values(cur)
        self._set_clean(f"Profile '{name}'")

    def _refresh_profiles(self):
        if not self.ctx:   # no mouse connected
            return
        dev = self.ctx.mouse.id
        names = profiles.list_profiles(dev)
        active = profiles.get_active(dev)
        self._shown_active = active
        self._active_mtime = self._mtime(paths.ACTIVE_FILE)
        if self.automation:
            self.automation.refresh()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        if not names:
            self.profile_combo.addItem("No profiles yet", None)
        for n in names:
            self.profile_combo.addItem(n, n)
        if names:   # none in use: show "Choose a profile" rather than claim the first one is
            self.profile_combo.setCurrentIndex(next((i for i, n in enumerate(names)
                                                     if n.lower() == (active or "").lower()), -1))
        self.profile_combo.blockSignals(False)
        has = bool(self.profile_combo.currentData())
        for b in (self.btn_rename, self.btn_delete, self.act_dup, self.act_export, self.act_share):
            b.setEnabled(has)
        self.profile_pill.setText(self.profile_pill.fontMetrics().elidedText(
            f"● {active}", Qt.TextElideMode.ElideRight, 120) if active else "No profile")
        self.profile_pill.setToolTip(f"Profile in use: {active}" if active else "No profile in use")
        if self.tray:
            self.tray.rebuild()

    def _profile_selected(self, _idx):
        if not self.ctx:   # no mouse connected
            return
        name = self.profile_combo.currentData()
        if name:
            self.switch_profile(self.ctx, name)

    def switch_profile(self, ctx, name):
        self.apply()   # a waiting change belongs to the profile it was made in
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for line in profiles.apply(ctx, name, notify=not self.isVisible()):
                self.say(line)
        except (BackendError, KeyError, OSError, ValueError) as e:
            self.say(f"ERROR: {e}")
            QApplication.restoreOverrideCursor()
            self._refresh_profiles()   # the drop-down already shows the new name
            QMessageBox.warning(self, APP_NAME, f"Could not apply profile:\n\n{e}")
            return
        finally:
            if QApplication.overrideCursor():
                QApplication.restoreOverrideCursor()
        self._unsent.pop(ctx.mouse.id, None)
        if self.ctx and ctx.mouse.group == self.ctx.mouse.group:
            self._retry_timer.stop()
            self._show_profile(name)
            self._set_clean(f"<span style='color:#27ae60'>✓ Profile '{html.escape(name)}' applied</span>")
            self._refresh_profiles()
        elif self.tray:
            self.tray.rebuild()

    def save_profile_as(self):
        if not self.ctx:   # no mouse connected
            return
        self.apply()
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name:")
        if ok and name.strip():
            name = name.strip()
            if name.lower() in (n.lower() for n in profiles.list_profiles(self.ctx.mouse.id)):
                if QMessageBox.question(self, APP_NAME, f"Overwrite '{name}'?") != QMessageBox.StandardButton.Yes:
                    return
            self._save(name)

    def _save(self, name):
        if not self.ctx:   # no mouse connected
            return
        self._save_data(self.ctx.mouse.id, name, self._clean(self.collect()))
        self.say(f"Saved profile '{name}'")
        profiles.set_active(self.ctx.mouse.id, name)   # buttons are already in this profile
        self._set_clean(f"<span style='color:#27ae60'>✓ Saved '{html.escape(name)}'</span>")
        self._refresh_profiles()

    def rename_profile(self):
        if not self.ctx:   # no mouse connected
            return
        self.apply()
        old = self.profile_combo.currentData()
        if not old:
            return
        new, ok = QInputDialog.getText(self, "Rename profile", "New name:", text=old)
        if ok and new.strip() and new.strip() != old:
            try:
                profiles.rename(self.ctx.mouse.id, old, new.strip())
            except (KeyError, ValueError) as e:
                QMessageBox.warning(self, APP_NAME, f"Could not rename:\n\n{e}")
                return
            for u in self._undo:
                if u["dev"] == self.ctx.mouse.id and u["name"].lower() == old.lower():
                    u["name"] = new.strip()
            self._refresh_profiles()

    def duplicate_profile(self):
        if not self.ctx:   # no mouse connected
            return
        name = self.profile_combo.currentData()
        if not name:
            return
        self.apply()
        new, ok = QInputDialog.getText(self, "Duplicate profile", "Name for the copy:", text=f"{name} copy")
        if ok and new.strip():
            final = profiles.duplicate(self.ctx.mouse.id, name, new.strip())
            self.say(f"Duplicated '{name}' as '{final}'")
            self._refresh_profiles()

    def export_profile(self):
        if not self.ctx:   # no mouse connected
            return
        from PyQt6.QtWidgets import QFileDialog
        name = self.profile_combo.currentData()
        if not name:
            return
        self.apply()
        default = os.path.join(os.path.expanduser("~"), f"{profiles.slugify(name)}.mouseforge.json")
        path, _ = QFileDialog.getSaveFileName(self, "Export profile", default, "MouseForge profile (*.json)")
        if path:
            out = profiles.export_profile(self.ctx.mouse.id, name, path)
            self.say(f"Exported '{name}' to {out}")

    def share_profile(self):
        if not self.ctx:
            return
        name = self.profile_combo.currentData()
        if name:
            self.apply()
            from .share_dialog import ShareDialog
            ShareDialog(self, self.ctx.mouse.id, name).exec()

    def import_profile(self, library: bool = False):
        if not self.ctx:   # no mouse connected
            return
        from .share_dialog import ImportDialog
        dlg = ImportDialog(self, self.ctx.mouse.id, self.ctx.mouse.name, library=library)
        if not dlg.exec() or not dlg.result_name:
            return
        final = dlg.result_name
        self.say(f"Imported '{final}'" + "".join(f"\n  note: {n}" for n in dlg.notes))
        self._refresh_profiles()
        if QMessageBox.question(self, APP_NAME, f"Imported '{final}'.\n\nSwitch to it now?") == \
                QMessageBox.StandardButton.Yes:
            self.switch_profile(self.ctx, final)

    def show_sens(self):
        from .. import sens, steam
        from .sens_dialog import SensDialog
        dpi = None
        if self.ctx and self.dpi_editor:
            stages, idx = self.dpi_editor.get(), self.dpi_editor.active() - 1
            if 0 <= idx < len(stages):
                dpi = stages[idx]["dpi"]
        elif self.ctx and "dpi" in self.hw_widgets:
            dpi = self.hw_widgets["dpi"].get()
        mult = 1.0
        if "sensitivity" in self.motion_widgets:
            mult = float(self.motion_widgets["sensitivity"].get())
        try:
            installed = {sens.STEAM_IDS[g["appid"]] for g in steam.installed_games() if g["appid"] in sens.STEAM_IDS}
        except OSError:
            installed = set()
        SensDialog(self, dpi if isinstance(dpi, int) else None, mult, installed).exec()

    def show_tester(self):
        if not self.ctx:
            return
        from .tester import MouseTester
        from ..hzmeter import expected_rate
        expected = None
        if self.dpi_editor:
            stages = self.dpi_editor.get()
            idx = self.dpi_editor.active() - 1
            if 0 <= idx < len(stages):
                expected = stages[idx]["dpi"]
        hz, note = expected_rate(self.ctx)
        if self.hz_monitor:   # one reader at a time is plenty
            self.hz_monitor.stop()
            self.hz_monitor = None
            self.hz_timer.stop()
        self._tester = MouseTester(self, self.ctx.mouse, expected, hz, note)   # keep a reference while it's open
        self._tester.finished.connect(lambda _r: self._restart_debug_hz())
        self._tester.show()

    def delete_profile(self):
        if not self.ctx:   # no mouse connected
            return
        name = self.profile_combo.currentData()
        if name and QMessageBox.question(self, APP_NAME, f"Delete profile '{name}'?") == QMessageBox.StandardButton.Yes:
            self.apply()
            profiles.delete(self.ctx.mouse.id, name)
            self._undo = [u for u in self._undo if (u["dev"], u["name"].lower()) != (self.ctx.mouse.id, name.lower())]
            self.say(f"Deleted profile '{name}'")
            self._refresh_profiles()

    # ------------------------------------------------------------------ window
    def closeEvent(self, e):
        if self.focusWidget():
            self.focusWidget().clearFocus()   # a number still being typed counts
        self.apply()
        if self.tray and self.tray.isVisible() and not self.really_quit:
            e.ignore()
            self.hide()
            self.tray.showMessage(APP_NAME, "Still running in the tray for quick profile switching.",
                                  app_icon(), 2500)
        else:
            e.accept()


class Tray(QSystemTrayIcon):
    def __init__(self, win: MainWindow):
        super().__init__(app_icon(), win)
        self.win = win
        self.setToolTip(APP_NAME)
        win.battery.alert.connect(self._alert)
        self.menu = QMenu()
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)
        self.rebuild()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_window()
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.cycle()

    def toggle_window(self):
        if self.win.isVisible():
            self.win.hide()
        else:
            self.win.show()
            self.win.raise_()
            self.win.activateWindow()

    def cycle(self):
        if not self.win.mice:
            return
        m = self.win.mice[0]
        name = profiles.neighbour(m.id, 1)
        if name:
            ctx = self.win.ctx if self.win.ctx and self.win.ctx.mouse.group == m.group else context_for(m)
            self.win.switch_profile(ctx, name)

    def _alert(self, title, body, critical):
        icon = QSystemTrayIcon.MessageIcon.Critical if critical else QSystemTrayIcon.MessageIcon.Warning
        self.showMessage(title, body, icon, 10000 if critical else 6000)

    def update_battery(self):
        mon = self.win.battery
        cfg = mon.cfg
        b = mon.primary()
        if cfg.get("show_in_tray", True) and b:
            self.setIcon(badge_icon(app_icon(), b, int(cfg["low"]), int(cfg["critical"])))
        else:
            self.setIcon(app_icon())
        self._update_tooltip()

    def _update_tooltip(self):
        tips = [APP_NAME]
        for m in self.win.mice:
            line = f"{m.label}\n   profile: {profiles.get_active(m.id) or 'none'}"
            b = self.win.battery.levels.get(m.group)
            if b:
                line += f" · battery: {describe_battery(b)}"
            tips.append(line)
        self.setToolTip("\n".join(tips))

    def rebuild(self):
        from .. import handedness
        state = tuple((m.group, m.label, tuple(profiles.list_profiles(m.id)), profiles.get_active(m.id),
                       describe_battery(self.win.battery.levels.get(m.group)), handedness.current(m))
                      for m in self.win.mice)
        if state == getattr(self, "_menu_state", None):
            self._update_tooltip()
            return
        self._menu_state = state
        self.menu.clear()
        for m in self.win.mice:
            names = profiles.list_profiles(m.id)
            active = profiles.get_active(m.id)
            b = self.win.battery.levels.get(m.group)
            hdr = self.menu.addAction(m.label + (f"  —  🔋 {describe_battery(b)}" if b else ""))
            hdr.setEnabled(False)
            if not names:
                a = self.menu.addAction("   (no profiles saved)")
                a.setEnabled(False)
            grp = QActionGroup(self.menu)
            for n in names:
                a = QAction(n, self.menu, checkable=True)
                a.setChecked(bool(active) and n.lower() == active.lower())
                a.triggered.connect(lambda _=False, mm=m, nn=n: self._switch(mm, nn))
                grp.addAction(a)
                self.menu.addAction(a)
            hand = QAction(QIcon.fromTheme("input-mouse"), "Left-handed", self.menu, checkable=True)
            hand.setChecked(handedness.current(m))
            hand.setToolTip("Swap the left and right buttons")
            hand.triggered.connect(lambda on, mm=m: self.set_handed(mm, on))
            self.menu.addAction(hand)
            self.menu.addSeparator()
        nxt = self.menu.addAction(QIcon.fromTheme("go-next"), "Next profile (middle-click)")
        nxt.triggered.connect(self.cycle)
        self.menu.addAction(QIcon.fromTheme("configure"), f"Open {APP_NAME}", self.win.show)
        self.menu.addSeparator()
        self.menu.addAction(QIcon.fromTheme("application-exit"), "Quit", self._quit)
        self._update_tooltip()

    def set_handed(self, mouse, on: bool):
        from .. import handedness, osd
        ctx = self.win.ctx if self.win.ctx and self.win.ctx.mouse.group == mouse.group else context_for(mouse)
        if not handedness.supported(ctx):
            self.showMessage(APP_NAME, f"Left-handed mode can't be set for {mouse.label} on this desktop.",
                             QSystemTrayIcon.MessageIcon.Warning, 6000)
            self.rebuild()
            return
        try:
            for line in handedness.set_left_handed(ctx, on):
                self.win.say(line)
        except Exception as e:   # backend errors, D-Bus, a mouse that just left
            self.showMessage(APP_NAME, f"Couldn't switch hands: {e}", QSystemTrayIcon.MessageIcon.Warning, 6000)
            self.rebuild()
            return
        self.win.say(f"{mouse.label}: {handedness.label(on).lower()}")
        osd.show("handed", handedness.label(on), mouse.label)
        w = self.win.ptr_widgets.get(handedness.KEY) if self.win.ctx is ctx else None
        if w is not None:   # keep the open window in step without marking it changed
            loading, self.win._loading = self.win._loading, True
            w.set(on)
            self.win._loading = loading
            if self.win._base:   # already applied and saved: not a change of ours
                self.win._base["pointer"][handedness.KEY] = bool(on)
        self.rebuild()

    def _switch(self, mouse, name):
        ctx = self.win.ctx if self.win.ctx and self.win.ctx.mouse.group == mouse.group else context_for(mouse)
        self.win.switch_profile(ctx, name)

    def _quit(self):
        self.win.apply()
        self.win.really_quit = True
        QApplication.quit()


def run(start_hidden: bool = False) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("mouseforge")
    app.setWindowIcon(app_icon())
    if start_hidden:   # login autostart: desktops that don't keep pointer settings get them back
        import threading
        from ..remap.daemon import restore_session_settings
        threading.Thread(target=restore_session_settings, daemon=True).start()
    theme.apply(app)
    from . import welcome
    first = welcome.needed()   # before the window can write anything
    win = MainWindow()
    if QSystemTrayIcon.isSystemTrayAvailable():
        win.tray = Tray(win)
        win.tray.show()
        app.setQuitOnLastWindowClosed(False)
    if not (start_hidden and win.tray):
        win.show()
        if first:
            QTimer.singleShot(300, win.show_welcome)
    return app.exec()
