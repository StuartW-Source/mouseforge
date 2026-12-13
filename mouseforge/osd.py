"""On-screen display for changes made from a mouse button (DPI stage, profile, sniper, shift layer).

KDE Plasma: Plasma's own OSD (the popup used for volume and brightness). Everywhere else: a short,
transient desktop notification that replaces the previous one, so clicking DPI five times shows one
bubble that updates rather than five stacked ones. Falls back to notify-send without D-Bus.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time

from . import settings

log = logging.getLogger("mouseforge.osd")

KINDS = {   # kind -> (label for settings, on by default)
    "dpi": ("DPI stage changes", True),
    "profile": ("Profile switches", True),
    "sniper": ("Sniper button held", False),
    "layer": ("Shift layer held", False),
    "handed": ("Left/right-handed switched", True),
    "access": ("Click lock on/off", True),
}
STYLES = [("auto", "Automatic"), ("osd", "Desktop OSD (Plasma)"), ("notification", "Notification")]
ICONS = {"dpi": "input-mouse", "profile": "preferences-desktop-peripherals", "sniper": "crosshairs",
         "layer": "input-keyboard", "error": "dialog-warning", "access": "preferences-desktop-accessibility"}
TIMEOUT_MS = 1500

_lock = threading.Lock()
_last_id = 0   # notification id to replace
_last_shown: tuple = ((), 0.0)   # (what, when): the same popup twice within DEDUPE_S is shown once
DEDUPE_S = 1.0


def enabled(kind: str) -> bool:
    cfg = settings.load().get("osd", {})
    if not cfg.get("enabled", True):
        return False
    return bool(cfg.get(kind, KINDS.get(kind, ("", True))[1]))


def _bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _has_owner(bus, name: str) -> bool:
    from gi.repository import Gio, GLib
    try:
        return bool(bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                  "NameHasOwner", GLib.Variant("(s)", (name,)), None,
                                  Gio.DBusCallFlags.NONE, 1000, None).unpack()[0])
    except Exception:
        return False


def _plasma_osd(bus, icon: str, text: str) -> bool:
    from gi.repository import Gio, GLib
    if not _has_owner(bus, "org.kde.plasmashell"):
        return False
    try:
        bus.call_sync("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText",
                      GLib.Variant("(ss)", (icon, text)), None, Gio.DBusCallFlags.NONE, 1000, None)
        return True
    except Exception as e:
        log.debug("Plasma OSD failed: %s", e)
        return False


def _notification(bus, icon: str, title: str, body: str) -> bool:
    global _last_id
    from gi.repository import Gio, GLib
    hints = {"transient": GLib.Variant("b", True), "urgency": GLib.Variant("y", 0),
             "desktop-entry": GLib.Variant("s", "mouseforge")}
    try:
        res = bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                            "org.freedesktop.Notifications", "Notify",
                            GLib.Variant("(susssasa{sv}i)", ("MouseForge", _last_id, icon, title, body, [], hints,
                                                             TIMEOUT_MS)),
                            GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 1000, None)
        _last_id = res.unpack()[0]
        return True
    except Exception as e:
        log.debug("notification failed: %s", e)
        return False


def _notify_send(icon: str, title: str, body: str):
    exe = shutil.which("notify-send")
    if exe:
        subprocess.Popen([exe, "-a", "MouseForge", "-i", icon, "-t", str(TIMEOUT_MS), "-h", "int:transient:1",
                          title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def show(kind: str, title: str, body: str = "", force: bool = False) -> str:
    """Show a change. Returns how it was shown ("osd", "notification", "notify-send", "off")."""
    if not force and not enabled(kind):
        return "off"
    global _last_shown
    style = settings.load().get("osd", {}).get("style", "auto")
    icon = ICONS.get(kind, "input-mouse")
    with _lock:
        what, now = (kind, title, body), time.monotonic()
        if _last_shown[0] == what and now - _last_shown[1] < DEDUPE_S:
            return "duplicate"   # e.g. MouseForge changed the stage and the mouse announced it too
        _last_shown = (what, now)
        try:
            bus = _bus()
        except Exception:
            bus = None
        if bus is not None:
            if style in ("auto", "osd") and _plasma_osd(bus, icon, f"{title}  ·  {body}" if body else title):
                return "osd"
            if _notification(bus, icon, title, body):
                return "notification"
        _notify_send(icon, title, body)
        return "notify-send"
