"""Starts the real remap service against a virtual mouse and captures what it outputs.

The service's virtual twin is grabbed by the test, so nothing reaches the desktop.
"""

import json
import os
import select
import subprocess
import sys
import tempfile
import time

import evdev
from evdev import UInput
from evdev import ecodes as e

HERE = os.path.dirname(os.path.abspath(__file__))
DEVICE_ID = "1234:5678"


class Harness:
    def __init__(self, buttons, shift=None, source_name="mfbench-src", motion=None, extra_buttons=(),
                 keyboard=False, extra=None):
        self.work = tempfile.mkdtemp(prefix="mf-remap-")
        self.cfg = os.path.join(self.work, "cfg/mouseforge")
        os.makedirs(self.cfg + "/profiles/1234-5678", exist_ok=True)
        self.motion = motion or {}
        self.extra = extra or {}
        self.write_profile(buttons, shift)
        json.dump({DEVICE_ID: "B"}, open(self.cfg + "/active.json", "w"))
        self.src = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.BTN_SIDE, e.BTN_EXTRA, *extra_buttons],
                           e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_WHEEL_HI_RES]}, name=source_name)
        # an MMO-style mouse's second interface, sending number keys (same mouse, separate node)
        self.kbd = UInput({e.EV_KEY: list(range(e.KEY_1, e.KEY_0 + 1))}, name=source_name + " Keyboard") \
            if keyboard else None
        time.sleep(0.5)
        env = dict(os.environ, XDG_CONFIG_HOME=self.work + "/cfg", XDG_STATE_HOME=self.work + "/state")
        self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "daemon_under_test.py"), source_name],
                                     env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.out = None
        for _ in range(60):
            time.sleep(0.1)
            for path in evdev.list_devices():
                d = evdev.InputDevice(path)
                if d.name == "MouseForge: mfbench":
                    self.out = d
                    break
                d.close()
            if self.out:
                break
        if not self.out:
            self.stop()
            raise SystemExit("the service never created its virtual device:\n" + self.log)
        self.out.grab()   # keep test events away from the desktop

    def write_profile(self, buttons, shift=None):
        json.dump({"name": "B", "device": DEVICE_ID, "hardware": {}, "pointer": {}, "buttons": buttons,
                   "buttons_shift": shift or {}, "motion": self.motion, **self.extra}, open(self.cfg + "/profiles/1234-5678/B.json", "w"))

    def send(self, *events):
        for t, c, v in events:
            self.src.write(t, c, v)
        self.src.syn()

    def send_kbd(self, code, value):
        self.kbd.write(e.EV_KEY, code, value)
        self.kbd.syn()

    def drain(self, wait=0.15):
        got = []
        while select.select([self.out.fd], [], [], wait)[0]:
            for x in self.out.read():
                if x.type != e.EV_SYN:
                    n = e.bytype[x.type].get(x.code, x.code)
                    got.append(((n[0] if isinstance(n, (list, tuple)) else n), x.value))
        return got

    def stop(self):
        self.log = ""
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            self.log = self.proc.communicate(timeout=5)[0]
        except Exception:
            self.proc.kill()
        for d in (self.out, self.src, self.kbd):
            try:
                d.close()
            except Exception:
                pass
        return self.log
