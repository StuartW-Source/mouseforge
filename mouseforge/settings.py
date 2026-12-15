"""App-wide preferences (~/.config/mouseforge/settings.json)."""

from __future__ import annotations

import copy

from . import paths

SETTINGS_FILE = paths.CONFIG_DIR / "settings.json"

DEFAULTS = {
    "battery": {
        "show_in_tray": True,     # draw the level on the tray icon
        "notify": True,           # low / critical notifications
        "low": 20,                # percent
        "critical": 10,           # percent
        "interval": 60,           # seconds between polls
    },
    "osd": {
        "enabled": True,          # on-screen display for changes made from a mouse button
        "style": "auto",          # auto (Plasma OSD if available, else notification) | osd | notification
        "dpi": True,
        "profile": True,
        "sniper": False,
        "layer": False,
    },
    "ui": {
        "buttons_view": "mouse",  # Buttons page: mouse (drawing) | list (table)
        "welcomed": False,        # the first-run walkthrough was finished or skipped
        "macro_view": "list",     # macro editor: list (steps) | text
        "more_open": [],          # pages whose "More settings" section is open
    },
    "debug": {
        "live_hz": False,         # live polling-rate readout in the main window + activity log
    },
}


def load() -> dict:
    data = copy.deepcopy(DEFAULTS)
    stored = paths.read_json(SETTINGS_FILE, {}) or {}
    for section, values in stored.items():
        if isinstance(values, dict) and isinstance(data.get(section), dict):
            data[section].update(values)
        else:
            data[section] = values
    return data


def save(data: dict) -> None:
    paths.write_json(SETTINGS_FILE, data)
