"""Focused-window watchers for per-app profile switching, one per desktop.

Each source calls on_focus(window_class, resource_name, title, pid) whenever focus (or, where the
desktop reports it, the focused window's title) changes; ("", "", "", 0) means nothing is focused.
pid is 0 where the desktop doesn't say; it's only used to recognise native Steam games.

    KDE Plasma  -> small KWin script calling our D-Bus service (see autoswitch.py)
    Hyprland    -> the compositor's event socket (activewindow events)
    Sway / i3   -> `swaymsg -t subscribe` window events (focus + title)
    X11         -> `xprop -spy` on _NET_ACTIVE_WINDOW (XFCE, MATE, Cinnamon/X11, i3, Openbox...)
    GNOME Wayland has no API for this without a Shell extension, so it's unsupported.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading

from . import autoswitch

log = logging.getLogger("mouseforge.focus")


def session_kind() -> str:
    from .backends.desktop import _desktop
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if os.environ.get("SWAYSOCK"):
        return "sway"
    d = _desktop()
    if d == "kde":
        return "kde"
    if os.environ.get("XDG_SESSION_TYPE") == "x11" or (os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY")):
        return "x11"
    if d in ("gnome", "cinnamon"):
        return "gnome-wayland"
    return "unknown"


def support() -> tuple[bool, str]:
    """(available, human explanation) for the current session."""
    kind = session_kind()
    if kind == "kde":
        return True, "KDE Plasma (KWin script)"
    if kind == "hyprland":
        return True, "Hyprland (event socket)"
    if kind == "sway":
        return (True, "Sway (swaymsg)") if shutil.which("swaymsg") else (False, "swaymsg not found")
    if kind == "x11":
        return (True, "X11 (xprop)") if shutil.which("xprop") else (False, "Install xprop (x11-utils / xorg-xprop)")
    if kind == "gnome-wayland":
        return False, "GNOME on Wayland doesn't let apps see the focused window without a Shell extension"
    return False, "This desktop isn't supported for per-app switching yet"


class Source:
    def __init__(self, on_focus):
        self.on_focus = on_focus
        self.stopped = threading.Event()

    def start(self) -> bool:
        return False

    def stop(self):
        self.stopped.set()

    def alive(self) -> bool:
        return not self.stopped.is_set()


class KWinSource(Source):
    """The D-Bus listener lives in the daemon; this only loads/unloads the KWin script."""

    def start(self):
        import time
        self.started = time.monotonic()
        return autoswitch.ensure_kwin_script()

    def alive(self):
        import time
        # KWin starts scripts asynchronously: give it a moment before deciding it died
        return time.monotonic() - getattr(self, "started", 0) < 5 or autoswitch.kwin_script_loaded()

    def stop(self):
        super().stop()
        autoswitch.unload_kwin_script()


class _ThreadSource(Source):
    def start(self):
        self.thread = threading.Thread(target=self._loop, daemon=True, name=type(self).__name__)
        self.thread.start()
        return True

    def alive(self):
        return not self.stopped.is_set() and self.thread.is_alive()

    def _loop(self):
        while not self.stopped.is_set():
            try:
                self.run_once()
            except Exception as e:
                log.warning("%s: %s", type(self).__name__, e)
            self.stopped.wait(3)   # reconnect after a compositor restart

    def run_once(self):
        raise NotImplementedError


class HyprlandSource(_ThreadSource):
    def _socket_path(self) -> str | None:
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        for base in (os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr"), "/tmp/hypr"):
            p = os.path.join(base, sig, ".socket2.sock")
            if os.path.exists(p):
                return p
        return None

    def run_once(self):
        path = self._socket_path()
        if not path:
            raise RuntimeError("Hyprland event socket not found")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(path)
            s.settimeout(1.0)
            buf = b""
            while not self.stopped.is_set():
                try:
                    chunk = s.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self.handle(line.decode("utf-8", "replace"))

    def handle(self, line: str):
        if line.startswith("activewindow>>"):
            cls, _, title = line[len("activewindow>>"):].partition(",")
            self.on_focus(cls, cls, title, self._pid() if cls else 0)

    @staticmethod
    def _pid() -> int:
        if not shutil.which("hyprctl"):
            return 0
        try:
            out = subprocess.run(["hyprctl", "-j", "activewindow"], capture_output=True, text=True, timeout=1).stdout
            return int(json.loads(out or "{}").get("pid") or 0)
        except (OSError, ValueError, subprocess.SubprocessError):
            return 0


class SwaySource(_ThreadSource):
    def run_once(self):
        self.proc = subprocess.Popen(["swaymsg", "-m", "-r", "-t", "subscribe", '["window"]'],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            for line in self.proc.stdout:
                if self.stopped.is_set():
                    break
                self.handle(line)
        finally:
            self.proc.terminate()

    def handle(self, line: str):
        try:
            ev = json.loads(line)
        except ValueError:
            return
        c = ev.get("container") or {}
        if ev.get("change") not in ("focus", "title") or not c.get("focused"):
            return
        cls = c.get("app_id") or (c.get("window_properties") or {}).get("class") or ""
        inst = (c.get("window_properties") or {}).get("instance") or cls
        self.on_focus(cls, inst, c.get("name") or "", int(c.get("pid") or 0))

    def stop(self):
        super().stop()
        p = getattr(self, "proc", None)
        if p:
            p.terminate()


class X11Source(_ThreadSource):
    ACTIVE = re.compile(r"window id # (0x[0-9a-fA-F]+)")

    def run_once(self):
        self.proc = subprocess.Popen(["xprop", "-root", "-spy", "_NET_ACTIVE_WINDOW"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        last = None
        try:
            for line in self.proc.stdout:
                if self.stopped.is_set():
                    break
                m = self.ACTIVE.search(line)
                wid = m.group(1) if m else "0x0"
                if wid == last:
                    continue
                last = wid
                if int(wid, 16) == 0:
                    self.on_focus("", "", "", 0)
                else:
                    self.on_focus(*self.window_info(wid))
        finally:
            self.proc.terminate()

    @staticmethod
    def window_info(wid: str) -> tuple[str, str, str, int]:
        out = subprocess.run(["xprop", "-id", wid, "WM_CLASS", "_NET_WM_NAME", "_NET_WM_PID"], capture_output=True,
                             text=True, timeout=2).stdout
        cls = inst = title = ""
        m = re.search(r"_NET_WM_PID\([^)]*\) = (\d+)", out)
        pid = int(m.group(1)) if m else 0
        m = re.search(r'WM_CLASS\([^)]*\) = "([^"]*)", "([^"]*)"', out)
        if m:
            inst, cls = m.group(1), m.group(2)
        m = re.search(r'_NET_WM_NAME\([^)]*\) = "(.*)"', out)
        if m:
            title = m.group(1)
        return cls, inst, title, pid

    def stop(self):
        super().stop()
        p = getattr(self, "proc", None)
        if p:
            p.terminate()


def make_source(on_focus) -> Source | None:
    ok, _why = support()
    if not ok:
        return None
    return {"kde": KWinSource, "hyprland": HyprlandSource, "sway": SwaySource,
            "x11": X11Source}[session_kind()](on_focus)
