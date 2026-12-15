"""MouseForge's look: a minimal, rounded theme derived from the desktop palette.

Light or dark and the accent colour follow the system, so the app fits any desktop. Everything is
plain Qt stylesheets on the Fusion style (predictable across desktops) plus a few generated SVGs
for arrows, checkmarks and switches.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication, QStyleFactory



@dataclass
class Colors:
    dark: bool
    bg: str
    sidebar: str
    card: str
    field: str
    border: str
    hover: str
    text: str
    muted: str
    accent: str
    accent_text: str
    accent_soft: str
    danger: str
    success: str
    warning: str


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def colors_from(pal: QPalette) -> Colors:
    window = pal.color(QPalette.ColorRole.Window)
    dark = window.lightness() < 128
    accent = pal.color(QPalette.ColorRole.Highlight)
    if accent.saturation() < 40:          # grey system accent: use a calm blue instead
        accent = QColor("#3b82f6")
    if dark:
        c = dict(bg="#17191d", sidebar="#121417", card="#1f2227", field="#262a30", border="#2e333a",
                 hover="#2a2e35", text="#e8eaed", muted="#9aa1ab")
    else:
        c = dict(bg="#f5f6f8", sidebar="#eceef2", card="#ffffff", field="#ffffff", border="#e3e5e9",
                 hover="#f0f1f4", text="#1c1f24", muted="#6b7280")
    soft = _mix(QColor(c["card"]), accent, 0.16 if dark else 0.12)
    return Colors(dark=dark, accent=accent.name(), accent_text="#ffffff", accent_soft=soft.name(),
                  danger="#ef4444", success="#22c55e", warning="#f59e0b", **c)


# -- generated icons --------------------------------------------------------------

def _icon_dir() -> str:
    d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "mouseforge", "theme")
    os.makedirs(d, exist_ok=True)
    return d


def _svg(name: str, body: str, w: int, h: int) -> str:
    """Write an SVG once (named by content hash) and return its path for use in stylesheets."""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{body}</svg>'
    digest = hashlib.sha1(svg.encode()).hexdigest()[:10]
    path = os.path.join(_icon_dir(), f"{name}-{digest}.svg")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
    return path.replace("\\", "/")


def _assets(c: Colors) -> dict[str, str]:
    stroke = c.muted
    return {
        "down": _svg("down", f'<path d="M3 5.5l4 4 4-4" fill="none" stroke="{stroke}" stroke-width="1.6" '
                             'stroke-linecap="round" stroke-linejoin="round"/>', 14, 14),
        "up": _svg("up", f'<path d="M3 8.5l4-4 4 4" fill="none" stroke="{stroke}" stroke-width="1.6" '
                         'stroke-linecap="round" stroke-linejoin="round"/>', 14, 14),
        "switch_off": _svg("swoff", f'<rect x="1" y="1" width="38" height="22" rx="11" fill="{c.border}"/>'
                                    '<circle cx="12" cy="12" r="8" fill="#ffffff"/>', 40, 24),
        "switch_on": _svg("swon", f'<rect x="1" y="1" width="38" height="22" rx="11" fill="{c.accent}"/>'
                                  '<circle cx="28" cy="12" r="8" fill="#ffffff"/>', 40, 24),
        "switch_off_dis": _svg("swoffd", f'<rect x="1" y="1" width="38" height="22" rx="11" fill="{c.border}" '
                                         'opacity="0.5"/><circle cx="12" cy="12" r="8" fill="#ffffff" '
                                         'opacity="0.6"/>', 40, 24),
        "radio_off": _svg("roff", f'<circle cx="9" cy="9" r="7.5" fill="{c.field}" stroke="{c.muted}" '
                                  'stroke-width="1.5"/>', 18, 18),
        "radio_on": _svg("ron", f'<circle cx="9" cy="9" r="7.5" fill="{c.field}" stroke="{c.accent}" '
                                'stroke-width="1.5"/>'
                                f'<circle cx="9" cy="9" r="4" fill="{c.accent}"/>', 18, 18),
    }


# -- stylesheet ---------------------------------------------------------------------

def stylesheet(c: Colors) -> str:
    a = _assets(c)
    return f"""
* {{ outline: none; }}
QMainWindow, QDialog {{ background: {c.bg}; }}
QWidget {{ color: {c.text}; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {c.card}; color: {c.text}; border: 1px solid {c.border}; border-radius: 6px;
            padding: 6px 8px; }}

