"""Nicknames for mice ("Desk mouse", "Travel mouse"), shown instead of the long device name.

Stored per mouse model (vendor:product, the same key profiles use) in ~/.config/mouseforge/nicknames.json.
Only for display: matching devices, logs and pointer settings keep using the real name.
"""

from __future__ import annotations

from . import paths

FILE = paths.CONFIG_DIR / "nicknames.json"
MAX_LEN = 40


def load() -> dict[str, str]:
    data = paths.read_json(FILE, {}) or {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str) and v.strip()}


def get(device_id: str) -> str:
    return load().get(device_id, "")


def set_nickname(device_id: str, nickname: str | None) -> str:
    """Set (or clear, with an empty name) a mouse's nickname. Returns what was stored."""
    nick = " ".join((nickname or "").split())[:MAX_LEN]
    data = load()
    if nick:
        data[device_id] = nick
    else:
        data.pop(device_id, None)
    paths.write_json(FILE, data)
    return nick
