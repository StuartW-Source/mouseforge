"""Remap engine end to end: every basic action type through the real service process."""

import time

from _common import Checker
from evdev import ecodes as e
from remap_harness import Harness

K, R = e.EV_KEY, e.EV_REL
check = Checker()
h = Harness({"BTN_SIDE": {"type": "keys", "keys": ["KEY_LEFTCTRL", "KEY_C"]},
             "BTN_EXTRA": {"type": "button", "button": "BTN_MIDDLE"},
             "BTN_RIGHT": {"type": "disabled"},
             "WHEEL_UP": {"type": "keys", "keys": ["KEY_VOLUMEUP"]},
             "BTN_MIDDLE": {"type": "scroll", "direction": "down"}})
try:
    def case(label, frames, expect):
        for f in frames:
            h.send(*f)
        got = h.drain()
        check(label, got == expect, f"got {got}\n     expected {expect}")

    case("motion passes through", [[(R, e.REL_X, 5), (R, e.REL_Y, -3)]], [("REL_X", 5), ("REL_Y", -3)])
    case("side -> Ctrl+C", [[(K, e.BTN_SIDE, 1)], [(K, e.BTN_SIDE, 0)]],
         [("KEY_LEFTCTRL", 1), ("KEY_C", 1), ("KEY_C", 0), ("KEY_LEFTCTRL", 0)])
    case("extra -> middle", [[(K, e.BTN_EXTRA, 1)], [(K, e.BTN_EXTRA, 0)]], [("BTN_MIDDLE", 1), ("BTN_MIDDLE", 0)])
    case("right disabled", [[(K, e.BTN_RIGHT, 1)], [(K, e.BTN_RIGHT, 0)]], [])
    case("left unchanged", [[(K, e.BTN_LEFT, 1)], [(K, e.BTN_LEFT, 0)]], [("BTN_LEFT", 1), ("BTN_LEFT", 0)])
    case("wheel up -> volume (hi-res dropped)", [[(R, e.REL_WHEEL, 1), (R, e.REL_WHEEL_HI_RES, 120)]],
         [("KEY_VOLUMEUP", 1), ("KEY_VOLUMEUP", 0)])
    case("wheel down passes through", [[(R, e.REL_WHEEL, -1), (R, e.REL_WHEEL_HI_RES, -120)]],
         [("REL_WHEEL", -1), ("REL_WHEEL_HI_RES", -120)])
    case("middle -> scroll down", [[(K, e.BTN_MIDDLE, 1)], [(K, e.BTN_MIDDLE, 0)]],
         [("REL_WHEEL", -1), ("REL_WHEEL_HI_RES", -120)])
    case("motion + mapped button in one frame", [[(R, e.REL_X, 2), (K, e.BTN_EXTRA, 1)], [(K, e.BTN_EXTRA, 0)]],
         [("REL_X", 2), ("BTN_MIDDLE", 1), ("BTN_MIDDLE", 0)])
    # hold extra (-> middle), swap the map live, then release: nothing may stay pressed
    h.send((K, e.BTN_EXTRA, 1))
    time.sleep(0.1)
    h.write_profile({"BTN_SIDE": {"type": "keys", "keys": ["KEY_A"]}})
    time.sleep(1.5)
    case("live map swap releases held output", [[(K, e.BTN_EXTRA, 0)]], [("BTN_MIDDLE", 1), ("BTN_MIDDLE", 0)])
    case("new map active without re-grab", [[(K, e.BTN_SIDE, 1)], [(K, e.BTN_SIDE, 0)],
                                            [(K, e.BTN_RIGHT, 1)], [(K, e.BTN_RIGHT, 0)]],
         [("KEY_A", 1), ("KEY_A", 0), ("BTN_RIGHT", 1), ("BTN_RIGHT", 0)])
finally:
    log = h.stop()
check("grabbed exactly once", log.count("grabbed ") == 1, log)
check.finish()