/* layout surfaces */
QFrame#sidebar {{ background: {c.sidebar}; border: none; border-right: 1px solid {c.border}; }}
QFrame#content, QStackedWidget#pages, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {c.bg}; }}
QFrame#deviceCard {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 14px; }}
QLabel#brand {{ font-size: 13pt; font-weight: 700; }}
QLabel#deviceName {{ font-size: 13pt; font-weight: 700; }}
QLabel#pageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#muted, QLabel#hint {{ color: {c.muted}; }}
QLabel#hint {{ font-size: 9pt; }}
QLabel#pill {{ background: {c.accent_soft}; color: {c.text}; border-radius: 10px; padding: 2px 10px;
               font-weight: 600; }}

/* cards: every group box becomes one */
QGroupBox {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 14px; margin-top: 30px;
             padding: 8px 10px 8px 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 4px; top: 4px;
                    padding: 0 2px; color: {c.text}; font-size: 11pt; }}
QGroupBox QLabel {{ font-weight: normal; }}
QGroupBox#untitled {{ margin-top: 4px; }}

/* navigation */
QListWidget#nav {{ background: transparent; border: none; padding: 4px 0; }}
QListWidget#nav::item {{ border-radius: 10px; padding: 9px 12px; margin: 2px 0; color: {c.text}; }}
QListWidget#nav::item:hover {{ background: {c.hover}; }}
QListWidget#nav::item:selected {{ background: {c.accent_soft}; color: {c.text}; font-weight: 600; }}

/* buttons */
QPushButton, QToolButton {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 10px;
                            padding: 7px 14px; }}
QListWidget#choices {{ background: transparent; border: none; outline: none; }}
QListWidget#choices::item {{ background: {c.card}; color: {c.text}; border: 1px solid {c.border}; border-radius: 8px; padding: 7px 10px; }}
QListWidget#choices::item:selected {{ border: 2px solid {c.accent}; padding: 6px 9px; }}
QPushButton#cross {{ padding: 7px 0; }}
QLabel#handle {{ color: {c.muted}; }}
QLabel#handle:focus {{ color: {c.accent}; }}
QPushButton#more {{ background: transparent; border: none; padding: 7px 8px 7px 4px; font-weight: 600; text-align: left; }}
QPushButton#more:focus {{ color: {c.accent}; }}
QPushButton:hover, QToolButton:hover {{ background: {c.hover}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c.border}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c.muted}; background: {c.bg}; }}
QPushButton:checked {{ background: {c.accent_soft}; border-color: {c.accent}; font-weight: 600; }}
QPushButton#primary {{ background: {c.accent}; color: {c.accent_text}; border: 1px solid {c.accent};
                       font-weight: 600; }}
QPushButton#primary:hover {{ background: {_mix(QColor(c.accent), QColor('#ffffff'), 0.12).name()}; }}
QPushButton#primary:disabled {{ background: {c.border}; border-color: {c.border}; color: {c.muted}; }}
QToolButton#flat, QPushButton#flat {{ background: transparent; border: none; border-radius: 10px;
                                      padding: 8px 10px; text-align: left; }}
QToolButton#flat:hover, QPushButton#flat:hover {{ background: {c.hover}; }}
QToolButton#flat:checked {{ background: {c.accent_soft}; }}
QToolButton#icon {{ background: transparent; border: none; border-radius: 8px; padding: 5px; }}
QToolButton#icon:hover {{ background: {c.hover}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* fields */
QLineEdit, QPlainTextEdit, QTextBrowser, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {c.field}; border: 1px solid {c.border}; border-radius: 10px; padding: 6px 10px;
    selection-background-color: {c.accent}; selection-color: {c.accent_text}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {c.accent}; }}
QComboBox {{ padding-right: 28px; }}
QComboBox:hover {{ background: {c.hover}; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: right center; }}
QComboBox::down-arrow {{ image: url({a['down']}); width: 14px; height: 14px; }}
QComboBox#bare {{ background: transparent; border: none; font-weight: 600; font-size: 11pt; padding-left: 2px; }}
QComboBox#bare:hover {{ background: {c.hover}; }}
QComboBox QAbstractItemView {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 10px;
                               padding: 4px; selection-background-color: {c.accent_soft};
                               selection-color: {c.text}; outline: none; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right;
    width: 22px; border: none; background: transparent; margin: 3px 3px 0 0; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border;
    subcontrol-position: bottom right; width: 22px; border: none; background: transparent; margin: 0 3px 3px 0; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({a['up']}); width: 12px; height: 12px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({a['down']}); width: 12px; height: 12px; }}

