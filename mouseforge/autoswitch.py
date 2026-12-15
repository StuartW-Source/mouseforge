"""Automatic per-application profile switching.

KWin (KDE Plasma) runs a tiny script that calls the remap daemon over D-Bus every time a window
gets focus. The daemon matches the window against each mouse's rules and applies the profile.

Rules live in ~/.config/mouseforge/app_rules.json, per mouse model:

    {"258a:2036": {
        "enabled": true,
        "default": null,                  # when no rule matches: null = go back to the profile that was
                                          # active before a rule kicked in, "__keep__" = leave as is,
                                          # or a profile name
        "notify": true,                   # desktop notification on automatic switches
        "on_connect": "Desktop",          # profile to load when the mouse is plugged in (or at login);
                                          # null = keep whatever it had (works even with "enabled" false)
        "rules": [
            {"field": "class", "pattern": "steam_app_*", "profile": "Gaming"},
            {"field": "title", "pattern": "*Blender*",   "profile": "Precision"},
            {"field": "steam", "pattern": "252950", "name": "Rocket League", "profile": "Gaming"},
            {"field": "class", "pattern": "org.kde.dolphin", "name": "Dolphin", "profile": "Desktop"}
        ]}}

"name" is only for display: what was picked from the list in the Automation tab.
Patterns are case-insensitive shell globs. "class" matches the window class (also the
resource name), "title" matches the window title, "steam" matches a Steam game by app id ("*" = any
Steam game; see steam.py for how windows are matched to games). The first matching rule wins.
Focus on the desktop, or on nothing (e.g. right after a game closes), counts as "no rule matches".
"""

from __future__ import annotations

import fnmatch
import time

from . import paths

RULES_FILE = paths.CONFIG_DIR / "app_rules.json"
RECENT_FILE = paths.STATE_DIR / "recent_windows.json"
KWIN_SCRIPT_FILE = paths.STATE_DIR / "kwin-focus.js"
KWIN_SCRIPT_NAME = "mouseforge-focus"

DBUS_NAME = "org.mouseforge.Daemon"
DBUS_PATH = "/org/mouseforge/Daemon"
DBUS_IFACE = "org.mouseforge.Daemon"
DBUS_XML = f"""<node><interface name='{DBUS_IFACE}'>
  <method name='WindowActivated'>
    <arg type='s' name='window_class' direction='in'/>
    <arg type='s' name='resource_name' direction='in'/>
    <arg type='s' name='title' direction='in'/>
  </method>
  <method name='WindowFocused'>
    <arg type='s' name='window_class' direction='in'/>
    <arg type='s' name='resource_name' direction='in'/>
    <arg type='s' name='title' direction='in'/>
    <arg type='i' name='pid' direction='in'/>
  </method>
</interface></node>"""

KWIN_SCRIPT = f"""// Loaded by MouseForge: tells the MouseForge service which window has focus,
// and when the focused window's title changes (for title-based rules).
var current = null;
function send(w) {{
    // w is null when nothing has focus (e.g. the last window just closed): report that too,
    // so leaving a game for an empty desktop still switches back.
    if (!w) {{
        callDBus("{DBUS_NAME}", "{DBUS_PATH}", "{DBUS_IFACE}", "WindowFocused", "", "", "", 0);
        return;
    }}
    // pid lets the service tell which Steam game a window belongs to
    callDBus("{DBUS_NAME}", "{DBUS_PATH}", "{DBUS_IFACE}", "WindowFocused",
             String(w.resourceClass || ""), String(w.resourceName || ""), String(w.caption || ""),
             Number(w.pid || 0));
}}
function titleChanged() {{ send(current); }}
function report(w) {{
    if (current) {{
        try {{ current.captionChanged.disconnect(titleChanged); }} catch (e) {{}}
    }}
    current = w;
    if (w) {{
        try {{ w.captionChanged.connect(titleChanged); }} catch (e) {{}}
    }}
    send(w);
}}
workspace.windowActivated.connect(report);
report(workspace.activeWindow);
"""

LAST_ERROR = ""
KEEP = "__keep__"   # "default" value meaning: leave the profile alone when no rule matches

# Focus changes to these never trigger a switch: short-lived system popups (password prompts, file
# pickers, KRunner, logout screen). MouseForge's own window is an ordinary window: tabbing to it from a
# game leaves the game's profile like tabbing anywhere else does (it's only kept out of rule suggestions).
# The desktop/panel (plasmashell) and "no window" are NOT ignored: they count as "no rule matches".
IGNORED_CLASSES = {
    "krunner", "org.kde.krunner",
    "org.kde.polkit-kde-authentication-agent-1", "polkit-kde-authentication-agent-1", "xdg-desktop-portal-kde",
    "org.freedesktop.impl.portal.desktop.kde", "ksmserver-logout-greeter", "ksplashqml",
}
DESKTOP_CLASSES = {"", "plasmashell", "org.kde.plasmashell"}
SELF_CLASSES = {"mouseforge"}   # not suggested as an app to make rules for

RECENT_MAX = 30


# -- rules -----------------------------------------------------------------------

