"""Wireless receivers and libratbag: device grouping on a fake sysfs, and ratbagd's D-Bus types.

Needs nothing but python-gobject: no input devices, no ratbagd, no desktop session.
"""

import os
import tempfile
from pathlib import Path

from _common import Checker, isolate

isolate()
check = Checker()

from gi.repository import GLib  # noqa: E402

from mouseforge import devices  # noqa: E402
from mouseforge.backends import ratbag  # noqa: E402

# --- fake sysfs -------------------------------------------------------------------------------
root = Path(tempfile.mkdtemp(prefix="mf-sysfs-"))
cls_input, cls_hidraw = root / "class/input", root / "class/hidraw"
cls_input.mkdir(parents=True)
cls_hidraw.mkdir(parents=True)
MOUSE_KEYS = "1f0000 0 0 0 0"          # BTN_LEFT..BTN_EXTRA
MOUSE_RELS = "903"                     # REL_X, REL_Y, REL_WHEEL, REL_WHEEL_HI_RES
KBD_KEYS = "ffffffff fffffffe"


def usb_dev(name, vid, pid):
    d = root / "devices/pci0000:00/usb1" / name
    d.mkdir(parents=True)
    (d / "idVendor").write_text(f"{vid:04x}\n")
    (d / "idProduct").write_text(f"{pid:04x}\n")
    return d


def hid_dir(parent, vid, pid, n):
    d = parent / f"0003:{vid:04X}:{pid:04X}.{n:04X}"
    d.mkdir(parents=True)
    (d / "report_descriptor").write_bytes(b"\x05\x01\x09\x02")
    return d


def event(hid, num, name, vid, pid, keys, rels="0"):
    inp = hid / "input" / f"input{num}"
    ev = inp / f"event{num}"
    (inp / "id").mkdir(parents=True)
    (inp / "capabilities").mkdir()
    ev.mkdir()
    (inp / "name").write_text(name + "\n")
    for k, v in (("bustype", 3), ("vendor", vid), ("product", pid)):
        (inp / "id" / k).write_text(f"{v:04x}\n")
    (inp / "capabilities" / "key").write_text(keys + "\n")
    (inp / "capabilities" / "rel").write_text(rels + "\n")
    (inp / "uniq").write_text("\n")
    os.symlink(inp, ev / "device")
    os.symlink(ev, cls_input / f"event{num}")


def hidraw(hid, num):
    h = hid / "hidraw" / f"hidraw{num}"
    h.mkdir(parents=True)
    os.symlink(hid, h / "device")
    os.symlink(h, cls_hidraw / f"hidraw{num}")


# Logitech Lightspeed receiver 046d:c539 with a G502 LIGHTSPEED (407f) paired through hid-logitech-dj
recv = usb_dev("1-2", 0x046D, 0xC539)
recv_hid = hid_dir(recv / "1-2:1.2", 0x046D, 0xC539, 3)
event(recv_hid, 20, "Logitech USB Receiver Keyboard", 0x046D, 0xC539, KBD_KEYS)
hidraw(recv_hid, 2)
g502 = hid_dir(recv_hid, 0x046D, 0x407F, 6)
event(g502, 25, "Logitech G502", 0x046D, 0x407F, MOUSE_KEYS, MOUSE_RELS)
hidraw(g502, 5)

# An ordinary single-device mouse: HID product ID matches the USB product ID
glor = usb_dev("1-3", 0x258A, 0x2036)
glor_hid = hid_dir(glor / "1-3:1.0", 0x258A, 0x2036, 7)
event(glor_hid, 30, "Glorious Model D 2 PRO", 0x258A, 0x2036, MOUSE_KEYS, MOUSE_RELS)
event(glor_hid, 31, "Glorious Model D 2 PRO Keyboard", 0x258A, 0x2036, KBD_KEYS)
hidraw(glor_hid, 8)

