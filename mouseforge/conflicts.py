"""Other input remappers that take exclusive control of a mouse (xremap, input-remapper, keyd...).

When another program has grabbed a mouse (EVIOCGRAB), nobody else can read it: its events only
reappear on that program's virtual device. MouseForge needs to know, both to explain why its own
remapping can't start and to measure the mouse through the other program's output instead.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import devices

# substring of the remapper's process command line / virtual device name -> friendly name
KNOWN = [
    ("xremap", "xremap"),
    ("input-remapper", "input-remapper"),
    ("keyd", "keyd"),
    ("kmonad", "KMonad"),
    ("kanata", "kanata"),
    ("evsieve", "evsieve"),
    ("udevmon", "interception-tools"),
    ("logiops", "logiops"),
    ("logid", "logiops"),
    ("makima", "makima"),
    ("solaar", "Solaar"),
]


def is_grabbed(path: str) -> bool:
    """True if another program holds an exclusive grab on this event node.

    Checked by attempting a grab and releasing it immediately (well under a millisecond)."""
    try:
        import evdev
        d = evdev.InputDevice(path)
    except (ImportError, OSError):
        return False
    try:
        d.grab()
    except OSError:
        return True
    else:
        try:
            d.ungrab()
        except OSError:
            pass
        return False
    finally:
        d.close()


def running_remappers() -> list[tuple[int, str, str]]:
    """[(pid, friendly name, command line)] of known remappers that are running."""
    out = []
    me = os.getpid()
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == me:
            continue
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        except OSError:
            continue
        if not cmd or "mouseforge" in cmd:
            continue
        exe = cmd.split()[0].rsplit("/", 1)[-1]
        for key, name in KNOWN:
            if key in exe:
                out.append((int(p.name), name, cmd))
                break
    return out


def grabber_of(mouse) -> str | None:
    """Best guess at which program has grabbed this mouse (None if nothing has)."""
    nodes = [e.path for e in mouse.events if e.is_pointer]
    if not any(is_grabbed(n) for n in nodes):
        return None
    procs = running_remappers()
    for pid, name, cmd in procs:   # prefer one whose command line names this mouse
        if mouse.name in cmd:
            return f"{name} (pid {pid})"
    if len(procs) == 1:
        return f"{procs[0][1]} (pid {procs[0][0]})"
    return "another program"


def remapper_outputs() -> list[tuple[str, str]]:
    """Virtual pointer devices created by other remappers: [(event path, device name)]."""
    out = []
    for ev in sorted(devices.SYS_INPUT.glob("event*")):
        dev = ev / "device"
        if "/devices/virtual/" not in str(dev.resolve()):
            continue
        try:
            name = (dev / "name").read_text().strip()
            rels = devices._bitmask((dev / "capabilities" / "rel").read_text())
        except OSError:
            continue
        if name.startswith("MouseForge: ") or devices.REL_X not in rels:
            continue
        low = name.lower()
        if any(key in low for key, _n in KNOWN):
            out.append((f"/dev/input/{ev.name}", name))
    return out