def default_config() -> dict:
    return {"enabled": False, "default": None, "notify": True, "on_connect": None, "rules": []}


def load_all() -> dict:
    return paths.read_json(RULES_FILE, {}) or {}


def load(device_id: str) -> dict:
    cfg = default_config()
    cfg.update(load_all().get(device_id, {}))
    return cfg


def save(device_id: str, cfg: dict) -> None:
    data = load_all()
    data[device_id] = cfg
    paths.write_json(RULES_FILE, data)


def any_enabled() -> bool:
    return any(c.get("enabled") and (c.get("rules") or c.get("default")) for c in load_all().values())


def is_ignored(window_class: str, resource_name: str = "") -> bool:
    key = (window_class or resource_name).lower()
    return bool(key) and key in IGNORED_CLASSES


def match_rule(rule: dict, window_class: str, resource_name: str, title: str, appid: str = "") -> bool:
    pat = (rule.get("pattern") or "").strip().lower()
    if not pat:
        return False
    field = rule.get("field", "class")
    if field == "steam":
        from . import steam
        return steam.match(rule, appid)
    if field == "title":
        return fnmatch.fnmatchcase(title.lower(), pat)
    return fnmatch.fnmatchcase(window_class.lower(), pat) or fnmatch.fnmatchcase(resource_name.lower(), pat)


def matching_profile(cfg: dict, window_class: str, resource_name: str, title: str, appid: str = "") -> str | None:
    """Profile of the first rule matching this window, or None if no rule matches."""
    if (window_class or resource_name).lower() in DESKTOP_CLASSES:
        return None
    for rule in cfg.get("rules", []):
        if rule.get("profile") and match_rule(rule, window_class, resource_name, title, appid):
            return rule["profile"]
    return None


# -- recently focused windows (suggestions for the rule editor) -------------------

def record_recent(window_class: str, resource_name: str, title: str, appid: str = "",
                  app: str = "") -> None:
    """app: the .desktop id of the window's app, if known (see apps.py)."""
    key = (window_class or resource_name).lower()
    if is_ignored(window_class, resource_name) or key in DESKTOP_CLASSES or key in SELF_CLASSES:
        return
    recent = paths.read_json(RECENT_FILE, []) or []
    if recent and recent[0].get("class") == window_class and recent[0].get("title") == title:
        return
    old = next((r for r in recent if r.get("class") == window_class), {})
    appid = appid or old.get("steam", "")   # a later sighting without a pid is still the same game
    app = app or old.get("app", "")
    recent = [r for r in recent if r.get("class") != window_class]
    entry = {"class": window_class, "name": resource_name, "title": title, "time": int(time.time())}
    if appid:
        entry["steam"] = appid
    if app:
        entry["app"] = app
    recent.insert(0, entry)
    paths.write_json(RECENT_FILE, recent[:RECENT_MAX])


def recent_windows() -> list[dict]:
    return paths.read_json(RECENT_FILE, []) or []


# -- KWin script management --------------------------------------------------------

def _kwin_call(method: str, args=None, reply="(b)"):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    res = bus.call_sync("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", method, args,
                        GLib.VariantType(reply) if reply else None, Gio.DBusCallFlags.NONE, 3000, None)
    return res.unpack() if res is not None else None


def _v(sig, val):
    from gi.repository import GLib
    return GLib.Variant(sig, val)


def kwin_script_loaded() -> bool:
    try:
        return bool(_kwin_call("isScriptLoaded", _v("(s)", (KWIN_SCRIPT_NAME,)))[0])
    except Exception:
        return False


def ensure_kwin_script() -> bool:
    """Load the focus-reporting script into KWin if it isn't already. Returns True if it's running."""
    try:
        current = KWIN_SCRIPT_FILE.read_text() if KWIN_SCRIPT_FILE.exists() else None
        if current != KWIN_SCRIPT:
            KWIN_SCRIPT_FILE.parent.mkdir(parents=True, exist_ok=True)
            KWIN_SCRIPT_FILE.write_text(KWIN_SCRIPT)
            if kwin_script_loaded():  # outdated version loaded: replace it
                unload_kwin_script()
        if kwin_script_loaded():
            return True
        # After an unload (e.g. the service restarting) KWin frees the name asynchronously and
        # rejects a reload for a moment, so retry briefly.
        for _ in range(10):
            script_id = _kwin_call("loadScript", _v("(ss)", (str(KWIN_SCRIPT_FILE), KWIN_SCRIPT_NAME)), "(i)")[0]
            if script_id >= 0:
                break
            time.sleep(0.15)
        _kwin_call("start", None, None)
        return script_id >= 0   # KWin starts it asynchronously, so isScriptLoaded may lag behind
    except Exception as e:
        import logging
        logging.getLogger("mouseforge.autoswitch").debug("KWin script load failed: %r", e)
        global LAST_ERROR
        LAST_ERROR = repr(e)
        return False


def unload_kwin_script() -> None:
    try:
        _kwin_call("unloadScript", _v("(s)", (KWIN_SCRIPT_NAME,)))
    except Exception:
        pass
