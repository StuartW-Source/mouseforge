"""Steam games: the installed library (for picking games by name) and which game a window belongs to.

A window is matched to a Steam game by:
  1. its class: Proton/Wine games run as "steam_app_<appid>";
  2. its process: Steam starts every game (native or Proton) with SteamAppId / SteamGameId in the
     environment, which /proc/<pid>/environ shows (our own user's processes only).

Rules use {"field": "steam", "pattern": "<appid>" or "*", "name": "<game name>"}; "*" is any game.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

HOME = Path.home()
STEAM_ROOTS = [
    HOME / ".local/share/Steam",
    HOME / ".steam/steam",
    HOME / ".steam/root",
    HOME / ".var/app/com.valvesoftware.Steam/.local/share/Steam",   # Flatpak
    HOME / "snap/steam/common/.local/share/Steam",
]
APP_CLASS = re.compile(r"^steam_app_(\d+)$", re.I)
# Runtimes and redistributables Steam installs alongside games: never offered as games.
NOT_GAMES = re.compile(r"^(proton\b|steam linux runtime|steamworks common|steamvr\b|proton easyanticheat|"
                       r"proton battleye|battleye service|steam audio)", re.I)
NOT_GAME_IDS = {"228980", "1070560", "1391110", "1628350", "1493710", "2180100", "961940", "1826330", "250820"}


# -- VDF (Valve's KeyValues text format) ----------------------------------------------------

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])|//[^\n]*')


def parse_vdf(text: str) -> dict:
    """Minimal KeyValues parser: quoted keys/values and nested braces."""
    root: dict = {}
    stack = [root]
    key = None
    for m in _TOKEN.finditer(text):
        s, brace = m.group(1), m.group(2)
        if brace == "{":
            child: dict = {}
            if key is not None:
                stack[-1][key] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif s is not None:
            s = s.replace('\\"', '"').replace("\\\\", "\\")
            if key is None:
                key = s
            else:
                stack[-1][key] = s
                key = None
    return root


# -- library ---------------------------------------------------------------------------------

def library_dirs(roots=None) -> list[Path]:
    """Every steamapps folder of every Steam install, extra library drives included."""
    seen: dict[str, Path] = {}
    for root in roots or STEAM_ROOTS:
        sa = root / "steamapps"
        if not sa.is_dir():
            continue
        cands = [sa]
        try:
            lf = parse_vdf((sa / "libraryfolders.vdf").read_text(errors="replace"))
            for entry in (lf.get("libraryfolders") or {}).values():
                if isinstance(entry, dict) and entry.get("path"):
                    cands.append(Path(entry["path"]) / "steamapps")
        except OSError:
            pass
        for c in cands:
            try:
                real = str(c.resolve())
            except OSError:
                continue
            if c.is_dir() and real not in seen:
                seen[real] = c
    return list(seen.values())


_cache: tuple[float, list] | None = None


def installed_games(roots=None, use_cache=True) -> list[dict]:
    """[{"appid": "570", "name": "Dota 2", "installdir": "dota 2 beta"}], sorted by name."""
    global _cache
    if use_cache and roots is None and _cache and time.monotonic() - _cache[0] < 30:
        return _cache[1]
    games: dict[str, dict] = {}
    for sa in library_dirs(roots):
        for acf in sa.glob("appmanifest_*.acf"):
            try:
                st = parse_vdf(acf.read_text(errors="replace")).get("AppState") or {}
            except OSError:
                continue
            appid, name = str(st.get("appid", "")), st.get("name", "")
            if not appid or not name or appid in NOT_GAME_IDS or NOT_GAMES.match(name):
                continue
            games[appid] = {"appid": appid, "name": name, "installdir": st.get("installdir", "")}
    out = sorted(games.values(), key=lambda g: g["name"].lower())
    if roots is None:
        _cache = (time.monotonic(), out)
    return out


def game_name(appid: str, roots=None) -> str:
    for g in installed_games(roots):
        if g["appid"] == str(appid):
            return g["name"]
    return f"Steam app {appid}"


# -- which game is this window? ----------------------------------------------------------------

def _environ_appid(pid: int, proc: Path = Path("/proc")) -> str:
    try:
        env = (proc / str(pid) / "environ").read_bytes()
    except OSError:
        return ""
    found = {}
    for item in env.split(b"\0"):
        k, _, v = item.partition(b"=")
        if k in (b"SteamAppId", b"SteamGameId", b"STEAM_COMPAT_APP_ID"):
            found[k] = v.decode(errors="replace")
    for k in (b"SteamAppId", b"STEAM_COMPAT_APP_ID", b"SteamGameId"):
        v = found.get(k, "")
        if v.isdigit() and v != "0" and len(v) < 12:   # huge SteamGameIds are non-Steam shortcuts
            return v
    return ""


def appid_for(window_class: str, resource_name: str = "", pid: int = 0, proc: Path = Path("/proc")) -> str:
    """The Steam app id of a window, or "" if it isn't a Steam game."""
    for s in (window_class, resource_name):
        m = APP_CLASS.match(s or "")
        if m and m.group(1) != "0":
            return m.group(1)
    if pid and pid > 1 and pid != os.getpid():
        return _environ_appid(pid, proc)
    return ""


def find(query: str, roots=None) -> tuple[str, str]:
    """A game from what the user typed: "*" / "any", an app id, or (part of) a name.
    Returns (appid or "*", name). Raises ValueError if it's unknown or ambiguous."""
    q = (query or "").strip()
    if q.lower() in ("*", "any", "all"):
        return "*", "Any Steam game"
    if q.isdigit():
        return q, game_name(q, roots)
    games = installed_games(roots)
    exact = [g for g in games if g["name"].lower() == q.lower()]
    hits = exact or [g for g in games if q.lower() in g["name"].lower()]
    if len(hits) == 1:
        return hits[0]["appid"], hits[0]["name"]
    if not hits:
        raise ValueError(f"no installed Steam game matches {q!r} (see `mouseforge rules games`, or give its app id)")
    raise ValueError(f"{q!r} matches {len(hits)} games: " + ", ".join(g["name"] for g in hits[:6]))


def match(rule: dict, appid: str) -> bool:
    if not appid:
        return False
    pat = str(rule.get("pattern") or "").strip()
    return pat == "*" or pat == appid


def rule_label(rule: dict) -> str:
    pat = str(rule.get("pattern") or "")
    if pat == "*":
        return "Any Steam game"
    return rule.get("name") or game_name(pat)
