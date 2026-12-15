"""Apps to make automation rules for: what's installed (.desktop files), what's running now, ready-made
presets, and whether an app's window turned out to have another name than its rule expects.

Running apps are recognised by their systemd scope, which KDE, GNOME and Flatpak name after the app's
.desktop file ("app-org.kde.dolphin@….service"), or else by program name. Neither needs the desktop's help.
"""

from __future__ import annotations

import locale
import os
import re
import shlex
import time
from dataclasses import dataclass
from pathlib import Path

from . import autoswitch

# Programs that run other programs: their name doesn't say which app it is.
RUNNERS = {"python", "python3", "sh", "bash", "flatpak", "snap", "steam", "java", "electron", "wine", "perl", "node"}


@dataclass(frozen=True)
class App:
    id: str          # .desktop file id, e.g. "org.kde.dolphin"
    name: str
    icon: str = ""
    wmclass: str = ""
    program: str = ""
    args: bool = False   # started with fixed arguments (e.g. a web app: "chromium --app-id=…")


@dataclass(frozen=True)
class Preset:
    label: str
    help: str
    icon: str
    rule: dict


PRESETS = [
    Preset("Any Steam game", "Every game started from Steam, native or Proton", "steam",
           {"field": "steam", "pattern": "*", "name": "Any Steam game"}),
    Preset("Any Proton game", "steam_app_* – also from Heroic or Lutris",
           "applications-games", {"field": "class", "pattern": "steam_app_*", "name": "Any Proton game"}),
    Preset("Any Windows program", "*.exe – programs run with Wine", "wine",
           {"field": "class", "pattern": "*.exe", "name": "Any Windows program"}),
    Preset("Window title contains…", "Type a word between the stars, e.g. *YouTube*", "edit-find",
           {"field": "title", "pattern": "**"}),
]


# -- installed apps ----------------------------------------------------------------------------

def app_dirs() -> list[Path]:
    """Folders with .desktop files, most important first."""
    data = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")]
    data += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    data += [str(Path.home() / ".local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share",
             "/var/lib/snapd/desktop"]
    return [Path(d) / "applications" for d in dict.fromkeys(x.rstrip("/") for x in data if x)]


def _entry(path: Path) -> dict:
    """The [Desktop Entry] section as a dict."""
    out: dict = {}
    inside = False
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if line.startswith("["):
            if inside:
                break
            inside = line == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _command(exec_: str) -> tuple[str, bool]:
    """(program name, has fixed arguments) of an Exec line."""
    try:
        words = shlex.split(exec_)
    except ValueError:
        words = exec_.split()
    if words and os.path.basename(words[0]) == "env":
        words = words[1:]
        while words and ("=" in words[0] or words[0].startswith("-")):
            words = words[1:]
    if not words:
        return "", False
    return os.path.basename(words[0]), any(not w.startswith(("%", "@@")) for w in words[1:])


def _local_name(e: dict) -> str:
    lang = (locale.getlocale()[0] or "")
    return e.get(f"Name[{lang}]") or e.get(f"Name[{lang.split('_')[0]}]") or e.get("Name", "")


_cache: tuple[float, list] | None = None


def installed(dirs=None) -> list[App]:
    """Apps in the application menu, sorted by name."""
    global _cache
    if dirs is None and _cache and time.monotonic() - _cache[0] < 30:
        return _cache[1]
    found: dict[str, App | None] = {}   # None: hidden, which also hides the same id in later folders
    for d in dirs or app_dirs():
        for path in sorted(d.rglob("*.desktop")):
            id_ = str(path.relative_to(d)).removesuffix(".desktop").replace("/", "-")
            if id_ in found:
                continue
            try:
                e = _entry(path)
            except OSError:
                continue
            found[id_] = None
            program, args = _command(e.get("Exec", ""))
            name = _local_name(e)
            if (e.get("Type") != "Application" or not name or not program or program == "mouseforge"
                    or "true" in (e.get("NoDisplay", "").lower(), e.get("Hidden", "").lower(),
                                  e.get("Terminal", "").lower())
                    or "steam://rungameid/" in e.get("Exec", "")):   # games come from the Steam library
                continue
            found[id_] = App(id_, name, e.get("Icon", ""), e.get("StartupWMClass", ""), program, args)
    out = sorted((a for a in found.values() if a), key=lambda a: a.name.lower())
    if dirs is None:
        _cache = (time.monotonic(), out)
    return out


# -- running apps --------------------------------------------------------------------------------

def app_id_from_cgroup(text: str) -> str:
    """The .desktop id in a systemd unit name: app[-<launcher>]-<id>-<number>.scope or
    app[-<launcher>]-<id>@<number>.service, where dashes inside the id are written \\x2d."""
    for part in reversed(text.strip().split("/")):
        m = re.fullmatch(r"app-(.+?)(?:-\d+\.scope|(?:@[^@]*)?\.service)", part)
        if m:
            return re.sub(r"\\x([0-9a-f]{2})", lambda x: chr(int(x.group(1), 16)), m.group(1).split("-")[-1])
    return ""


def app_id_of(pid: int, proc: Path = Path("/proc")) -> str:
    try:
        return app_id_from_cgroup((proc / str(pid) / "cgroup").read_text(errors="replace")) if pid > 1 else ""
    except OSError:
        return ""


def running(apps: list[App], proc: Path = Path("/proc")) -> list[App]:
    """Those of `apps` with a process of ours running."""
    ids, programs = set(), set()
    for d in proc.glob("[0-9]*"):
        try:
            if d.stat().st_uid != os.getuid():
                continue
            argv = (d / "cmdline").read_bytes().decode(errors="replace").split("\0")
        except OSError:
            continue
        if not argv[0]:
            continue
        ids.add(app_id_of(int(d.name), proc))
        name = os.path.basename(argv[0])
        programs.add(os.path.basename(argv[1]) if name in RUNNERS and len(argv) > 1 else name)
    shared: dict[str, int] = {}
    for a in apps:
        shared[a.program] = shared.get(a.program, 0) + 1
    return [a for a in apps if a.id in ids or (a.program in programs and a.program not in RUNNERS
                                               and (not a.args or shared[a.program] == 1))]


# -- which window belongs to which app -------------------------------------------------------------

def app_of(window: dict, apps: list[App]) -> App | None:
    """The app of a recent-windows entry: as noted by the service, else by similar names."""
    if window.get("app"):
        return next((a for a in apps if a.id == window["app"]), None)
    names = {window.get("class", "").lower(), window.get("name", "").lower()} - {""}
    return next((a for a in apps if not names.isdisjoint({a.id.lower(), a.wmclass.lower()})), None)


def window_name(window: dict) -> str:
    return window.get("class") or window.get("name") or ""


def pattern_for(app: App, recent: list[dict]) -> str:
    """What to match for this app: its window's name as last seen, else what its .desktop file says."""
    seen = next((window_name(w) for w in recent if app_of(w, [app])), "")
    return seen or app.wmclass or app.id


def correction(rule: dict, recent: list[dict], apps: list[App]) -> str:
    """The window name a picked app really has, if it was seen and the rule doesn't match it; else ""."""
    if rule.get("field", "class") != "class" or not rule.get("name") or not rule.get("pattern"):
        return ""
    ids = {a.id for a in apps if a.name == rule["name"]}
    seen = [w for w in recent if w.get("app") in ids]
    if any(autoswitch.match_rule(rule, w.get("class", ""), w.get("name", ""), w.get("title", "")) for w in seen):
        return ""
    return window_name(seen[0]) if seen else ""