/* switches, radios */
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 40px; height: 24px; }}
QCheckBox::indicator:unchecked {{ image: url({a['switch_off']}); }}
QCheckBox::indicator:checked {{ image: url({a['switch_on']}); }}
QCheckBox::indicator:disabled {{ image: url({a['switch_off_dis']}); }}
QRadioButton::indicator {{ width: 18px; height: 18px; }}
QRadioButton::indicator:unchecked {{ image: url({a['radio_off']}); }}
QRadioButton::indicator:checked {{ image: url({a['radio_on']}); }}

/* sliders */
QSlider::groove:horizontal {{ height: 6px; background: {c.border}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {c.accent}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: #ffffff; border: 2px solid {c.accent}; width: 14px; height: 14px;
                              margin: -6px 0; border-radius: 9px; }}

/* compact controls inside tables */
QTableWidget QComboBox, QTableWidget QLineEdit {{ padding: 4px 8px; border-radius: 8px; margin: 3px 4px; }}
QTableWidget QComboBox {{ padding-right: 24px; }}
QPushButton#small {{ padding: 5px 12px; border-radius: 8px; margin: 4px 6px; }}

/* tables and lists */
QTableWidget {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 12px; gridline-color: transparent;
                selection-background-color: transparent; selection-color: {c.text}; }}
QTableWidget::item {{ padding: 4px 10px; border-bottom: 1px solid {c.border}; }}
QHeaderView::section {{ background: {c.card}; color: {c.muted}; border: none; border-bottom: 1px solid {c.border};
                        padding: 8px 10px; font-weight: 600; }}
QTableCornerButton::section {{ background: {c.card}; border: none; }}

/* tabs (dialogs) */
QTabWidget::pane {{ border: 1px solid {c.border}; border-radius: 12px; background: {c.card}; top: -1px; }}
QTabBar::tab {{ background: transparent; border: none; padding: 7px 14px; margin-right: 4px; border-radius: 9px;
                color: {c.muted}; }}
QTabBar::tab:selected {{ background: {c.accent_soft}; color: {c.text}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ background: {c.hover}; }}

/* menus */
QMenu {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px 7px 12px; border-radius: 8px; }}
QMenu::item:selected {{ background: {c.accent_soft}; }}
QMenu::item:disabled {{ color: {c.muted}; }}
QMenu::separator {{ height: 1px; background: {c.border}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 6px; }}

/* scrollbars */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {c.border}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {c.muted}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {c.border}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* toast, activity drawer */
QLabel#toast {{ background: {c.card}; border: 1px solid {c.border}; border-radius: 12px; padding: 7px 14px; }}
QPlainTextEdit#activity {{ font-family: monospace; font-size: 9pt; }}
QDialogButtonBox QPushButton {{ min-width: 80px; }}
"""


def notice_style(c: Colors, kind: str) -> str:
    tone = {"warn": c.warning, "info": c.accent, "error": c.danger}[kind]
    bg = _mix(QColor(c.card), QColor(tone), 0.14 if c.dark else 0.09).name()
    return (f"QLabel, QFrame#notice {{ background: {bg}; border: none; border-left: 3px solid {tone}; "
            f"border-radius: 10px; padding: 10px 14px; }} QFrame#notice QLabel {{ border: none; padding: 0; }}")


_current: Colors | None = None


def current() -> Colors:
    global _current
    if _current is None:
        _current = colors_from(QApplication.instance().palette())
    return _current


def apply(app: QApplication) -> Colors:
    """Switch to Fusion + the MouseForge stylesheet, keeping the system's light/dark palette and accent."""
    global _current
    pal = app.palette()
    if "Fusion" in QStyleFactory.keys():
        app.setStyle("Fusion")       # resets to its own palette; the system's is put back below
    _current = colors_from(pal)
    pal.setColor(QPalette.ColorRole.Link, QColor(_current.accent))   # the default blue is unreadable on dark
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(_current))
    return _current
