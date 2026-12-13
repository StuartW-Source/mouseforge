"""Sharing profiles: a share code to copy, and importing from a code, link, file or the library."""

from __future__ import annotations

import html
import os
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                             QPushButton, QVBoxLayout)

from .. import profiles, sharing


class ShareDialog(QDialog):
    """Shows a profile's share code, ready to copy into a chat or forum post."""

    def __init__(self, parent, device_id: str, name: str):
        super().__init__(parent)
        self.setWindowTitle(f"Share '{name}'")
        self.setMinimumWidth(520)
        self.device_id, self.name = device_id, name
        self.code = sharing.encode(profiles.load(device_id, name) or {"name": name, "buttons": {}})
        v = QVBoxLayout(self)
        intro = QLabel("Send this code to anyone with MouseForge. They paste it into <b>Import…</b> "
                       "(or run <code>mouseforge profile import 'CODE'</code>) to get this profile.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(intro)
        self.text = QPlainTextEdit(self.code)
        self.text.setReadOnly(True)
        self.text.setFixedHeight(110)
        v.addWidget(self.text)
        row = QHBoxLayout()
        self.copy_btn = QPushButton("Copy code")
        self.copy_btn.clicked.connect(self._copy)
        save = QPushButton("Save as file…")
        save.clicked.connect(self._save)
        row.addWidget(self.copy_btn)
        row.addWidget(save)
        row.addStretch(1)
        v.addLayout(row)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        v.addWidget(box)

    def _copy(self):
        QApplication.clipboard().setText(self.code)
        self.copy_btn.setText("✓ Copied")

    def _save(self):
        default = os.path.join(os.path.expanduser("~"), f"{profiles.slugify(self.name)}.mouseforge.json")
        path, _ = QFileDialog.getSaveFileName(self, "Save profile", default, "MouseForge profile (*.json)")
        if path:
            profiles.export_profile(self.device_id, self.name, path)


class _Bridge(QObject):
    done = pyqtSignal(object, object)   # (result, error) from a worker thread


class ImportDialog(QDialog):
    """Preview and import a shared profile. library=True lists the profile library instead of a paste box."""

    def __init__(self, parent, device_id: str, device_name: str, library: bool = False, source: str = "",
                 urlopen=None):
        super().__init__(parent)
        self.device_id, self.device_name, self.library = device_id, device_name, library
        self.urlopen = urlopen   # tests swap the network out
        self.data: dict | None = None
        self.result_name: str | None = None
        self.notes: list[str] = []
        self.entries: list[dict] = []
        self.online = False
        self._job = 0
        self.bridge = _Bridge()
        self.bridge.done.connect(self._job_done)
        self.setWindowTitle("Profile library" if library else "Import a profile")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)

        if library:
            self.lib_status = QLabel("Loading the library…")
            self.lib_status.setObjectName("hint")
            v.addWidget(self.lib_status)
            self.list = QListWidget()
            self.list.setWordWrap(True)
            self.list.setMinimumHeight(180)
            self.list.currentRowChanged.connect(self._library_picked)
            v.addWidget(self.list)
            self.all_mice = QCheckBox("Also show profiles made for other mice")
            self.all_mice.toggled.connect(self._fill_library)
            v.addWidget(self.all_mice)
        else:
            intro = QLabel("Paste a share code or an https link, or choose a profile file.")
            intro.setWordWrap(True)
            v.addWidget(intro)
            row = QHBoxLayout()
            self.source = QLineEdit(source)
            self.source.setPlaceholderText("mouseforge:1:…   or   https://…")
            self.source.returnPressed.connect(self._load_source)
            load = QPushButton("Load")
            load.setAutoDefault(False)
            load.clicked.connect(self._load_source)
            pick = QPushButton("Choose file…")
            pick.setAutoDefault(False)
            pick.clicked.connect(self._pick_file)
            row.addWidget(self.source, 1)
            row.addWidget(load)
            row.addWidget(pick)
            v.addLayout(row)

        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.TextFormat.RichText)
        self.preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.preview)
        self.cmd_box = QLabel()
        self.cmd_box.setWordWrap(True)
        self.cmd_box.setTextFormat(Qt.TextFormat.RichText)
        self.cmd_box.setStyleSheet("color: #da4453;")
        v.addWidget(self.cmd_box)
        self.keep_cmds = QCheckBox("Keep these commands (only if you trust whoever shared this)")
        v.addWidget(self.keep_cmds)
        f = QFormLayout()
        self.name = QLineEdit()
        f.addRow("Save as", self.name)
        v.addLayout(f)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Import")
        self.buttons.accepted.connect(self._import)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        self._show(None)
        if library:
            self._run(lambda: sharing.library_index(urlopen=self.urlopen), self._library_loaded)
        elif source:
            self._load_source()

    # ---- background work (downloads never freeze the window) ------------------------------------
    def _run(self, fn, then):
        self._job += 1
        job = self._job
        self._then = then

        def work():
            try:
                res, err = fn(), None
            except (ValueError, OSError) as e:
                res, err = None, e
            self.bridge.done.emit((job, res), err)

        threading.Thread(target=work, daemon=True).start()

    def _job_done(self, packed, err):
        job, res = packed
        if job == self._job:   # an older request finishing late is ignored
            self._then(res, err)

    # ---- sources -------------------------------------------------------------------------------
    def _load_source(self):
        text = self.source.text().strip()
        if not text:
            return
        self.preview.setText("Loading…")
        self._run(lambda: sharing.load_source(text, self.urlopen), lambda res, err: self._show(res, err))

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import profile", os.path.expanduser("~"),
                                              "MouseForge profile (*.json);;All files (*)")
        if path:
            self.source.setText(path)
            self._load_source()

    def _library_loaded(self, res, err):
        self.entries, self.online = res or ([], False)
        self._fill_library()

    def _fill_library(self):
        shown = self.entries if self.all_mice.isChecked() else sharing.for_device(self.entries, self.device_id)
        self.shown = shown
        self.list.clear()
        for e in shown:
            it = QListWidgetItem(f"{e['name']}\n{e.get('description', '')}")
            it.setToolTip(e.get("description", ""))
            self.list.addItem(it)
        where = "from GitHub" if self.online else "the copy that came with MouseForge (offline)"
        self.lib_status.setText(f"{len(shown)} profile(s) for this mouse, {where}." if shown
                                else "No library profiles for this mouse yet.")
        if shown:
            self.list.setCurrentRow(0)

    def _library_picked(self, row):
        if not (0 <= row < len(getattr(self, "shown", []))):
            return
        entry = self.shown[row]
        self.preview.setText("Loading…")
        self._run(lambda: sharing.library_profile(entry, self.online, self.urlopen),
                  lambda res, err: self._show(res, err))

    # ---- preview and import --------------------------------------------------------------------
    def _show(self, data, err=None):
        self.data = data
        if err is not None:
            self.preview.setText(f"<span style='color:#da4453'>{html.escape(str(err))}</span>")
        elif data is None:
            self.preview.setText("")
        else:
            lines = sharing.summary(data, self.device_id)
            head = f"<b>{html.escape(data.get('name') or 'Shared profile')}</b>"
            if data.get("description"):
                head += f"<br>{html.escape(data['description'])}"
            body = "<br>".join(html.escape(line).replace("  ", "&nbsp;&nbsp;") for line in lines)
            self.preview.setText(head + ("<br><small>" + body + "</small>" if body else ""))
            self.name.setText(profiles.unique_name(self.device_id, data.get("name") or "Imported"))
        cmds = sharing.commands(data) if data else []
        self.cmd_box.setVisible(bool(cmds))
        self.keep_cmds.setVisible(bool(cmds))
        self.keep_cmds.setChecked(False)
        if cmds:
            items = "".join(f"<li><code>{html.escape(w)}</code>: <code>{html.escape(c)}</code></li>"
                            for w, c in cmds)
            self.cmd_box.setText("<b>This profile runs programs when buttons are pressed.</b> They're left out "
                                 f"unless you keep them:<ul>{items}</ul>")
        self.ok.setEnabled(data is not None)

    def _import(self):
        if not self.data:
            return
        try:
            self.result_name, self.notes = profiles.import_data(
                self.device_id, self.data, self.name.text().strip() or None, device_name=self.device_name,
                keep_commands=self.keep_cmds.isChecked())
        except (ValueError, OSError) as e:
            self._show(self.data, e)
            return
        self.accept()
