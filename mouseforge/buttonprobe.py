"""Find out what a physical button sends.

Mice with many buttons (MMO side panels, some ergonomic and trackball mice) often send their extra
buttons as keyboard keys from a second "keyboard" interface, or as numbered buttons with no name. The
kernel can't tell us which physical button is which, so the user presses it and we listen on every
event node the mouse has (plus the remap twin, which carries events from nodes the service grabbed).
"""

from __future__ import annotations

import select
import time

from . import devices

EV_KEY = 0x01
BTN_LEFT = 0x110
TWIN_PREFIX = "MouseForge: "


def sources(mouse) -> list[str]:
    paths = [e.path for e in mouse.events]
    twin = TWIN_PREFIX + mouse.name
    for ev in sorted(devices.SYS_INPUT.glob("event*")):
        try:
            if (ev / "device" / "name").read_text().strip() == twin:
                paths.append(f"/dev/input/{ev.name}")
        except OSError:
            continue
    return paths


class Listener:
    """Non-blocking reader over a mouse's event nodes. Call poll() whenever its fds are readable."""

    def __init__(self, mouse, ignore: set[int] | None = None):
        import evdev
        self.ignore = {BTN_LEFT} if ignore is None else ignore
        self.devs = []
        for p in sources(mouse):
            try:
                self.devs.append(evdev.InputDevice(p))
            except OSError:
                continue

    def fds(self) -> list[int]:
        return [d.fd for d in self.devs]

    def poll(self) -> list[str]:
        """Names of buttons/keys pressed since the last call."""
        out = []
        for d in self.devs:
            try:
                for ev in d.read():
                    if ev.type == EV_KEY and ev.value == 1 and ev.code not in self.ignore:
                        name = devices.code_name(ev.code)
                        if name not in out:
                            out.append(name)
            except (BlockingIOError, OSError):
                continue
        return out

    def close(self):
        for d in self.devs:
            try:
                d.close()
            except OSError:
                pass
        self.devs = []


def watch(mouse, seconds: float = 0, on_press=print):
    """Report every press until `seconds` pass (0 = forever). Used by `mouseforge debug buttons`."""
    lst = Listener(mouse, ignore=set())
    if not lst.devs:
        raise OSError("can't open the mouse's input devices (is your user allowed to read /dev/input?)")
    end = time.monotonic() + seconds if seconds else None
    try:
        while end is None or time.monotonic() < end:
            timeout = 0.5 if end is None else max(0.0, min(0.5, end - time.monotonic()))
            ready, _, _ = select.select(lst.fds(), [], [], timeout)
            if ready:
                for name in lst.poll():
                    on_press(name)
    finally:
        lst.close()

