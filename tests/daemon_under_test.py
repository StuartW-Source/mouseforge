"""Runs the real remap Daemon, with detection limited to a virtual test mouse named on the command line.

Usage: python3 daemon_under_test.py SOURCE_DEVICE_NAME
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import evdev  # noqa: E402

from mouseforge import devices  # noqa: E402
from mouseforge.remap import daemon  # noqa: E402

SOURCE = sys.argv[1]


def fake_detect(include_keyboards=False):
    """The test mouse: SOURCE plus, when present, its "SOURCE Keyboard" interface."""
    events = []
    for path in evdev.list_devices():
        d = evdev.InputDevice(path)
        if d.name in (SOURCE, SOURCE + " Keyboard"):
            caps = d.capabilities()
            events.append(devices.EventNode(path, path.split("/")[-1], d.name, set(caps.get(1, [])),
                                            set(caps.get(2, []))))
        d.close()
    if not any(n.name == SOURCE for n in events):
        return []
    events.sort(key=lambda n: n.name != SOURCE)
    return [devices.Mouse(vendor=0x1234, product=0x5678, name="mfbench", bus=3, events=events, group="bench")]


devices.detect = fake_detect
raise SystemExit(daemon.main())
