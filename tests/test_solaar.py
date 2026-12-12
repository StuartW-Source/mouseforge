"""Solaar backend against recorded `solaar show` / `solaar config` output (shapes from Solaar's cli/*.py)."""

import subprocess

from _common import Checker, isolate

isolate()
check = Checker()

from mouseforge import devices  # noqa: E402
from mouseforge.backends import solaar_backend as S  # noqa: E402

SHOW = """Lightspeed Receiver
  Device path  : /dev/hidraw2
  USB id       : 046d:C539
  Serial       : 1A2B3C4D
  Has 1 paired device(s) out of a maximum of 1.

  1: MX Master 3S
     Device path  : /dev/hidraw5
     WPID         : B034
     Codename     : MX Master 3S
     Kind         : mouse
     Protocol     : HID++ 4.5
     Serial number: 9F8E7D6C
     Battery: 70%, discharging.

MX Anywhere 3
     Device path  : /dev/hidraw7
     USB id       : 046d:B025
     Codename     : MX Anywhere 3
     Kind         : mouse
     Serial number: 55AA55AA
"""

CONFIG = """MX Master 3S (MX Master 3S) [B034:9F8E7D6C]

# Scroll Wheel Smooth Scrolling
# High-sensitivity mode for vertical scroll with the wheel.
#   possible values: on/true/t/yes/y/1 or off/false/f/no/n/0 or Toggle/~
hires-smooth-resolution = True

# Scroll Wheel Ratchet Speed
# Use the mouse wheel speed to switch between ratcheted and freespinning. The mouse wheel is always ratcheted at 50.
smart-shift = 12

# Sensitivity (DPI)
# Mouse movement sensitivity
#   possible values: one of [ 200, 400, 800, 1000, 1600, 2000, 4000, 8000 ], or higher/lower/highest/max/lowest/min
dpi = 1000

# Key/Button Actions
reprogrammable-keys = {Left Button:Left Click, Right Button:Right Click}

# Report Rate
#   possible values: one of [ 1ms, 2ms, 4ms, 8ms ], or higher/lower/highest/max/lowest/min
report_rate = ? (failed to read from device)
"""

CALLS = []


def fake_run(args):
    CALLS.append(args)
    if args == ["show"]:
        return subprocess.CompletedProcess(args, 0, SHOW, "")
    if args[:1] == ["config"] and len(args) == 2:
        return subprocess.CompletedProcess(args, 0, CONFIG, "")
    return subprocess.CompletedProcess(args, 0, "", "")


S._run = fake_run
S.shutil.which = lambda n: "/usr/bin/solaar" if n == "solaar" else None

devs = S.parse_show(SHOW)
check("show: receiver-paired and direct devices, not the receiver",
      [(d["name"], d["wpid"], d["pid"], d["serial"]) for d in devs] ==
      [("MX Master 3S", 0xB034, None, "9F8E7D6C"), ("MX Anywhere 3", None, 0xB025, "55AA55AA")], devs)

m = devices.Mouse(vendor=0x046D, product=0xB034, name="Logitech MX Master 3S", bus=3, group="g")
b = S.Solaar.probe(m)
check("matches the receiver mouse by wireless PID, addresses it by serial", b and b.device == "9F8E7D6C", b)
caps = {c.key: c for c in b.capabilities()}
check("toggle, range and choice settings become controls",
      caps["sol_hires-smooth-resolution"].kind == "bool" and caps["sol_smart-shift"].params["max"] == 50
      and [o[0] for o in caps["sol_dpi"].params["options"]][:3] == [200, 400, 800], sorted(caps))
check("keyed and unreadable settings are skipped",
      "sol_reprogrammable-keys" not in caps and "sol_report_rate" not in caps)
check("reads values", b.read() == {"sol_hires-smooth-resolution": True, "sol_smart-shift": 12, "sol_dpi": 1000},
      b.read())
CALLS.clear()
b.apply({"sol_dpi": 1600, "sol_smart-shift": 30, "sol_hires-smooth-resolution": False}, only_changed=True)
check("applies through `solaar config SERIAL NAME VALUE`",
      ["config", "9F8E7D6C", "dpi", "1600"] in CALLS and ["config", "9F8E7D6C", "smart-shift", "30"] in CALLS
      and ["config", "9F8E7D6C", "hires-smooth-resolution", "false"] in CALLS, CALLS)

m2 = devices.Mouse(vendor=0x046D, product=0xB025, name="MX Anywhere 3", bus=5, group="bt")
check("matches a Bluetooth/direct mouse by product id", (S.Solaar.probe(m2) or None).device == "55AA55AA")
m3 = devices.Mouse(vendor=0x046D, product=0x1234, name="Logitech MX Anywhere 3", bus=5, group="x")
check("falls back to the name", (S.Solaar.probe(m3) or None).device == "55AA55AA")
check("other vendors aren't probed", S.Solaar.probe(devices.Mouse(vendor=0x1532, product=1, name="x", bus=3,
                                                                  group="y")) is None)
check.finish()
