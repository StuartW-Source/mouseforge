"""Sniper, shift layer, macros and rapid-fire through the real service process."""

import time

from _common import Checker
from evdev import ecodes as e
from remap_harness import Harness

K, R = e.EV_KEY, e.EV_REL
check = Checker()
h = Harness({"BTN_SIDE": {"type": "layer"},
             "BTN_EXTRA": {"type": "sniper", "factor": 0.25},
             "BTN_MIDDLE": {"type": "macro", "mode": "once", "steps": [
                 {"op": "tap", "keys": ["KEY_LEFTCTRL", "KEY_C"]}, {"op": "wait", "ms": 20},
                 {"op": "tap", "keys": ["KEY_A"]}]},
             "WHEEL_UP": {"type": "keys", "keys": ["KEY_VOLUMEUP"]}},
            shift={"BTN_RIGHT": {"type": "keys", "keys": ["KEY_ESC"]},
                   "WHEEL_UP": {"type": "keys", "keys": ["KEY_NEXTSONG"]},
                   "BTN_LEFT": {"type": "macro", "mode": "repeat", "steps": [
                       {"op": "tap", "keys": ["BTN_LEFT"]}, {"op": "wait", "ms": 40}]}})
try:
    send, drain = h.send, h.drain
    # sniper: 25% while held, sub-pixel remainders carried
    send((K, e.BTN_EXTRA, 1)); drain()
    for _ in range(8):
        send((R, e.REL_X, 1)); time.sleep(0.002)
    send((R, e.REL_X, 10), (R, e.REL_Y, -10))
    g = drain()
    sx = sum(v for n, v in g if n == "REL_X"); sy = sum(v for n, v in g if n == "REL_Y")
    check("sniper scales motion to 25%", sx == 4 and sy in (-2, -3), g)
    send((K, e.BTN_EXTRA, 0)); drain()
    send((R, e.REL_X, 10)); g = drain()
    check("sniper released: full speed again", g == [("REL_X", 10)], g)
    # shift layer
    send((K, e.BTN_RIGHT, 1)); send((K, e.BTN_RIGHT, 0)); g = drain()
    check("right click normal outside layer", g == [("BTN_RIGHT", 1), ("BTN_RIGHT", 0)], g)
    send((K, e.BTN_SIDE, 1)); drain()
    send((K, e.BTN_RIGHT, 1)); send((K, e.BTN_RIGHT, 0)); g = drain()
    check("right -> Esc while shift held", g == [("KEY_ESC", 1), ("KEY_ESC", 0)], g)
    send((R, e.REL_WHEEL, 1), (R, e.REL_WHEEL_HI_RES, 120)); g = drain()
    check("wheel up -> next track in layer", g == [("KEY_NEXTSONG", 1), ("KEY_NEXTSONG", 0)], g)
    send((K, e.BTN_RIGHT, 1)); send((K, e.BTN_SIDE, 0)); send((K, e.BTN_RIGHT, 0)); g = drain()
    check("release matches press even after leaving layer", g == [("KEY_ESC", 1), ("KEY_ESC", 0)], g)
    send((R, e.REL_WHEEL, 1), (R, e.REL_WHEEL_HI_RES, 120)); g = drain()
    check("wheel up -> volume outside layer", g == [("KEY_VOLUMEUP", 1), ("KEY_VOLUMEUP", 0)], g)
    # macros
    send((K, e.BTN_MIDDLE, 1)); send((K, e.BTN_MIDDLE, 0)); g = drain(0.3)
    check("macro once: ctrl+c, wait, a", g == [("KEY_LEFTCTRL", 1), ("KEY_C", 1), ("KEY_C", 0),
                                              ("KEY_LEFTCTRL", 0), ("KEY_A", 1), ("KEY_A", 0)], g)
    send((K, e.BTN_SIDE, 1)); drain()
    send((K, e.BTN_LEFT, 1)); time.sleep(0.5); send((K, e.BTN_LEFT, 0)); g = drain(0.2)
    clicks = sum(1 for n, v in g if n == "BTN_LEFT" and v == 1)
    check(f"rapid-fire while held: ~10 clicks in 0.5 s (got {clicks}), ends released",
          8 <= clicks <= 13 and g[-1] == ("BTN_LEFT", 0), g)
    time.sleep(0.2)
    check("rapid-fire stops on release", drain() == [])
    send((K, e.BTN_SIDE, 0)); drain()
    h.write_profile({"BTN_MIDDLE": {"type": "macro", "mode": "toggle", "steps": [
        {"op": "down", "keys": ["KEY_W"]}, {"op": "wait", "ms": 1000}]}})
    time.sleep(1.5); drain()
    send((K, e.BTN_MIDDLE, 1)); send((K, e.BTN_MIDDLE, 0)); g = drain(0.3)
    check("toggle macro holds W", g == [("KEY_W", 1)], g)
    send((K, e.BTN_MIDDLE, 1)); send((K, e.BTN_MIDDLE, 0)); g = drain(0.3)
    check("second press stops it and releases W", g == [("KEY_W", 0)], g)
    send((K, e.BTN_MIDDLE, 1)); send((K, e.BTN_MIDDLE, 0)); drain(0.3)
    h.write_profile({"BTN_SIDE": {"type": "keys", "keys": ["KEY_A"]}})
    time.sleep(1.5)
    g = drain()
    check("profile change while a macro holds W releases it", ("KEY_W", 0) in g, g)
finally:
    log = h.stop()
check("grabbed once (maps swap in place)", log.count("grabbed ") == 1, log)
check.finish()
