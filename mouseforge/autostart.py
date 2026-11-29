"""Start the tray icon at login (a per-user XDG autostart entry)."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

ENTRY = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "mouseforge-tray.desktop"


def _command() -> str:
    exe = shutil.which("mouseforge")
    if exe:
        return f"{shlex.quote(exe)} gui --tray"
    # running from a source checkout
    root = Path(__file__).resolve().parent.parent
    return f"env PYTHONPATH={shlex.quote(str(root))} {shlex.quote(sys.executable)} -m mouseforge gui --tray"


def is_enabled() -> bool:
    return ENTRY.exists()


def enable() -> Path:
    ENTRY.parent.mkdir(parents=True, exist_ok=True)
    ENTRY.write_text("[Desktop Entry]\nType=Application\nName=MouseForge (tray)\n"
                     f"Exec={_command()}\nIcon=mouseforge\nX-KDE-autostart-after=panel\n"
                     "X-GNOME-Autostart-enabled=true\nNoDisplay=true\n", encoding="utf-8")
    return ENTRY


def disable() -> None:
    ENTRY.unlink(missing_ok=True)
