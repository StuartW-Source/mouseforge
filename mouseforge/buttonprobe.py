"""Find out what a physical button sends.

Mice with many buttons (MMO side panels, some ergonomic and trackball mice) often send their extra
buttons as keyboard keys from a second "keyboard" interface, or as numbered buttons with no name. The
kernel can't tell us which physical button is which, so the user presses it and we listen on every
event node the mouse has (plus the remap twin, which carries events from nodes the service grabbed).
"""

from __future__ import annotations

import ctypes
import errno
import fcntl
import select
import struct
import time

from . import devices

EV_KEY, EV_REL = 0x01, 0x02
REL_HWHEEL, REL_WHEEL = 0x06, 0x08
BTN_LEFT = 0x110
EVIOCSMASK = 0x40104593   # _IOW('E', 0x93, struct input_mask {u32 type; u32 codes_size; u64 codes_ptr})
TWIN_PREFIX = "MouseForge: "


def _skip_motion(fd: int) -> None:
    """Ask the kernel for wheel steps only, no movement: a fast mouse would wake us 8000 times a second."""
    bits = (ctypes.c_ubyte * 8)()   # the kernel wants whole longs
    for code in (REL_HWHEEL, REL_WHEEL):
        bits[code // 8] |= 1 << code % 8
    try:
        fcntl.ioctl(fd, EVIOCSMASK, struct.pack("IIQ", EV_REL, len(bits), ctypes.addressof(bits)))
    except OSError:
        pass   # just less efficient


def twins(mouse) -> list[str]:
    """The remap service's virtual copy of this mouse, if it's running one."""
    paths = []
    twin = TWIN_PREFIX + mouse.name
    for ev in sorted(devices.SYS_INPUT.glob("event*")):
        try:
            if (ev / "device" / "name").read_text().strip() == twin:
                paths.append(f"/dev/input/{ev.name}")
        except OSError:
            continue
    return paths


def sources(mouse) -> list[str]:
    return [e.path for e in mouse.events] + twins(mouse)


class Listener:
    """Non-blocking reader over a mouse's event nodes. Call poll() whenever its fds are readable."""

    def __init__(self, mouse, ignore: set[int] | None = None):
        import evdev
        self.ignore = {BTN_LEFT} if ignore is None else ignore
        self.devs = []
        self.lost = False       # a device went away: reading on is pointless
        self.twins = set(twins(mouse))
        for p in sources(mouse):
            try:
                d = evdev.InputDevice(p)
            except OSError:
                continue
            _skip_motion(d.fd)
            self.devs.append(d)

    def fds(self) -> list[int]:
        return [d.fd for d in self.devs]

    def read(self) -> list[tuple[str, bool]]:
        """(name, seen on the remap service's virtual mouse) of what was pressed or scrolled since last time."""
        out = []
        for d in self.devs:
            try:
                for ev in d.read():
                    if ev.type == EV_KEY and ev.value == 1 and ev.code not in self.ignore:
                        name = devices.code_name(ev.code)
                    elif ev.type == EV_REL and ev.code == REL_WHEEL and ev.value:
                        name = "WHEEL_UP" if ev.value > 0 else "WHEEL_DOWN"
                    elif ev.type == EV_REL and ev.code == REL_HWHEEL and ev.value:
                        name = "WHEEL_RIGHT" if ev.value > 0 else "WHEEL_LEFT"
                    else:
                        continue
                    if (name, d.path in self.twins) not in out:
                        out.append((name, d.path in self.twins))
            except BlockingIOError:
                continue
            except OSError as e:
                self.lost |= e.errno == errno.ENODEV
        return out

    def poll(self) -> list[str]:
        """Names of buttons/keys (not the wheel) pressed since the last call."""
        return list(dict.fromkeys(n for n, _twin in self.read() if not n.startswith("WHEEL_")))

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

