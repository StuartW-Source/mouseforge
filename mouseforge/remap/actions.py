"""Button action model shared by the GUI, CLI and daemon.

An action is a small dict:
  {"type": "default"}                              pass through unchanged
  {"type": "disabled"}                             swallow the input
  {"type": "button", "button": "BTN_MIDDLE"}       act as another mouse button
  {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]}   key or key combo (held while the button is held)
  {"type": "scroll", "direction": "up"}            one wheel notch (up/down/left/right)
  {"type": "command", "command": "konsole"}        run a shell command on press
  {"type": "profile", "target": "next"}            switch profile: next / prev / <profile name>
  {"type": "dpi", "target": "next"}                hardware DPI stage: next / prev / 1..6
  {"type": "sniper", "factor": 0.3}                slow the pointer to 30% while held (instant, any desktop)
  {"type": "sniper", "factor": 0.3, "toggle": true} precision mode: press once for slow, again for normal
  {"type": "layer"}                                hold for the shift layer (profile "buttons_shift")
  {"type": "macro", "mode": "once", "steps": [...]}   key/click sequence; mode once / repeat (while held) / toggle

Macro steps: {"op": "tap"|"down"|"up", "keys": [...]} or {"op": "wait", "ms": 50}. They're edited as
text, e.g. "ctrl+c, wait 50, click left, hold shift, tap a, release shift" (see parse_macro).
"""

from __future__ import annotations

ACTION_TYPES = [
    ("default", "Default"),
    ("disabled", "Disabled"),
    ("button", "Mouse button"),
    ("keys", "Key / shortcut"),
    ("scroll", "Scroll"),
    ("command", "Run command"),
    ("profile", "Switch profile"),
    ("dpi", "Change DPI stage"),
    ("sniper", "Sniper (slow while held)"),
    ("macro", "Macro / rapid-fire"),
    ("layer", "Shift layer (hold)"),
    ("gesture", "Gestures (hold and swipe)"),
    ("taphold", "Tap / hold (two actions)"),
]
TAPHOLD_MS = 200
HOLD_ONLY = {"sniper", "layer", "gesture", "taphold"}   # need a button that can be held


def is_layer(action: dict | None) -> bool:
    """Does this action make its button the shift-layer button (directly or as its hold half)?"""
    if not action:
        return False
    return action.get("type") == "layer" or (action.get("type") == "taphold" and
                                             (action.get("hold") or {}).get("type") == "layer")
GESTURE_DIRS = [("up", "Swipe up"), ("down", "Swipe down"), ("left", "Swipe left"), ("right", "Swipe right"),
                ("tap", "Click without moving")]
