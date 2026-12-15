"""Nicknames for mice ("Desk mouse", "Travel mouse"), shown instead of the long device name.

Stored per mouse model (vendor:product, the same key profiles use) in ~/.config/mouseforge/nicknames.json.
Only for display: matching devices, logs and pointer settings keep using the real name.
"""

from __future__ import annotations

import re

from . import paths

FILE = paths.CONFIG_DIR / "nicknames.json"
MAX_LEN = 40


MAKERS = {"glorious", "razer", "logitech", "steelseries", "corsair", "zowie", "benq", "asus", "rog", "hyperx",
          "roccat", "microsoft", "lenovo", "dell", "hp", "pulsar", "lamzu", "endgame", "finalmouse", "vaxee"}
ENDINGS = {"mouse", "gaming", "wireless", "wired", "bluetooth", "receiver", "dongle"}
GENERIC = MAKERS | ENDINGS | {"usb", "optical", "laser", "hid", "device", "2.4g", "2.4ghz"}


def short_name(name: str) -> str:
    """The model only: "Glorious Model D 2 PRO - 4K/8KHz Edition" -> "Model D 2 PRO". Names that would
    be left with nothing telling ("USB Optical Mouse") stay whole."""
    full = " ".join((name or "").split())
    words = re.split(r" - | \(", full)[0].split()
    while words and words[-1].lower() in ENDINGS:
        words.pop()
    while words and words[0].lower() in MAKERS:
        words.pop(0)
    return full if all(w.lower() in GENERIC for w in words) else " ".join(words)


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
