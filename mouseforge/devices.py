"""Mouse auto-detection from sysfs.

One physical mouse usually shows up as several evdev nodes (pointer,
consumer-control, keyboard...) and several hidraw nodes. We group them by
their parent USB device (or by uniq/name for Bluetooth) so the rest of the
app deals with one `Mouse` object per physical device.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SYS_INPUT = Path("/sys/class/input")
SYS_HIDRAW = Path("/sys/class/hidraw")

EV_KEY, EV_REL = 0x01, 0x02
REL_X, REL_WHEEL, REL_HWHEEL = 0x00, 0x08, 0x06
BTN_LEFT = 0x110
BTN_GAMEPAD, ABS_X, ABS_Y = 0x130, 0x00, 0x01

BUTTON_NAMES = {
    0x110: ("BTN_LEFT", "Left button"),
    0x111: ("BTN_RIGHT", "Right button"),
    0x112: ("BTN_MIDDLE", "Middle (wheel click)"),
    0x113: ("BTN_SIDE", "Side button (back)"),
    0x114: ("BTN_EXTRA", "Side button (forward)"),
    0x115: ("BTN_FORWARD", "Forward"),
    0x116: ("BTN_BACK", "Back"),
    0x117: ("BTN_TASK", "Task"),
}
# Every button code a mouse can send. The kernel numbers a mouse's HID buttons from BTN_LEFT (0x110): buttons
# 9-16 land on 0x118-0x11f, which have no names. Some mice report extra buttons in the BTN_MISC range
# (BTN_0..), and very large button counts spill into BTN_TRIGGER_HAPPY.
MOUSE_BUTTON_RANGES = ((0x100, 0x10F), (0x110, 0x11F), (0x2C0, 0x2E7))


def is_mouse_button(code: int) -> bool:
    return any(lo <= code <= hi for lo, hi in MOUSE_BUTTON_RANGES)


def _ecodes():
    try:
        from evdev import ecodes
        return ecodes
    except Exception:
        return None


def code_name(code: int) -> str:
    """Stable name for an input code, used as the key in profiles ("BTN_SIDE", "KEY_1", "BTN_0x118")."""
    if code in BUTTON_NAMES:
        return BUTTON_NAMES[code][0]
    if 0x118 <= code <= 0x11F:
        return f"BTN_{code:#x}"
    ec = _ecodes()
    if ec:
        n = ec.BTN.get(code) or ec.KEY.get(code)
        if isinstance(n, (list, tuple)):
            n = n[0]
        if n:
            return n
    return f"CODE_{code}"


def code_of(name: str) -> int | None:
    """Inverse of code_name (None for wheel inputs and unknown names)."""
    for code, (n, _l) in BUTTON_NAMES.items():
        if n == name:
            return code
    if name.startswith("BTN_0x"):
        return int(name[4:], 16)
    if name.startswith("CODE_") and name[5:].isdigit():
        return int(name[5:])
    ec = _ecodes()
    if ec and (name.startswith("KEY_") or name.startswith("BTN_")):
        c = ec.ecodes.get(name)
        return c if isinstance(c, int) else None
    return None


def code_label(name: str) -> str:
    """Human label for a profile input name."""
    for _c, (n, label) in BUTTON_NAMES.items():
        if n == name:
            return label
    for n, label in WHEEL_INPUTS:
        if n == name:
            return label
    code = code_of(name)
    if code is None:
        return name
    if 0x118 <= code <= 0x11F:
        return f"Button {code - 0x110 + 1}"
    if 0x100 <= code <= 0x10F:
        return f"Extra button {code - 0x100 + 1}"
    if 0x2C0 <= code <= 0x2E7:
        return f"Extra button {code - 0x2C0 + 17}"
    if name.startswith("KEY_"):
        return f"Key button ({name[4:].replace('_', ' ').title()})"
    return name


# Wheel "buttons" that can also be remapped
WHEEL_INPUTS = [
    ("WHEEL_UP", "Wheel up"),
    ("WHEEL_DOWN", "Wheel down"),
    ("WHEEL_LEFT", "Wheel tilt left"),
    ("WHEEL_RIGHT", "Wheel tilt right"),
]

BUS_NAMES = {0x03: "USB", 0x05: "Bluetooth", 0x11: "PS/2", 0x18: "I2C"}


def _read(p: Path, default: str = "") -> str:
    try:
        return p.read_text().strip()
    except OSError:
        return default


def _bitmask(hexwords: str) -> set[int]:
    """Decode a sysfs capability bitmap ('1f 0 ...', most significant word first)."""
    bits: set[int] = set()
    words = hexwords.split()
    wordbits = 64 if sys.maxsize > 2**32 else 32   # sysfs prints native unsigned longs
    for i, w in enumerate(reversed(words)):
        val = int(w, 16)
        b = 0
        while val:
            if val & 1:
                bits.add(i * wordbits + b)
            val >>= 1
            b += 1
    return bits


def _usb_parent(path: Path) -> Path | None:
    """Walk up a sysfs path to the USB *device* (the dir that has idVendor)."""
    p = path.resolve()
    while p != p.parent:
        if (p / "idVendor").exists() and (p / "idProduct").exists():
            return p
        p = p.parent
    return None


_HID_DIR = re.compile(r"^[0-9A-Fa-f]{4}:([0-9A-Fa-f]{4}):([0-9A-Fa-f]{4})\.[0-9A-Fa-f]+$")


def _group_root(path: Path) -> tuple[Path | None, int | None, int | None]:
    """The physical device a node belongs to: (sysfs dir, vendor, product).

    Normally that is the USB device. Wireless receivers that fan out one HID device per paired
    mouse (Logitech Unifying/Lightspeed via hid-logitech-dj) are the exception: the mouse sits in
    a child HID device whose product ID is the mouse's own, not the receiver's, and that is the ID
    libratbag and the other backends know it by.
    """
    usb = _usb_parent(path)
    if usb is None:
        return None, None, None
    try:
        usb_pid = int(_read(usb / "idProduct", "0"), 16)
    except ValueError:
        usb_pid = None
    p = path.resolve()
    while p != usb and p != p.parent:
        m = _HID_DIR.match(p.name)
        if m:
            vid, pid = int(m.group(1), 16), int(m.group(2), 16)
            if pid != usb_pid and _HID_DIR.match(p.parent.name):
                return p, vid, pid     # child of a receiver's HID device
            break
        p = p.parent
    return usb, None, None


@dataclass
class EventNode:
    path: str            # /dev/input/eventN
    sysname: str         # eventN
    name: str
    keys: set[int]
    rels: set[int]
    abs: set[int] = field(default_factory=set)

    @property
    def is_pointer(self) -> bool:
        return REL_X in self.rels and BTN_LEFT in self.keys

    @property
    def is_gamepad(self) -> bool:
        return BTN_GAMEPAD in self.keys and {ABS_X, ABS_Y} <= self.abs

    @property
    def mouse_buttons(self) -> set[int]:
        # Consumer Control interfaces advertise BTN_0 without ever sending it, so the BTN_MISC and
        # BTN_TRIGGER_HAPPY ranges only count on the node that actually moves the pointer.
        if self.is_pointer:
            return {k for k in self.keys if is_mouse_button(k)}
        return {k for k in self.keys if 0x110 <= k <= 0x11F}


@dataclass
class Mouse:
    vendor: int
    product: int
    name: str
    bus: int
    uniq: str = ""
    group: str = ""                     # grouping key (USB sysfs path or uniq)
    events: list[EventNode] = field(default_factory=list)
    hidraws: list[dict] = field(default_factory=list)   # {"path", "sysname", "descriptor": bytes, "interface": int|None}

    @property
    def id(self) -> str:
        return f"{self.vendor:04x}:{self.product:04x}"

    @property
    def label(self) -> str:
        """What to call it on screen: its nickname if it has one, else its name."""
        from . import nicknames
        try:
            return nicknames.get(self.id) or self.name
        except Exception:   # unreadable config: never break a caller over a display name
            return self.name

    @property
    def short_label(self) -> str:
        """For tight spots: its nickname, else the model without maker and edition."""
        from . import nicknames
        return self.label if self.label != self.name else nicknames.short_name(self.name)

    @property
    def bus_name(self) -> str:
        return BUS_NAMES.get(self.bus, f"bus {self.bus:#x}")

    @property
    def pointer_nodes(self) -> list[EventNode]:
        return [e for e in self.events if e.is_pointer]

    @property
    def buttons(self) -> list[tuple[str, str]]:
        """Remappable inputs as (code_name, label)."""
        codes: set[int] = set()
        for e in self.events:
            codes |= e.mouse_buttons
        out = [(code_name(c), code_label(code_name(c))) for c in sorted(codes)]
        rels: set[int] = set()
        for e in self.pointer_nodes:
            rels |= e.rels
        if REL_WHEEL in rels:
            out += WHEEL_INPUTS[:2]
        if REL_HWHEEL in rels:
            out += WHEEL_INPUTS[2:]
        return out

    @property
    def primary_usage(self) -> str:
        """'mouse', 'keyboard' or 'unknown', from the first HID interface's report descriptor.

        Keyboards (e.g. Razer) often expose a pointer node for macros, which we don't want
        to list as a mouse.
        """
        hrs = sorted((h for h in self.hidraws if h["descriptor"]), key=lambda h: (h["interface"] is None, h["interface"] or 0))
        if not hrs:
            return "unknown"
        d = hrs[0]["descriptor"]
        if d.startswith(b"\x05\x01\x09\x02"):
            return "mouse"
        if d.startswith(b"\x05\x01\x09\x06"):
            return "keyboard"
        return "unknown"


def _event_nodes():
    if not SYS_INPUT.exists():
        return
    for ev in sorted(SYS_INPUT.glob("event*"), key=lambda p: int(p.name[5:] or 0)):
        dev = ev / "device"
        caps = dev / "capabilities"
        keys = _bitmask(_read(caps / "key", "0"))
        rels = _bitmask(_read(caps / "rel", "0"))
        node = EventNode(
            path=f"/dev/input/{ev.name}",
            sysname=ev.name,
            name=_read(dev / "name"),
            keys=keys,
            rels=rels,
            abs=_bitmask(_read(caps / "abs", "0")),
        )
        ident = {k: _read(dev / "id" / k, "0") for k in ("bustype", "vendor", "product")}
        yield node, dev, int(ident["bustype"], 16), int(ident["vendor"], 16), int(ident["product"], 16), _read(dev / "uniq")


def _is_virtual(devpath: Path) -> bool:
    """Software-made input devices (uinput: remappers, our own twin). Bluetooth LE mice are the exception:
    BlueZ creates them through uhid, which also lives under /devices/virtual/ but is real hardware."""
    p = str(devpath.resolve())
    return "/devices/virtual/" in p and "/misc/uhid/" not in p


def detect(include_keyboards: bool = False) -> list[Mouse]:
    """Return every physical mouse currently connected.

    Keyboards that also expose a pointer node are skipped unless include_keyboards is set.
    """
    groups: dict[str, Mouse] = {}
    for node, devpath, bus, vid, pid, uniq in _event_nodes():
        if _is_virtual(devpath):
            continue  # skip our own uinput device and other virtual devices
        usb, cvid, cpid = _group_root(devpath)
        if cpid is not None:
            vid, pid = cvid, cpid
        key = str(usb) if usb else f"{bus}:{vid:04x}:{pid:04x}:{uniq or node.name}"
        m = groups.get(key)
        if m is None:
            m = groups[key] = Mouse(vendor=vid, product=pid, name=node.name, bus=bus, uniq=uniq, group=key)
        m.events.append(node)
        # Prefer the plain pointer node's name (others carry "Keyboard", "Consumer Control" suffixes)
        if node.is_pointer and len(node.name) <= len(m.name):
            m.name = node.name

    # Game controllers can have a mouse node too, for a "mouse mode" (xpadneo, Steam Controller)
    mice = [m for m in groups.values() if m.pointer_nodes and not any(e.is_gamepad for e in m.events)]
    # Filter out touchpads/tablets: they report ABS, not REL, so is_pointer already excludes them.

    # Attach hidraw nodes
    if SYS_HIDRAW.exists():
        for hr in sorted(SYS_HIDRAW.glob("hidraw*")):
            dev = hr / "device"
            usb, _v, _p = _group_root(dev)
            iface = None
            try:
                iface = int(_read(dev.resolve().parent / "bInterfaceNumber", ""), 16)
            except ValueError:
                pass
            try:
                desc = (dev / "report_descriptor").read_bytes()
            except OSError:
                desc = b""
            for m in mice:
                if usb and str(usb) == m.group:
                    m.hidraws.append({"path": f"/dev/{hr.name}", "sysname": hr.name, "descriptor": desc, "interface": iface})
    if not include_keyboards:
        mice = [m for m in mice if m.primary_usage != "keyboard"]
    return mice


def find(selector: str | None, mice: list[Mouse] | None = None) -> Mouse | None:
    """Pick a mouse by index, vid:pid, its nickname, or part of its name. None -> the first one."""
    mice = detect() if mice is None else mice
    if not mice:
        return None
    if not selector:
        return mice[0]
    if selector.isdigit() and int(selector) < len(mice):
        return mice[int(selector)]
    sel = selector.lower()
    for m in mice:
        if m.id == sel:
            return m
    for m in mice:
        if sel == m.label.lower():
            return m
    for m in mice:
        if sel in m.name.lower() or sel in m.label.lower():
            return m
    return None
