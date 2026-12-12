"""Any mouse: unnamed/extra buttons, MMO keyboard-interface buttons, motion multipliers, vendor advice."""

import os
import subprocess
import sys
import time

from _common import ROOT, Checker, isolate

isolate()
check = Checker()

from evdev import ecodes as e  # noqa: E402

from mouseforge import devices, motion, profiles, vendors  # noqa: E402

K, R = e.EV_KEY, e.EV_REL

# --- names for every kind of button -------------------------------------------------------------
check("button 9 (0x118) gets a stable name and label",
      devices.code_name(0x118) == "BTN_0x118" and devices.code_label("BTN_0x118") == "Button 9")
check("names round-trip", all(devices.code_of(devices.code_name(c)) == c
                              for c in (0x110, 0x113, 0x118, 0x11F, 0x100, 0x2C0, e.KEY_1)))
check("BTN_MISC and trigger buttons are labelled",
      devices.code_label("BTN_0") == "Extra button 1" and devices.code_label(devices.code_name(0x2C0)) ==
      "Extra button 17")
check("keyboard keys from a mouse are labelled", devices.code_label("KEY_1") == "Key button (1)")
ptr = devices.EventNode("/dev/input/x", "x", "m", {0x110, 0x111, 0x118, 0x100}, {0, 1, 8})
cc = devices.EventNode("/dev/input/y", "y", "m Consumer Control", {0x100, 0x110 + 0x20}, {6})
check("extra buttons count on the pointer node", ptr.mouse_buttons == {0x110, 0x111, 0x118, 0x100})
check("Consumer Control's advertised BTN_0 is ignored", cc.mouse_buttons == set())
m = devices.Mouse(vendor=1, product=2, name="m", bus=3, events=[ptr, cc], group="g")
check("button list includes button 9 and BTN_0",
      [c for c, _ in m.buttons][:4] == ["BTN_0", "BTN_LEFT", "BTN_RIGHT", "BTN_0x118"], m.buttons)

# --- motion settings -----------------------------------------------------------------------------
check("motion: defaults are dropped, values clamped",
      motion.clean({"sensitivity": 1.0, "scroll": 9, "bogus": 2}) == {"scroll": 4.0})
profiles.save("1-2", "P", buttons={}, motion={"sensitivity": 1.5})
check("profiles keep motion", profiles.load("1-2", "P")["motion"] == {"sensitivity": 1.5})
profiles.save("1-2", "P", buttons={"BTN_SIDE": {"type": "disabled"}})
check("saving without motion keeps it", profiles.load("1-2", "P")["motion"] == {"sensitivity": 1.5})
dup = profiles.duplicate("1-2", "P")
check("duplicate copies motion", profiles.load("1-2", dup)["motion"] == {"sensitivity": 1.5})

# --- vendor advice for anyone ------------------------------------------------------------------
adv = vendors.advice(devices.Mouse(vendor=0x1B1C, product=1, name="c", bus=3, group="c"))
check("Corsair -> ckb-next as a separate app", adv["apps"][0]["tool"].key == "ckb-next" and not adv["tools"])
adv = vendors.advice(devices.Mouse(vendor=0x046D, product=1, name="l", bus=3, group="l"))
check("Logitech -> libratbag, then Solaar", [t["tool"].key for t in adv["tools"]] == ["libratbag", "solaar"])
adv = vendors.advice(devices.Mouse(vendor=0xFFFE, product=1, name="u", bus=3, group="u"))
check("unknown maker still gets a helpful note", adv["vendor"] and "web configurator" in adv["note"])
if os.path.exists("/usr/share/hwdata/usb.ids"):
    check("unlisted makers named from the USB ID database", vendors.vendor_name(0x2DC8) == "8BitDo")

# --- CLI multipliers ----------------------------------------------------------------------------
rc = subprocess.run([sys.executable, "-m", "mouseforge", "set", "multiplier=fast"], cwd=ROOT,
                    capture_output=True, text=True, env=dict(os.environ))
check("bad multiplier is a clean error", "Traceback" not in rc.stdout + rc.stderr)

# --- through the real remap service ---------------------------------------------------------------
from remap_harness import Harness  # noqa: E402

h = Harness({"BTN_0x118": {"type": "keys", "keys": ["KEY_F13"]},
             "KEY_1": {"type": "keys", "keys": ["KEY_F14"]}},
            motion={"sensitivity": 2.0, "scroll": 0.5}, extra_buttons=[0x118], keyboard=True,
            source_name="mfcov-src")
try:
    send, drain = h.send, h.drain
    send((K, 0x118, 1)); send((K, 0x118, 0)); g = drain()
    check("button 9 remaps", g == [("KEY_F13", 1), ("KEY_F13", 0)], g)
    time.sleep(0.2)
    h.send_kbd(e.KEY_1, 1); h.send_kbd(e.KEY_1, 0); g = drain()
    check("MMO side button (KEY_1 from the keyboard interface) remaps", g == [("KEY_F14", 1), ("KEY_F14", 0)], g)
    h.send_kbd(e.KEY_2, 1); h.send_kbd(e.KEY_2, 0); g = drain()
    check("other keys from that interface pass through", g == [("KEY_2", 1), ("KEY_2", 0)], g)
    for _ in range(4):
        send((R, e.REL_X, 3))
    g = drain()
    check("sensitivity x2", sum(v for n, v in g if n == "REL_X") == 24, g)
    send((R, e.REL_WHEEL, 1), (R, e.REL_WHEEL_HI_RES, 120)); send((R, e.REL_WHEEL, 1), (R, e.REL_WHEEL_HI_RES, 120))
    g = drain()
    check("scroll x0.5 (notches and hi-res)", sum(v for n, v in g if n == "REL_WHEEL") == 1 and
          sum(v for n, v in g if n == "REL_WHEEL_HI_RES") == 120, g)
    # motion-only profile still grabs the mouse; going back to defaults releases it
    h.motion = {}
    h.write_profile({}, None)
    time.sleep(1.5)
    try:
        send((R, e.REL_X, 5)); g = drain(0.4)
        released = g == []
    except OSError:   # the twin was removed: the service let go of the mouse
        released, g = True, "twin removed"
    check("no remaps and no multipliers -> mouse released", released, g)
finally:
    log = h.stop()
check("service logged no errors", "Traceback" not in log, log[-1500:])
check.finish()
