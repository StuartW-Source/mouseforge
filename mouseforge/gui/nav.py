"""Sidebar navigation that behaves like a QTabWidget (addTab/tabText/setCurrentIndex...), so pages are
built the same way as before but shown one at a time with a list in the sidebar."""

from __future__ import annotations

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QListWidget, QListWidgetItem, QStackedWidget


class NavPages:
    def __init__(self, nav: QListWidget, stack: QStackedWidget, on_change=None):
        self.nav, self.stack = nav, stack
        self.on_change = on_change
        nav.setIconSize(QSize(18, 18))
        nav.currentRowChanged.connect(self._changed)

    def _changed(self, row):
        if 0 <= row < self.stack.count():
            self.stack.setCurrentIndex(row)
            if self.on_change:
                self.on_change(row)

    # -- QTabWidget-compatible API -------------------------------------------------
    def addTab(self, page, icon, text: str) -> int:
        self.stack.addWidget(page)
        QListWidgetItem(icon, text, self.nav)
        if self.nav.currentRow() < 0:
            self.nav.setCurrentRow(0)
        return self.stack.count() - 1

    def count(self) -> int:
        return self.stack.count()

    def tabText(self, i: int) -> str:
        it = self.nav.item(i)
        return it.text() if it else ""

    def widget(self, i: int):
        return self.stack.widget(i)

    def currentIndex(self) -> int:
        return self.nav.currentRow()

    def setCurrentIndex(self, i: int):
        self.nav.setCurrentRow(i)

    def removeTab(self, i: int):
        w = self.stack.widget(i)
        if w is not None:
            self.stack.removeWidget(w)
        self.nav.blockSignals(True)
        self.nav.takeItem(i)
        self.nav.blockSignals(False)