# Bluetooth LE mouse: BlueZ creates it through uhid, under /devices/virtual/misc/uhid
uhid = root / "devices/virtual/misc/uhid"
ble = hid_dir(uhid, 0x046D, 0xB023, 9)
event(ble, 40, "MX Master 3 Mouse", 0x046D, 0xB023, MOUSE_KEYS, MOUSE_RELS)
(ble / "input/input40/id/bustype").write_text("0005\n")
(ble / "input/input40/uniq").write_text("aa:bb:cc:dd:ee:ff\n")
# Xbox controller over Bluetooth with the xpadneo driver: a gamepad plus a "Mouse" for its mouse mode
pad = hid_dir(uhid, 0x045E, 0x0B13, 10)
for n, name, keys, rels in ((41, "Xbox Wireless Controller", "7fdb000000000000 0 0 0 0", "0"),
                            (42, "Xbox Wireless Controller Keyboard", KBD_KEYS, "0"),
                            (43, "Xbox Wireless Controller Mouse", MOUSE_KEYS, MOUSE_RELS)):
    event(pad, n, name, 0x045E, 0x028E, keys, rels)
    (pad / f"input/input{n}/id/bustype").write_text("0005\n")
    (pad / f"input/input{n}/uniq").write_text("44:16:22:00:00:01\n")
(pad / "input/input41/capabilities/abs").write_text("3003f\n")
# A mouse whose extra node claims every key, gamepad buttons included, but has no stick
wide = usb_dev("1-4", 0x1111, 0x2222)
wide_hid = hid_dir(wide / "1-4:1.0", 0x1111, 0x2222, 11)
event(wide_hid, 44, "Wide Mouse", 0x1111, 0x2222, MOUSE_KEYS, MOUSE_RELS)
event(wide_hid, 45, "Wide Mouse Keyboard", 0x1111, 0x2222, "ffffffffffffffff " * 4 + "fffffffffffffffe")
(wide_hid / "input/input45/capabilities/abs").write_text("100000000\n")   # a volume knob
# A uinput remapper device: software, must be skipped
soft = root / "devices/virtual/input"
event(soft, 50, "xremap pointer", 0x1234, 0x5678, MOUSE_KEYS, MOUSE_RELS)

devices.SYS_INPUT, devices.SYS_HIDRAW = cls_input, cls_hidraw
mice = {m.product: m for m in devices.detect()}
check("Lightspeed mouse detected through its receiver", 0x407F in mice, [hex(p) for p in mice])
check("receiver itself isn't listed as a mouse", 0xC539 not in mice)
m = mice.get(0x407F)
if m:
    check("receiver mouse keeps its own name", m.name == "Logitech G502", m.name)
    check("receiver mouse gets its own hidraw, not the receiver's",
          [h["sysname"] for h in m.hidraws] == ["hidraw5"], m.hidraws)
check("ordinary mouse still grouped by its USB device", 0x2036 in mice and
      {e.sysname for e in mice[0x2036].events} == {"event30", "event31"})
check("Bluetooth LE (uhid) mouse detected", 0xB023 in mice and mice[0xB023].bus == 5)
check("a game controller's mouse mode isn't a mouse", 0x028E not in mice, [m.name for m in mice.values()])
check("a mouse claiming gamepad keys but no stick still is", 0x2222 in mice)
check("uinput devices are not mice", 0x5678 not in mice)
check("ordinary mouse keeps its hidraw", 0x2036 in mice and [h["sysname"] for h in mice[0x2036].hidraws] == ["hidraw8"])

# --- ratbag probe matches the wireless product ID --------------------------------------------
ratbag.list_ratbag_devices = lambda: [("/org/freedesktop/ratbag1/device/x", "usb:046d:407f:0", "G502")]
ratbag._system_bus = lambda: FakeBus()

