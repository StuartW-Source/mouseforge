"""The "what to match" box of an automation rule: type a pattern, or pick a preset, an app or a game."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QPalette, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import QApplication, QComboBox, QLineEdit, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from .. import apps, autoswitch, steam

RULE = Qt.ItemDataRole.UserRole
HELP = RULE + 1
RECENT_SHOWN = 8


class _Delegate(QStyledItemDelegate):
    """Name with a muted explanation under it; section headings are small and muted."""

    def sizeHint(self, option, index):
        line = option.fontMetrics.height()
        return QSize(380, line + 14 if index.data(RULE) is None else 2 * line + 12)

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text, opt.icon = "", QIcon()
        heading = index.data(RULE) is None
        if heading:
            opt.state &= ~(QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
        (opt.widget.style() if opt.widget else QApplication.style()).drawControl(
            QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        painter.save()
        r = option.rect.adjusted(10, 5, -10, -5)
        fm = option.fontMetrics
        selected = opt.state & QStyle.StateFlag.State_Selected
        text = option.palette.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        muted = option.palette.color(QPalette.ColorRole.Text)
        muted.setAlphaF(0.6)
        if selected:
            muted = text
        if heading:
            f = painter.font()
            f.setBold(True)
            painter.setFont(f)
            painter.setPen(muted)
            painter.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, index.data())
        else:
            icon = index.data(Qt.ItemDataRole.DecorationRole)
            if icon:
                icon.paint(painter, r.x(), r.center().y() - 11, 22, 22)
            r.setLeft(r.left() + 32)
            for line, pen, y in ((index.data(), text, r.top()), (index.data(HELP), muted, r.top() + fm.height())):
                painter.setPen(pen)
                painter.drawText(r.left(), y + fm.ascent(),
                                 fm.elidedText(line or "", Qt.TextElideMode.ElideRight, r.width()))
        painter.restore()


def icon(name: str, fallback: str = "application-x-executable") -> QIcon:
    if name.startswith("/"):
        return QIcon(name)
    i = QIcon.fromTheme(name) if name else QIcon()
    return i if not i.isNull() else QIcon.fromTheme(fallback)


class AppPicker(QComboBox):
    picked = pyqtSignal(dict)   # an entry was chosen: {"field", "pattern", "name"?}
    edited = pyqtSignal()       # a pattern was typed

    def __init__(self, rule: dict):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setCompleter(None)
        self.setItemDelegate(_Delegate(self))
        self.setMaxVisibleItems(12)
        self.lineEdit().setPlaceholderText("Choose an app, or type a pattern")
        self.pattern = self.name = ""
        self._open = False      # the list was opened, so a choice is a real choice
        self._typed = False     # the text was edited by hand since it was last shown
        self._icon = None       # the chosen app's icon, in front of its name
        self._blank = False     # an unfilled "title contains" template: matches nothing yet
        self.lineEdit().textEdited.connect(self._text_edited)
        self.lineEdit().editingFinished.connect(self._commit)
        self.activated.connect(self._chosen)
        self.set_rule(rule)

    # -- the rule shown ------------------------------------------------------------
    def set_rule(self, rule: dict):
        self.pattern = rule.get("pattern", "")
        self.name = rule.get("name", "")
        self._typed = self._blank = False
        self._show()

    def rule_part(self) -> dict:
        out = {"pattern": "" if self._blank else self.pattern}
        if self.name:
            out["name"] = self.name
        return out

    def start_title(self):
        """Ready to type between the stars of a "title contains" pattern."""
        self._blank = True
        self.setFocus()
        self._show(raw=True)
        self.lineEdit().setCursorPosition(1)

    def _show(self, raw: bool = False):
        text = self.pattern if raw or not self.name else self.name
        if self.lineEdit().text() != text:
            self.lineEdit().setText(text)
            self.lineEdit().setCursorPosition(0)
        if self._icon:
            self.lineEdit().removeAction(self._icon)
            self._icon = None
        if self.name and not raw:
            names = {p.label: p.icon for p in apps.PRESETS} | {a.name: a.icon for a in apps.installed()}
            self._icon = self.lineEdit().addAction(icon(names.get(self.name, "")),
                                                   QLineEdit.ActionPosition.LeadingPosition)
        self.setToolTip(f"Matches: {self.pattern}" if self.pattern else "")

    # -- typing ----------------------------------------------------------------------
    def _text_edited(self):
        self._typed = True

    def _commit(self):
        if not self._typed:
            return
        self._typed = False
        text = self.lineEdit().text().strip()
        if text == self.pattern:
            return
        self.pattern, self.name, self._blank = text, "", False
        self._show(raw=True)
        self.edited.emit()

    # (the box has the focus, not its line edit, and opening the list takes it away for a while)
    def focusInEvent(self, ev):
        if ev.reason() != Qt.FocusReason.PopupFocusReason:
            self._open = False
            self._show(raw=True)
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)   # reports finished edits
        if ev.reason() != Qt.FocusReason.PopupFocusReason:
            self._left()

    def _left(self):
        if not self._typed:
            self._show()

    def wheelEvent(self, ev):
        ev.ignore()   # scrolling the page must not change the rule

    # -- the list ----------------------------------------------------------------------
    def showPopup(self):
        self._commit()
        self.fill()
        self.view().setMinimumWidth(max(self.width(), 400))
        super().showPopup()

    def hidePopup(self):
        super().hidePopup()
        QTimer.singleShot(0, self._closed)

    def _closed(self):
        self._open = False

    def fill(self):
        """Build the list afresh: what's open changes."""
        model = QStandardItemModel(self)

        def add(name: str, help_: str, ico: QIcon, rule: dict):
            it = QStandardItem(ico, name)
            it.setData(rule, RULE)
            it.setData(help_, HELP)
            model.appendRow(it)

        def section(title: str, rows: list):
            if not rows:
                return
            it = QStandardItem(title)
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            model.appendRow(it)
            for row in rows:
                add(*row)

        installed = apps.installed()
        recent = autoswitch.recent_windows()

        def app_row(a):
            pat = apps.pattern_for(a, recent)
            return a.name, pat, icon(a.icon), {"field": "class", "pattern": pat, "name": a.name}

        def game_row(appid: str, name: str):
            return name, "Steam game", icon(f"steam_icon_{appid}", "applications-games"), \
                {"field": "steam", "pattern": appid, "name": name}

        def recent_row(w):
            if w.get("steam"):
                return game_row(w["steam"], steam.game_name(w["steam"]))
            cls, a = apps.window_name(w), apps.app_of(w, installed)
            rule = {"field": "class", "pattern": cls}
            if a:
                rule["name"] = a.name
            return a.name if a else cls, w.get("title") or cls, icon(a.icon if a else cls), rule

        section("Suggestions", [(p.label, p.help, icon(p.icon, "applications-games"), p.rule) for p in apps.PRESETS])
        section("Open now", [app_row(a) for a in apps.running(installed)])
        section("Used recently", [recent_row(w) for w in recent[:RECENT_SHOWN]])
        section("Steam games", [game_row(g["appid"], g["name"]) for g in steam.installed_games()])
        section("Installed apps", [app_row(a) for a in installed])

        text, pos = self.lineEdit().text(), self.lineEdit().cursorPosition()
        self.blockSignals(True)
        self.setModel(model)
        self.setCurrentIndex(-1)
        self.blockSignals(False)
        self.lineEdit().setText(text)
        self.lineEdit().setCursorPosition(pos)
        self._open = True

    def _chosen(self, i: int):
        """Qt also reports a "choice" when a typed text happens to equal an entry's name: only count that
        if it was really typed."""
        rule = self.itemData(i, RULE)
        if rule is None or not (self._open or self._typed):
            self._show()
            return
        self._open = False
        self.set_rule(rule)
        self.picked.emit(dict(rule))
