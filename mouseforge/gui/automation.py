"""Automation tab: per-application profile rules."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMenu, QPushButton, QTableWidget, QToolButton, QVBoxLayout, QWidget)

from .. import autoswitch, profiles, steam

FIELDS = [("class", "App (window class)"), ("title", "Window title"), ("steam", "Steam game")]
NOT_INSTALLED = " (not installed)"


def steam_combo(pattern: str = "*", name: str = "") -> QComboBox:
    """Pick a Steam game by name: "Any Steam game" plus the installed library."""
    c = QComboBox()
    c.addItem("Any Steam game", "*")
    for g in steam.installed_games():
        c.addItem(g["name"], g["appid"])
    pattern = str(pattern or "*")
    if c.findData(pattern) < 0:
        c.addItem((name or f"Steam app {pattern}") + NOT_INSTALLED, pattern)
    c.setCurrentIndex(c.findData(pattern))
    c.setMaxVisibleItems(20)
    return c


def steam_choice(c: QComboBox) -> tuple[str, str]:
    """(app id or "*", game name) from a steam_combo."""
    return c.currentData() or "*", c.currentText().removesuffix(NOT_INSTALLED)


class AutomationTab(QWidget):
    changed = pyqtSignal(str)   # log message

    def __init__(self, mouse, service_state: str):
        super().__init__()
        self.mouse = mouse
        self.cfg = autoswitch.load(mouse.id)
        self._loading = True
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.status)

        top = QGroupBox("Automatic profile switching")
        f = QFormLayout(top)
        self.enabled = QCheckBox("Switch this mouse's profile based on the focused app")
        self.enabled.toggled.connect(self._save)
        f.addRow(self.enabled)
        self.default = QComboBox()
        self.default.setToolTip("What happens when you leave a matched app (or focus the desktop). "
                                "'Go back' restores the profile you had before the rule switched it, "
                                "unless you changed profile by hand in the meantime.")
        self.default.activated.connect(self._save)
        f.addRow("When no rule matches", self.default)
        self.notify = QCheckBox("Show a notification when the profile changes automatically")
        self.notify.toggled.connect(self._save)
        f.addRow(self.notify)
        v.addWidget(top)

        conn = QGroupBox("When this mouse is connected")
        f = QFormLayout(conn)
        self.on_connect = QComboBox()
        self.on_connect.setToolTip("Load this profile whenever the mouse is plugged in, and when you log in. "
                                   "Works even with automatic switching off; a rule for the focused app still "
                                   "wins.")
        self.on_connect.activated.connect(self._save)
        f.addRow("Load profile", self.on_connect)
        v.addWidget(conn)

        box = QGroupBox("Rules (first match wins)")
        bl = QVBoxLayout(box)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Match on", "Pattern", "Profile", ""])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        for col, mode, width in ((0, QHeaderView.ResizeMode.Fixed, 185), (1, QHeaderView.ResizeMode.Stretch, 0),
                                 (2, QHeaderView.ResizeMode.Fixed, 160), (3, QHeaderView.ResizeMode.Fixed, 52)):
            hh.setSectionResizeMode(col, mode)
            if width:
                hh.resizeSection(col, width)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setMinimumHeight(200)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(50)
        bl.addWidget(self.table)
        row = QHBoxLayout()
        add = QPushButton(QIcon.fromTheme("list-add"), "Add rule")
        add.clicked.connect(lambda: self._add_rule({"field": "class", "pattern": "", "profile": ""}, focus=True))
        row.addWidget(add)
        self.recent_btn = QPushButton(QIcon.fromTheme("window"), "Add from recent app")
        self.recent_btn.setToolTip("Pick from windows you've focused recently (recorded by the MouseForge service)")
        self.recent_menu = QMenu(self)
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self.recent_btn.setMenu(self.recent_menu)
        row.addWidget(self.recent_btn)
        self.steam_btn = QPushButton(QIcon.fromTheme("steam"), "Add Steam game")
        self.steam_btn.setToolTip("Pick a game from your Steam library. Works for native and Proton games.")
        self.steam_menu = QMenu(self)
        self.steam_menu.aboutToShow.connect(self._fill_steam)
        self.steam_btn.setMenu(self.steam_menu)
        row.addWidget(self.steam_btn)
        row.addStretch()
        bl.addLayout(row)
        hint = QLabel("Patterns are case-insensitive and support <b>*</b> wildcards. Apps use their name, e.g. "
                      "<code>firefox</code>, <code>org.kde.dolphin</code>. For games, choose <b>Steam game</b> "
                      "and pick it by name: native and Proton games are both recognised.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        hint.setStyleSheet("color: palette(placeholder-text); font-size: 9pt;")
        bl.addWidget(hint)
        v.addWidget(box)

        self.refresh(service_state)

    # ------------------------------------------------------------------
    def refresh(self, service_state: str | None = None):
        """Reload profiles/rules (e.g. after a profile was added or renamed)."""
        self._loading = True
        self.cfg = autoswitch.load(self.mouse.id)
        self.names = profiles.list_profiles(self.mouse.id)
        self.enabled.setChecked(bool(self.cfg.get("enabled")))
        self.notify.setChecked(bool(self.cfg.get("notify", True)))
        self.default.clear()
        self.default.addItem("Go back to the profile I was using before", None)
        self.default.addItem("Keep the current profile", autoswitch.KEEP)
        for n in self.names:
            self.default.addItem(n, n)
        i = self.default.findData(self.cfg.get("default"))
        self.default.setCurrentIndex(max(0, i))
        self.on_connect.clear()
        self.on_connect.addItem("Keep the profile it had", None)
        for n in self.names:
            self.on_connect.addItem(n, n)
        want = self.cfg.get("on_connect")
        i = next((k for k in range(self.on_connect.count())
                  if (self.on_connect.itemData(k) or "").lower() == (want or "").lower()), 0)
        self.on_connect.setCurrentIndex(i)
        self.table.setRowCount(0)
        for r in self.cfg.get("rules", []):
            self._add_rule(r)
        self._loading = False
        if service_state is not None:
            self._service_state = service_state
        self._update_status()

    def _update_status(self):
        msgs = []
        if not self.names:
            msgs.append("Save at least two profiles first (profile bar above), then add rules that pick between them.")
        if getattr(self, "_service_state", "active") != "active":
            msgs.append("<b>The MouseForge service isn't running</b>, and it's what watches the focused window. "
                        "Start it: <code>systemctl --user enable --now mouseforge-remap.service</code>")
        else:
            from .. import focus
            ok, why = focus.support()
            if not ok:
                msgs.append(f"Per-app switching isn't available here: {why}.")
            elif self.enabled.isChecked():
                msgs.append(f"✓ Watching the focused window via {why}.")
        self.status.setText("<br>".join(msgs))
        self.status.setVisible(bool(msgs))

    def _profile_combo(self, current: str):
        c = QComboBox()
        for n in self.names:
            c.addItem(n, n)
        if current and current not in self.names:
            c.addItem(f"{current} (missing)", current)
        i = c.findData(current)
        c.setCurrentIndex(max(0, i))
        c.activated.connect(self._save)
        return c

    def _add_rule(self, rule: dict, focus: bool = False):
        r = self.table.rowCount()
        self.table.insertRow(r)
        field = QComboBox()
        for k, label in FIELDS:
            field.addItem(label, k)
        field.setCurrentIndex(max(0, field.findData(rule.get("field", "class"))))
        field.activated.connect(lambda _i, f=field: self._field_changed(f))
        pat = self._pattern_widget(rule)
        prof = self._profile_combo(rule.get("profile", ""))
        rm = QToolButton()
        rm.setObjectName("icon")
        rm.setText("✕")
        rm.setToolTip("Remove rule")
        rm.clicked.connect(lambda: self._remove(rm))
        for col, w in enumerate((field, pat, prof, rm)):
            self.table.setCellWidget(r, col, w)
        if focus:
            pat.setFocus()
        if not self._loading:
            self._save()

    def _pattern_widget(self, rule: dict):
        if rule.get("field") == "steam":
            w = steam_combo(rule.get("pattern") or "*", rule.get("name", ""))
            w.activated.connect(self._save)
            return w
        w = QLineEdit(rule.get("pattern", ""))
        w.setPlaceholderText("e.g. firefox  or  *Blender*")
        w.editingFinished.connect(self._save)
        return w

    def _field_changed(self, combo):
        """Switching to/from "Steam game" swaps the pattern box for a game picker (and back)."""
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, 0) is combo:
                old = self.table.cellWidget(r, 1)
                is_steam = combo.currentData() == "steam"
                if is_steam != isinstance(old, QComboBox):
                    keep = "" if isinstance(old, QComboBox) else old.text()
                    self.table.setCellWidget(r, 1, self._pattern_widget(
                        {"field": combo.currentData(), "pattern": "*" if is_steam else keep}))
                break
        self._save()

    def _fill_steam(self):
        self.steam_menu.clear()
        first = self.names[0] if self.names else ""
        add = lambda appid, name: self._add_rule({"field": "steam", "pattern": appid, "name": name,  # noqa: E731
                                                  "profile": first})
        self.steam_menu.addAction("Any Steam game").triggered.connect(lambda: add("*", "Any Steam game"))
        recent = [w for w in autoswitch.recent_windows() if w.get("steam")]
        if recent:
            self.steam_menu.addSection("Played recently")
            for w in recent[:5]:
                n = steam.game_name(w["steam"])
                self.steam_menu.addAction(n).triggered.connect(lambda _=False, a=w["steam"], n=n: add(a, n))
        games = steam.installed_games()
        self.steam_menu.addSection("Installed" if games else "No installed games found")
        for g in games:
            self.steam_menu.addAction(g["name"]).triggered.connect(
                lambda _=False, a=g["appid"], n=g["name"]: add(a, n))

    def _remove(self, button):
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, 3) is button:
                self.table.removeRow(r)
                break
        self._save()

    def _fill_recent(self):
        self.recent_menu.clear()
        recent = autoswitch.recent_windows()
        if not recent:
            a = self.recent_menu.addAction("Nothing recorded yet. Switch to the app, then come back.")
            a.setEnabled(False)
            return
        for w in recent[:20]:
            if w.get("steam"):   # a Steam game: match it as one, by app id
                n = steam.game_name(w["steam"])
                a = self.recent_menu.addAction(f"{n}    —    Steam game")
                a.triggered.connect(lambda _=False, i=w["steam"], n=n: self._add_rule(
                    {"field": "steam", "pattern": i, "name": n, "profile": self.names[0] if self.names else ""}))
                continue
            title = w.get("title", "")
            label = f"{w['class']}    —    {title[:50]}" if title else w["class"]
            a = self.recent_menu.addAction(label)
            a.triggered.connect(lambda _=False, c=w["class"]: self._add_rule(
                {"field": "class", "pattern": c, "profile": self.names[0] if self.names else ""}))

    def _collect(self) -> dict:
        rules = []
        for r in range(self.table.rowCount()):
            field = self.table.cellWidget(r, 0).currentData()
            w = self.table.cellWidget(r, 1)
            prof = self.table.cellWidget(r, 2).currentData() or ""
            if field == "steam" and isinstance(w, QComboBox):
                appid, name = steam_choice(w)
                rules.append({"field": "steam", "pattern": appid, "name": name, "profile": prof})
            else:
                rules.append({"field": field, "pattern": w.text().strip(), "profile": prof})
        return {"enabled": self.enabled.isChecked(), "default": self.default.currentData(),
                "notify": self.notify.isChecked(), "on_connect": self.on_connect.currentData(), "rules": rules}

    def _save(self, *_):
        if self._loading:
            return
        cfg = self._collect()
        if cfg == self.cfg:
            return
        self.cfg = cfg
        autoswitch.save(self.mouse.id, cfg)
        self._update_status()
        self.changed.emit(f"Per-app rules saved ({len(cfg['rules'])} rule(s), "
                          f"{'on' if cfg['enabled'] else 'off'})")