# --- fake ratbagd: enforces the declared property types like the real one --------------------
DEV, PROF = "/org/freedesktop/ratbag1/device/x", "/org/freedesktop/ratbag1/profile/x/p0"
RES = [f"/org/freedesktop/ratbag1/resolution/x/p0/r{i}" for i in range(3)]
LED = "/org/freedesktop/ratbag1/led/x/p0/l0"
PROPS = {
    (DEV, "Profiles"): GLib.Variant("ao", [PROF]),
    (PROF, "IsActive"): GLib.Variant("b", True),
    (PROF, "Index"): GLib.Variant("u", 0),
    (PROF, "Resolutions"): GLib.Variant("ao", RES),
    (PROF, "ReportRates"): GLib.Variant("au", [125, 250, 500, 1000]),
    (PROF, "ReportRate"): GLib.Variant("u", 1000),
    (PROF, "Leds"): GLib.Variant("ao", [LED]),
    (LED, "Modes"): GLib.Variant("au", [0, 1, 2]),
    (LED, "Mode"): GLib.Variant("u", 1),
    (LED, "Color"): GLib.Variant("(uuu)", (255, 0, 0)),
    (LED, "Brightness"): GLib.Variant("u", 255),
}
for i, rp in enumerate(RES):
    PROPS[(rp, "Resolutions")] = GLib.Variant("au", list(range(100, 25601, 50)))
    # ratbagd declares Resolution as 'v' (u, or (uu) for separate x/y)
    PROPS[(rp, "Resolution")] = GLib.Variant("v", GLib.Variant("(uu)", ((i + 1) * 800,) * 2))
    PROPS[(rp, "IsActive")] = GLib.Variant("b", i == 0)
    PROPS[(rp, "IsDisabled")] = GLib.Variant("b", False)
DECLARED = {"Resolution": "v"}


class FakeBus:
    def call_sync(self, _bus, path, iface, method, args, *_rest):
        if iface != "org.freedesktop.DBus.Properties":
            return None
        if method == "Get":
            _if, prop = args.unpack()
            if (path, prop) not in PROPS:
                raise GLib.Error(f"no property {prop}")
            return GLib.Variant("(v)", (PROPS[(path, prop)],))
        _if, prop, _ = args.unpack()
        val = args.get_child_value(2).get_variant()
        want = DECLARED.get(prop, PROPS[(path, prop)].get_type_string())
        if val.get_type_string() != want:
            raise GLib.Error(f"Incorrect parameters for property '{prop}', expected '{want}', "
                             f"got '{val.get_type_string()}'")
        PROPS[(path, prop)] = val
        return None


b = ratbag.Ratbag.probe(m) if m else None
check("libratbag picks up the wireless mouse", b is not None)
if b:
    cur = b.read()
    check("reads (uu) resolutions inside a variant", [s["dpi"] for s in cur["dpi_stages"]] == [800, 1600, 2400],
          cur.get("dpi_stages"))
    try:
        b.apply({**cur, "dpi_stages": [{"dpi": 400}, {"dpi": 1200}, {"dpi": 3200}], "led0_color": "#00ff00"})
        ok, err = True, ""
    except Exception as e:
        ok, err = False, str(e)
    check("DPI and lighting apply without a D-Bus type error", ok, err)
    check("new DPI stages are written", [s["dpi"] for s in b.read()["dpi_stages"]] == [400, 1200, 3200])
    check("written Resolution keeps its (uu) shape",
          PROPS[(RES[0], "Resolution")].get_variant().get_type_string() == "(uu)")

    # A mouse whose slots can't be switched off, with a single-colour LED
    for rp in RES:
        PROPS[(rp, "Capabilities")] = GLib.Variant("au", [1])
    PROPS[(LED, "ColorDepth")] = GLib.Variant("u", 0)
    b2 = ratbag.Ratbag(m, DEV)
    caps = {c.key: c for c in b2.capabilities()}
    check("fixed slots: stage count can't drop", caps["dpi_stages"].params.get("min_stages") == 3)
    check("monochrome LED: no colour picker", "led0_color" not in caps and "led0_effect" in caps)
    b2.apply({"dpi_stages": [{"dpi": 500}]})
    check("too few stages are padded to fill every slot",
          [s["dpi"] for s in b2.read()["dpi_stages"]] == [500, 500, 500], b2.read().get("dpi_stages"))

check.finish()
