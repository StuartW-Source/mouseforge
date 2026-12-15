"""The Device page in plain words: how the mouse is connected, its battery, and what works."""

from __future__ import annotations

import html
import re

from .pointer_page import DESKTOPS

DRIVERS = {"glorious-core2": "Glorious driver", "openrazer": "OpenRazer", "solaar": "Solaar"}   # others: own name
OK, WARN, INFO = "ok", "warn", "info"
MARKS = {OK: "<span style='color:#22a355'>✓</span>", WARN: "<span style='color:#f67400'><b>!</b></span>", INFO: "·"}
CHECK = " <a href='check'>Open Setup check</a>"


def connection(mouse, hw) -> str:
    if mouse.bus == 5:
        return "Connected by Bluetooth"
    how = str(getattr(hw, "connection", "")).lower()
    # a mouse paired to a Logitech receiver is a HID device of its own (see devices._group_root)
    if "receiver" in how or re.search(r"/[0-9A-F]{4}:[0-9A-F]{4}:[0-9A-F]{4}\.[0-9A-F]+$", str(mouse.group), re.I):
        return "Connected by USB receiver"
    if "wired" in how or "cable" in how:
        return "Connected by USB cable"
    return "Connected by USB" if mouse.bus == 3 else f"Connected ({html.escape(mouse.bus_name)})"


def _battery(b: dict, estimate: str) -> tuple[str, str]:
    if b.get("status") == "asleep":
        return INFO, "The mouse is asleep, so its battery can't be read right now"
    if b.get("percent") is None:
        return INFO, "Battery level unknown"
    return OK, (f"Battery {b['percent']}%" + (", charging" if b.get("charging") else "")
                + (f", {html.escape(estimate)}" if estimate else ""))


def lines(ctx, battery: dict | None, estimate: str, service: str, problems: list[str]) -> list[tuple[str, str]]:
    """[(OK | WARN | INFO, rich text)] for the summary at the top of the page."""
    hw, ptr = ctx.hardware, ctx.pointer
    out = [(OK, connection(ctx.mouse, hw))]
    if battery:
        out.append(_battery(battery, estimate))
    name = html.escape(DRIVERS.get(hw.name, hw.name)) if hw else ""
    if not hw:
        out.append((INFO, "Settings stored on the mouse, such as DPI, can't be changed from here"))
    elif problems:
        out.append((WARN, f"{name} found, but it can't change the mouse's settings yet." + CHECK))
    else:
        out.append((OK, f"Settings on the mouse are changed with {'the ' if name.endswith(' driver') else ''}{name}"))
    if ptr:
        out.append((OK, f"Pointer settings are changed in {html.escape(DESKTOPS.get(ptr.name, 'your desktop'))}"))
    out.append((OK, "Button remapping is on") if service == "active" else
               (WARN, "Button remapping is off: the remap service isn't running." + CHECK))
    return out


def to_html(rows: list[tuple[str, str]]) -> str:
    return "<table cellspacing='5'>" + "".join(
        f"<tr><td width='16' align='center'>{MARKS[k]}</td><td>{text}</td></tr>" for k, text in rows) + "</table>"