GESTURE_PRESETS = {   # KDE Plasma shortcuts; other desktops differ, so these are only a starting point
    "kde": {"up": {"type": "keys", "keys": ["KEY_LEFTMETA", "KEY_W"]},                    # Overview
            "down": {"type": "keys", "keys": ["KEY_LEFTMETA", "KEY_D"]},                  # Peek at desktop
            "left": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_LEFTMETA", "KEY_LEFT"]},   # Previous desktop
            "right": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_LEFTMETA", "KEY_RIGHT"]}},
    "media": {"up": {"type": "keys", "keys": ["KEY_VOLUMEUP"]}, "down": {"type": "keys", "keys": ["KEY_VOLUMEDOWN"]},
              "left": {"type": "keys", "keys": ["KEY_PREVIOUSSONG"]},
              "right": {"type": "keys", "keys": ["KEY_NEXTSONG"]},
              "tap": {"type": "keys", "keys": ["KEY_PLAYPAUSE"]}},
}


def gesture_direction(dx: int, dy: int, threshold: int = 60) -> str | None:
    """'up'/'down'/'left'/'right' for a swipe of at least `threshold` counts, else None (a tap)."""
    if max(abs(dx), abs(dy)) < threshold:
        return None
    if abs(dx) >= abs(dy):
        return "right" if dx > 0 else "left"
    return "down" if dy > 0 else "up"

MACRO_MODES = [("once", "Run once per press"), ("repeat", "Repeat while held"), ("toggle", "Toggle on/off")]
MACRO_PRESETS = [
    ("Rapid-fire left click", "repeat", "click left, wait 40"),
    ("Double click", "once", "click left, wait 30, click left"),
    ("Copy, then paste", "once", "ctrl+c, wait 80, ctrl+v"),
    ("Hold W (auto-run)", "toggle", "hold w, wait 1000"),
]
MAX_MACRO_STEPS = 200
CLICK_NAMES = {"left": "BTN_LEFT", "right": "BTN_RIGHT", "middle": "BTN_MIDDLE", "back": "BTN_SIDE",
               "forward": "BTN_EXTRA"}

MOUSE_BUTTONS = [
    ("BTN_LEFT", "Left click"), ("BTN_RIGHT", "Right click"), ("BTN_MIDDLE", "Middle click"),
    ("BTN_SIDE", "Back (side)"), ("BTN_EXTRA", "Forward (extra)"),
]

SCROLL_DIRS = [("up", "Up"), ("down", "Down"), ("left", "Left"), ("right", "Right")]

# Friendly aliases accepted when typing shortcuts ("ctrl+shift+t", "Super+E", "XF86AudioPlay")
KEY_ALIASES = {
    "ctrl": "KEY_LEFTCTRL", "control": "KEY_LEFTCTRL", "rctrl": "KEY_RIGHTCTRL",
    "shift": "KEY_LEFTSHIFT", "rshift": "KEY_RIGHTSHIFT",
    "alt": "KEY_LEFTALT", "altgr": "KEY_RIGHTALT", "ralt": "KEY_RIGHTALT",
    "super": "KEY_LEFTMETA", "meta": "KEY_LEFTMETA", "win": "KEY_LEFTMETA", "cmd": "KEY_LEFTMETA",
    "esc": "KEY_ESC", "escape": "KEY_ESC", "return": "KEY_ENTER", "enter": "KEY_ENTER",
    "del": "KEY_DELETE", "ins": "KEY_INSERT", "pgup": "KEY_PAGEUP", "pgdn": "KEY_PAGEDOWN",
    "pageup": "KEY_PAGEUP", "pagedown": "KEY_PAGEDOWN", "bksp": "KEY_BACKSPACE",
    "space": "KEY_SPACE", "tab": "KEY_TAB", "print": "KEY_SYSRQ", "prtsc": "KEY_SYSRQ",
    "up": "KEY_UP", "down": "KEY_DOWN", "left": "KEY_LEFT", "right": "KEY_RIGHT",
    "volup": "KEY_VOLUMEUP", "voldown": "KEY_VOLUMEDOWN", "mute": "KEY_MUTE",
    "play": "KEY_PLAYPAUSE", "playpause": "KEY_PLAYPAUSE", "next": "KEY_NEXTSONG", "prev": "KEY_PREVIOUSSONG",
    "xf86audioplay": "KEY_PLAYPAUSE", "xf86audionext": "KEY_NEXTSONG", "xf86audioprev": "KEY_PREVIOUSSONG",
    "xf86audioraisevolume": "KEY_VOLUMEUP", "xf86audiolowervolume": "KEY_VOLUMEDOWN", "xf86audiomute": "KEY_MUTE",
    "-": "KEY_MINUS", "=": "KEY_EQUAL", "+": "KEY_EQUAL", ",": "KEY_COMMA", ".": "KEY_DOT", "/": "KEY_SLASH",
    ";": "KEY_SEMICOLON", "'": "KEY_APOSTROPHE", "[": "KEY_LEFTBRACE", "]": "KEY_RIGHTBRACE",
    "\\": "KEY_BACKSLASH", "`": "KEY_GRAVE",
}

_MODS = ("KEY_LEFTCTRL", "KEY_RIGHTCTRL", "KEY_LEFTSHIFT", "KEY_RIGHTSHIFT",
         "KEY_LEFTALT", "KEY_RIGHTALT", "KEY_LEFTMETA", "KEY_RIGHTMETA")
_PRETTY = {"KEY_LEFTCTRL": "Ctrl", "KEY_RIGHTCTRL": "RCtrl", "KEY_LEFTSHIFT": "Shift", "KEY_RIGHTSHIFT": "RShift",
           "KEY_LEFTALT": "Alt", "KEY_RIGHTALT": "AltGr", "KEY_LEFTMETA": "Super", "KEY_RIGHTMETA": "RSuper"}


def _ecodes():
    try:
        from evdev import ecodes
        return ecodes
    except ImportError:
        return None


def parse_shortcut(text: str) -> list[str]:
    """'ctrl+shift+t' -> ['KEY_LEFTCTRL', 'KEY_LEFTSHIFT', 'KEY_T']. Raises ValueError for unknown keys."""
    ec = _ecodes()
    keys = []
    # allow '+' as a key itself when written as 'ctrl++'
    parts = [p for p in text.replace("++", "+plus").split("+") if p.strip()]
    for raw in parts:
        tok = raw.strip()
        low = "+" if tok.lower() == "plus" else tok.lower()
        if low in KEY_ALIASES:
            name = KEY_ALIASES[low]
        elif tok.upper().startswith(("KEY_", "BTN_")):
            name = tok.upper()
        else:
            name = "KEY_" + tok.upper()
        if ec is not None and not hasattr(ec, name):
            raise ValueError(f"unknown key {tok!r}")
        keys.append(name)
    if not keys:
        raise ValueError("empty shortcut")
    return keys


_PRETTY_KEYS = {
    "KEY_VOLUMEUP": "Volume up", "KEY_VOLUMEDOWN": "Volume down", "KEY_MUTE": "Mute",
    "KEY_PLAYPAUSE": "Play/Pause", "KEY_NEXTSONG": "Next track", "KEY_PREVIOUSSONG": "Previous track",
    "KEY_STOPCD": "Stop", "KEY_SYSRQ": "Print Screen", "KEY_PAGEUP": "Page Up", "KEY_PAGEDOWN": "Page Down",
    "KEY_ESC": "Esc", "KEY_BACKSPACE": "Backspace", "KEY_CAPSLOCK": "Caps Lock",
    "KEY_LEFT": "←", "KEY_RIGHT": "→", "KEY_UP": "↑", "KEY_DOWN": "↓",
    "KEY_BRIGHTNESSUP": "Brightness up", "KEY_BRIGHTNESSDOWN": "Brightness down",
    "KEY_MINUS": "-", "KEY_EQUAL": "=", "KEY_COMMA": ",", "KEY_DOT": ".", "KEY_SLASH": "/",
}
# reverse of KEY_ALIASES for the editable text form ("ctrl+shift+m"); first alias wins
_TEXT_NAMES = {}
for _alias, _key in KEY_ALIASES.items():
    _TEXT_NAMES.setdefault(_key, _alias)


def format_keys(keys: list[str]) -> str:
    """Human label: ['KEY_LEFTCTRL', 'KEY_C'] -> 'Ctrl+C'."""
    out = []
    for k in keys:
        if k in _PRETTY:
            out.append(_PRETTY[k])
        elif k in _PRETTY_KEYS:
            out.append(_PRETTY_KEYS[k])
        else:
            n = k.removeprefix("KEY_").removeprefix("BTN_")
            out.append(n if len(n) <= 3 else n.replace("_", " ").title())
    return "+".join(out)


def shortcut_text(keys: list[str]) -> str:
    """Editable form that parse_shortcut() reads back: ['KEY_LEFTCTRL', 'KEY_M'] -> 'ctrl+m'."""
    out = []
    for k in keys:
        if k in _MODS and k in _TEXT_NAMES:   # ctrl / shift / alt / super read better than KEY_LEFTCTRL
            out.append(_TEXT_NAMES[k])
        else:
            out.append(k.removeprefix("KEY_").lower() if k.startswith("KEY_") else k)
    return "+".join(out)


def parse_macro(text: str) -> list[dict]:
    """'ctrl+c, wait 50, click left, hold shift, tap a, release shift' -> steps. Raises ValueError."""
    steps: list[dict] = []
    for raw in text.replace("\n", ",").split(","):
        tok = raw.strip()
        if not tok:
            continue
        low = tok.lower()
        word, _, rest = low.partition(" ")
        rest = rest.strip()
        if low.endswith("ms") and low[:-2].strip().isdigit():
            word, rest = "wait", low[:-2].strip()
        if word in ("wait", "delay", "sleep") and low != "sleep":   # alone, it's the Sleep key
            if not rest.removesuffix("ms").strip().isdigit():
                raise ValueError(f"'{tok}': wait needs milliseconds, e.g. 'wait 50'")
            steps.append({"op": "wait", "ms": max(1, min(10000, int(rest.removesuffix("ms").strip())))})
        elif word == "click":
            if rest not in CLICK_NAMES:
                raise ValueError(f"'{tok}': click left / right / middle / back / forward")
            steps.append({"op": "tap", "keys": [CLICK_NAMES[rest]]})
        elif word in ("hold", "press", "down") and rest:
            steps.append({"op": "down", "keys": parse_shortcut(rest)})
        elif word in ("release", "up") and rest:
            steps.append({"op": "up", "keys": parse_shortcut(rest)})
        elif word == "tap" and rest:
            steps.append({"op": "tap", "keys": parse_shortcut(rest)})
        else:
            steps.append({"op": "tap", "keys": parse_shortcut(tok)})
    if not steps:
        raise ValueError("the macro is empty")
    if len(steps) > MAX_MACRO_STEPS:
        raise ValueError(f"macros are limited to {MAX_MACRO_STEPS} steps")
    return steps


def format_macro(steps: list[dict]) -> str:
    out = []
    clicks = {v: k for k, v in CLICK_NAMES.items()}
    for st in steps:
        op = st.get("op")
        if op == "wait":
            out.append(f"wait {st.get('ms', 0)}")
            continue
        keys = st.get("keys", [])
        if op == "tap" and len(keys) == 1 and keys[0] in clicks:
            out.append(f"click {clicks[keys[0]]}")
        elif op == "tap":
            out.append(shortcut_text(keys))
        else:
            out.append(f"{'hold' if op == 'down' else 'release'} {shortcut_text(keys)}")
    return ", ".join(out)


def describe(action: dict | None) -> str:
    if not action or action.get("type") in (None, "default"):
        return "Default"
    t = action["type"]
    if t == "disabled":
        return "Disabled"
    if t == "button":
        return dict(MOUSE_BUTTONS).get(action.get("button"), action.get("button", "?"))
    if t == "keys":
        return format_keys(action.get("keys", []))
    if t == "scroll":
        return f"Scroll {action.get('direction', 'up')}"
    if t == "command":
        return f"Run: {action.get('command', '')}"
    if t == "profile":
        tgt = action.get("target", "next")
        return {"next": "Next profile", "prev": "Previous profile"}.get(tgt, f"Profile: {tgt}")
    if t == "dpi":
        tgt = str(action.get("target", "next"))
        return {"next": "DPI stage up", "prev": "DPI stage down"}.get(tgt, f"DPI stage {tgt}")
    if t == "sniper":
        pct = round(float(action.get('factor', 0.3)) * 100)
        if action.get("toggle"):
            return f"Precision mode on/off ({pct}% speed)"
        return f"Sniper ({pct}% speed while held)"
    if t == "layer":
        return "Shift layer (hold)"
    if t == "taphold":
        tap = describe(action.get("tap")) if action.get("tap") else "normal click"
        h = action.get("hold")
        hold = ("Shift layer" if h.get("type") == "layer" else describe(h)) if h else "normal hold"
        return f"Tap: {tap} · Hold: {hold}"
    if t == "gesture":
        arrows = {"up": "↑", "down": "↓", "left": "←", "right": "→", "tap": "click"}
        parts = [f"{arrows[d]} {describe(action[d])}" for d, _ in GESTURE_DIRS if action.get(d)]
        text = " · ".join(parts) or "nothing set"
        return "Gestures: " + (text if len(text) <= 90 else text[:88] + "…")
    if t == "macro":
        mode = {"repeat": " [repeat while held]", "toggle": " [toggle]"}.get(action.get("mode"), "")
        text = format_macro(action.get("steps", []))
        return "Macro: " + (text if len(text) <= 48 else text[:46] + "…") + mode
    return t


def parse_cli_action(spec: str) -> dict:
    """CLI form: default | disabled | button:BTN_MIDDLE | keys:ctrl+c | scroll:up | command:konsole |
    profile:next | dpi:next | sniper:30 | precision:30 | layer | macro:'ctrl+c, wait 50' | macro-repeat:'click left, wait 40'
    | macro-toggle:... | gesture:kde | gesture:media | gesture:'up=keys:meta+w; left=keys:ctrl+meta+left; tap=default'
    | taphold:'tap=keys:alt+left; hold=layer; ms=250'"""
    t, _, arg = spec.partition(":")
    t = t.strip().lower()
    if t in ("default", "disabled"):
        return {"type": t}
    if t == "button":
        name = arg.strip().upper()
        aliases = {"LEFT": "BTN_LEFT", "RIGHT": "BTN_RIGHT", "MIDDLE": "BTN_MIDDLE",
                   "BACK": "BTN_SIDE", "SIDE": "BTN_SIDE", "FORWARD": "BTN_EXTRA", "EXTRA": "BTN_EXTRA"}
        return {"type": "button", "button": aliases.get(name, name if name.startswith("BTN_") else "BTN_" + name)}
    if t in ("key", "keys"):
        return {"type": "keys", "keys": parse_shortcut(arg)}
    if t == "scroll":
        if arg not in ("up", "down", "left", "right"):
            raise ValueError("scroll direction must be up/down/left/right")
        return {"type": "scroll", "direction": arg}
    if t in ("command", "cmd", "run"):
        return {"type": "command", "command": arg}
    if t == "profile":
        return {"type": "profile", "target": arg or "next"}
    if t == "dpi":
        return {"type": "dpi", "target": arg or "next"}
    if t in ("sniper", "precision"):
        f = float(arg or 0.3)
        f = f / 100 if f > 1 else f
        if not 0.05 <= f <= 0.95:
            raise ValueError(f"{t} speed must be between 5% and 95% (e.g. {t}:30)")
        return {"type": "sniper", "factor": round(f, 2), **({"toggle": True} if t == "precision" else {})}
    if t == "layer":
        return {"type": "layer"}
    if t in ("taphold", "tap-hold"):
        out = {"type": "taphold"}
        for part in filter(None, (p.strip() for p in arg.split(";"))):
            k, eq, sub = part.partition("=")
            k = k.strip().lower()
            if not eq or k not in ("tap", "hold", "ms"):
                raise ValueError("taphold parts look like tap=keys:alt+left; hold=layer; ms=250")
            if k == "ms":
                ms = int(sub)
                if not 80 <= ms <= 1000:
                    raise ValueError("ms (how long counts as a hold) must be 80-1000")
                out["ms"] = ms
                continue
            a = parse_cli_action(sub.strip())
            if a["type"] in ("taphold", "gesture") or (k == "tap" and a["type"] in HOLD_ONLY):
                raise ValueError(f"the {k} half can't be {a['type']}")
            if a["type"] != "default":
                out[k] = a
        if not ({"tap", "hold"} & set(out)):
            raise ValueError("give a tap and/or hold action, e.g. taphold:'tap=keys:alt+left; hold=layer'")
        return out
    if t == "gesture":
        arg = arg.strip()
        if arg in GESTURE_PRESETS:
            return {"type": "gesture", **GESTURE_PRESETS[arg]}
        out = {"type": "gesture"}
        for part in filter(None, (p.strip() for p in arg.split(";"))):
            d, eq, sub = part.partition("=")
            d = d.strip().lower()
            if not eq or d not in dict(GESTURE_DIRS):
                raise ValueError("gesture parts look like up=keys:meta+w; down=...; left=...; right=...; tap=...")
            a = parse_cli_action(sub.strip())
            if a["type"] in ("gesture", "layer", "sniper"):
                raise ValueError(f"a gesture can't trigger {a['type']}")
            if a["type"] != "default":
                out[d] = a
        if len(out) == 1:
            raise ValueError(f"give at least one direction, or a preset: {', '.join(GESTURE_PRESETS)}")
        return out
    if t in ("macro", "macro-repeat", "macro-toggle"):
        mode = {"macro": "once", "macro-repeat": "repeat", "macro-toggle": "toggle"}[t]
        return {"type": "macro", "mode": mode, "steps": parse_macro(arg)}
    raise ValueError(f"unknown action type {t!r}")
