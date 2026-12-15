"""Which keys type a character on the user's keyboard layout.

Remaps send physical keys, and the desktop's layout decides what they type: on a UK keyboard Shift+2
is ", on a US one @. The layout comes from the desktop's or the system's settings and is looked up
with libxkbcommon, which every Wayland or X11 desktop has.
"""

from __future__ import annotations

import ast
import configparser
import ctypes
import ctypes.util
import functools
import os
import re
import subprocess
from pathlib import Path

SYSTEM_FILES = [Path("/etc/vconsole.conf"), Path("/etc/default/keyboard"), Path("/etc/X11/xorg.conf.d/00-keyboard.conf")]
LEVELS = ([], ["KEY_LEFTSHIFT"], ["KEY_RIGHTALT"], ["KEY_LEFTSHIFT", "KEY_RIGHTALT"])
TYPING = [*range(2, 14), *range(16, 28), *range(30, 42), 43, *range(44, 54), 57]   # evdev codes, no keypad
EXTRA = [86]   # between Shift and Z; not on every keyboard, so only for what nothing else types


def _us() -> dict[str, list[str]]:
    out = {" ": ["KEY_SPACE"]}
    for c in "abcdefghijklmnopqrstuvwxyz":
        out[c], out[c.upper()] = [f"KEY_{c.upper()}"], ["KEY_LEFTSHIFT", f"KEY_{c.upper()}"]
    for c, s in zip("1234567890", "!@#$%^&*()"):
        out[c], out[s] = [f"KEY_{c}"], ["KEY_LEFTSHIFT", f"KEY_{c}"]
    for pair, name in (("-_", "MINUS"), ("=+", "EQUAL"), ("[{", "LEFTBRACE"), ("]}", "RIGHTBRACE"), (";:", "SEMICOLON"),
                       ("'\"", "APOSTROPHE"), ("`~", "GRAVE"), ("\\|", "BACKSLASH"), (",<", "COMMA"), (".>", "DOT"),
                       ("/?", "SLASH")):
        out[pair[0]], out[pair[1]] = [f"KEY_{name}"], ["KEY_LEFTSHIFT", f"KEY_{name}"]
    return out


US = _us()


# -- which layout ---------------------------------------------------------------------------
def _kde() -> tuple[str, str] | None:
    cfg = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        cfg.read(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kxkbrc")
        sec = cfg["Layout"]
    except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
        return None
    first = sec.get("LayoutList", "").split(",")[0].strip()
    if not first or sec.get("Use", "true").strip().lower() == "false":   # then Plasma uses the system's
        return None
    return first, sec.get("VariantList", "").split(",")[0].strip()


def _gnome() -> tuple[str, str] | None:
    try:
        r = subprocess.run(["gsettings", "get", "org.gnome.desktop.input-sources", "sources"], capture_output=True,
                           text=True, timeout=3)
        for kind, name in ast.literal_eval(r.stdout.strip().removeprefix("@a(ss) ") or "[]"):
            if kind == "xkb":
                lay, _, var = name.partition("+")
                return lay, var
    except (OSError, subprocess.TimeoutExpired, ValueError, SyntaxError, TypeError):
        pass
    return None


def _system() -> tuple[str, str] | None:
    for f in SYSTEM_FILES:
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue

        def value(key):
            m = re.search(rf'^\s*(?:XKB{key}\s*=\s*|Option\s+"Xkb{key}"\s+)"?([^"\s]*)', text, re.I | re.M)
            return m.group(1).split(",")[0] if m else ""
        if value("layout"):
            return value("layout"), value("variant")
    return None


def layout() -> tuple[str, str]:
    """(layout, variant) of the first keyboard layout in use, e.g. ("gb", "")."""
    from .backends.desktop import _desktop
    d = _desktop()
    own = _kde() if d == "kde" else _gnome() if d in ("gnome", "cinnamon") else None
    if own:   # before the environment: Plasma sets XKB_DEFAULT_LAYOUT too, but without the user's variant
        return own
    env = os.environ.get("XKB_DEFAULT_LAYOUT", "").split(",")[0]
    if env:
        return env, os.environ.get("XKB_DEFAULT_VARIANT", "").split(",")[0]
    return _system() or ("us", "")


# -- what its keys type ---------------------------------------------------------------------
class _Names(ctypes.Structure):
    _fields_ = [(n, ctypes.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


@functools.lru_cache(maxsize=1)
def _lib():
    try:
        x = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")
        ptr, u32 = ctypes.c_void_p, ctypes.c_uint32
        for name, res, args in (
                ("xkb_context_new", ptr, [ctypes.c_int]), ("xkb_context_unref", None, [ptr]),
                ("xkb_context_set_log_level", None, [ptr, ctypes.c_int]),
                ("xkb_keymap_new_from_names", ptr, [ptr, ctypes.POINTER(_Names), ctypes.c_int]),
                ("xkb_keymap_unref", None, [ptr]),
                ("xkb_keymap_num_levels_for_key", u32, [ptr, u32, u32]),
                ("xkb_keymap_key_get_syms_by_level", ctypes.c_int,
                 [ptr, u32, u32, u32, ctypes.POINTER(ctypes.POINTER(u32))]),
                ("xkb_keysym_to_utf32", u32, [u32])):
            f = getattr(x, name)
            f.restype, f.argtypes = res, args
        return x
    except (OSError, AttributeError):
        return None


def available() -> bool:
    return _lib() is not None


@functools.lru_cache(maxsize=4)
def char_keys(lay: str, variant: str) -> dict[str, list[str]]:
    """{character: keys to press together}; the US layout if this one can't be looked up."""
    x = _lib()
    if x is None:
        return US
    from evdev import ecodes
    ctx = x.xkb_context_new(0)
    if not ctx:
        return US
    x.xkb_context_set_log_level(ctx, 10)   # critical only: an unknown layout isn't worth stderr noise
    keymap = x.xkb_keymap_new_from_names(ctx, _Names(None, None, lay.encode(), variant.encode(), None), 0)
    out: dict[str, list[str]] = {}
    if keymap:
        syms = ctypes.POINTER(ctypes.c_uint32)()
        for codes, level in [(TYPING, n) for n in range(4)] + [(EXTRA, n) for n in range(4)]:
            for code in codes:
                if level >= x.xkb_keymap_num_levels_for_key(keymap, code + 8, 0):
                    continue
                if x.xkb_keymap_key_get_syms_by_level(keymap, code + 8, 0, level, ctypes.byref(syms)) != 1:
                    continue
                ch = x.xkb_keysym_to_utf32(syms[0])
                if ch >= 32 and ch != 127:
                    name = ecodes.KEY[code]
                    out.setdefault(chr(ch), LEVELS[level] + [name if isinstance(name, str) else name[0]])
        x.xkb_keymap_unref(keymap)
    x.xkb_context_unref(ctx)
    return out or US
