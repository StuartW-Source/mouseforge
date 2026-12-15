"""Software button-remapping daemon (works with any mouse).

For each connected mouse whose active profile remaps something, the daemon grabs the
mouse's evdev pointer node(s) so the desktop no longer sees them directly, and re-emits
everything through a virtual uinput device ("MouseForge: <name>"), changing the remapped
buttons on the way through. Mice with no remaps aren't touched at all.

It watches ~/.config/mouseforge/active.json and the profile files, so switching profiles from
the GUI, CLI or tray takes effect at once. New and removed mice are noticed through inotify on
/dev/input. With no mouse movement the service sleeps: it only wakes for input, a config change, a
plugged/unplugged device, a focus change or a signal (plus a once-a-minute KWin script check).

Needs read access to /dev/input/event* (the `input` group) and write access to /dev/uinput.
"""

from __future__ import annotations

import logging
import os
import select
import signal
import struct
import subprocess
import threading
import time

from .. import appbuttons, apps, autoswitch, chords, devices, focus, osd, paths, profiles, steam, watch

log = logging.getLogger("mouseforge.remap")

VIRTUAL_PREFIX = "MouseForge: "


def _ec():
    from evdev import ecodes
    return ecodes


# struct input_event on 64-bit Linux: timeval (2 x long), type u16, code u16, value s32 = 24 bytes
EVENT = struct.Struct("llHHi")
EV_SIZE = EVENT.size
READ_SIZE = EV_SIZE * 512
EV_SYN, EV_KEY, EV_REL = 0x00, 0x01, 0x02
SYN_REPORT, SYN_DROPPED = 0x00, 0x03
REL_X, REL_Y = 0x00, 0x01
REL_HWHEEL, REL_WHEEL, REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES = 0x06, 0x08, 0x0B, 0x0C
_TYPE_KEY, _TYPE_REL = b"\x01", b"\x02"


def grab_nodes(mouse, profile: dict) -> list:
    """Event nodes to grab: the pointer/button nodes, plus any other node of the same mouse that sends a
    remapped code (MMO side buttons often arrive as number keys on the mouse's keyboard interface)."""
    from .. import devices as _d
    names = (set(profile.get("buttons") or {}) | set(profile.get("buttons_shift") or {}) | appbuttons.names(profile)
             | chords.names(profile.get("chords")))
    codes = {c for c in map(_d.code_of, names) if c is not None}
    return [e for e in mouse.events if e.is_pointer or e.mouse_buttons or (codes & e.keys)]


def motion_of(profile: dict | None) -> dict:
    from .. import motion
    return motion.clean((profile or {}).get("motion"))


def wants_session(profile: dict | None) -> bool:
    """Does this profile need the mouse grabbed (remaps, or motion scaling)?"""
    from .. import motion
    return bool(profile and (profile.get("buttons") or profile.get("buttons_shift") or profile.get("app_buttons")
                             or chords.clean(profile.get("chords")) or motion.clean(profile.get("motion"))))


class Session:
    """One grabbed physical mouse and its virtual twin.

    Hot path: raw evdev bytes are read in batches. A batch with no remapped input in it (the
    usual case: pointer motion) is written to the virtual device unchanged in a single syscall;
    only batches containing a remapped button/wheel are decoded event by event.
    """

    def __init__(self, mouse, profile: dict, worker):
        import evdev
        ec = _ec()
        self.mouse = mouse
        self.profile = profile
        self.worker = worker  # callable(fn) -> runs fn off the event loop
        self.held: dict[str, list[int]] = {}   # source -> key codes we're holding down for it
        self.devs: list = []
        self.out = bytearray()

        nodes = grab_nodes(mouse, profile)
        self.node_paths = tuple(sorted(n.path for n in nodes))
        rels: set[int] = set()
        try:
            for n in nodes:
                d = evdev.InputDevice(n.path)
                self.devs.append(d)
                rels |= set(d.capabilities().get(ec.EV_REL, []))
            keys = [c for c in ec.keys if isinstance(c, int) and (1 <= c <= 0x2FF)]
            caps = {
                ec.EV_KEY: sorted(set(keys)),
                ec.EV_REL: sorted(rels | {ec.REL_X, ec.REL_Y, ec.REL_WHEEL, ec.REL_HWHEEL,
                                          ec.REL_WHEEL_HI_RES, ec.REL_HWHEEL_HI_RES}),
            }
            self.ui = evdev.UInput(caps, name=VIRTUAL_PREFIX + mouse.name,
                                   vendor=mouse.vendor, product=mouse.product, version=0x1, bustype=ec.BUS_USB)
            for d in self.devs:
                d.grab()
        except BaseException:
            for d in self.devs:   # don't leak half-grabbed devices on failure
                try:
                    d.ungrab()
                except OSError:
                    pass
                d.close()
            if getattr(self, "ui", None):
                self.ui.close()
            raise
        self.ui_fd = self.ui.fd
        self.pressed: dict[str, dict | None] = {}   # source -> action it was pressed with (None = passthrough)
        self.macros: dict[str, "MacroRunner"] = {}
        self.snipers: dict[str, float] = {}         # source -> slow-down factor while held (or toggled on)
        self.lock_down_at: float | None = None      # click lock: when the left button went down
        self.locked = False                         # click lock: left button held for you
        self.dwell_at: float | None = None          # dwell click: when it's due (pointer stopped moving)
        self.dwell_moved = 0                        # dwell click: travel since the last click
        self.down: set[int] = set()                 # dwell click: physical buttons down right now
        self.sniper_acc = {REL_X: 0.0, REL_Y: 0.0}  # sub-pixel remainders while sniping
        self.gestures: dict[str, list[int]] = {}    # source -> [dx, dy] moved while its gesture button is held
        self.pending: dict[str, tuple] = {}         # tap/hold source -> (action, deadline): not decided yet
        self.holding: set[str] = set()              # tap/hold sources whose hold action is active
        self.schedule = lambda when: None           # the daemon sets this: wake the loop at `when`
        self.layer = 0
        self.chords: dict[str, list] = {}           # button -> [(partner, chord key, action, ms)]
        self.chord_wait: dict[str, float] = {}      # chord button pressed, partner not yet: src -> deadline
        self.chord_on: dict[str, tuple] = {}        # chord key -> (action, its two buttons) while it's down
        self.chord_owner: dict[str, str] = {}       # button -> chord key it's part of right now
        self.set_chords(profile.get("chords"))
        self.set_map(profile.get("buttons", {}), profile.get("buttons_shift", {}))
        self.set_motion(profile.get("motion"))
        log.info("grabbed %s (%s) with %d mapping(s): %s", mouse.name, ", ".join(d.path for d in self.devs),
                 len(self.map), ", ".join(self.map))
        self.worker(self._apply_pointer_to_virtual)

    def ui_alive(self) -> bool:
        try:
            os.fstat(self.ui_fd)
            return True
        except OSError:
            return False

    def set_map(self, mapping: dict, shift_mapping: dict | None = None):
        """Swap the button maps in place (no re-grab, so profile switches don't glitch input)."""
        if getattr(self, "held", None) is not None:
            self.reset_outputs()
        self.map = dict(mapping)
        self.shift_map = {k: v for k, v in (shift_mapping or {}).items() if not _actions().is_layer(v)}
        names = set(self.map) | set(self.shift_map) | set(self.chords)
        self.watched = {}
        for name in names:
            code = devices.code_of(name)
            if code is not None:
                self.watched[code] = name
        self.wheel_v = bool({"WHEEL_UP", "WHEEL_DOWN"} & names)
        self.wheel_h = bool({"WHEEL_LEFT", "WHEEL_RIGHT"} & names)

    def set_chords(self, chord_list):
        """Load the profile's chords (call set_map afterwards so their buttons are watched)."""
        self.chord_list = chords.clean(chord_list)
        self.chords = {}
        for c in self.chord_list:
            a, b = c["buttons"]
            k = f"chord:{a}+{b}"
            ms = c.get("ms", chords.CHORD_MS) / 1000
            self.chords.setdefault(a, []).append((b, k, c["action"], ms))
            self.chords.setdefault(b, []).append((a, k, c["action"], ms))

    def set_motion(self, motion_settings: dict | None):
        from .. import motion
        m = motion.full(motion_settings)
        self.gain = float(m["sensitivity"])
        self.scroll_gain = float(m["scroll"])
        self.scaling = self.gain != 1.0 or self.scroll_gain != 1.0
        self.motion_acc = {}   # code -> sub-unit remainder
        self.click_lock = int(m["click_lock"]) / 1000
        self.dwell = int(m["dwell"]) / 1000
        if not self.dwell:
            self.dwell_at, self.dwell_moved = None, 0

    def _scaled(self, code: int, value: int, factor: float):
        """value * factor, carrying the fraction to the next event so slow movement isn't lost."""
        acc = self.motion_acc.get(code, 0.0) + value * factor
        whole = int(acc)
        self.motion_acc[code] = acc - whole
        if whole:
            self.out += EVENT.pack(0, 0, EV_REL, code, whole)

    def reset_outputs(self):
        """Release everything we're holding, stop macros, and drop sniper/layer state."""
        for m in list(self.macros.values()):
            m.stop()
        self.macros.clear()
        out = bytearray()
        for codes in self.held.values():
            for c in reversed(codes):
                out += EVENT.pack(0, 0, EV_KEY, c, 0)
        out += EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0)
        self.held.clear()
        self.pressed.clear()
        self.snipers.clear()
        self.gestures.clear()
        self.pending.clear()
        self.holding.clear()
        self.chord_wait.clear()
        self.chord_on.clear()
        self.chord_owner.clear()
        self.layer = 0
        self.locked, self.lock_down_at, self.dwell_at, self.dwell_moved = False, None, None, 0
        self.down.clear()
        try:
            os.write(self.ui_fd, out)
        except OSError:
            pass

    def close(self):
        self.reset_outputs()   # nothing may stay pressed on the virtual device
        for d in self.devs:
            try:
                d.ungrab()
            except OSError:
                pass
            try:
                d.close()
            except OSError:
                pass
        try:
            self.ui.close()
        except OSError:
            pass
        log.info("released %s", self.mouse.name)

    def _apply_pointer_to_virtual(self):
        """KWin treats the virtual device as a new mouse, so give it the profile's pointer settings."""
        pointer = self.profile.get("pointer") or {}
        if not pointer:
            return
        from ..backends.desktop import HyprlandPointer, KdePointer, SwayPointer, XinputPointer, _desktop
        if _desktop() != "kde":
            # other desktops match devices by name: probe the twin like any other mouse
            import dataclasses
            twin = dataclasses.replace(self.mouse, name=VIRTUAL_PREFIX + self.mouse.name)
            for _ in range(20):
                time.sleep(0.25)
                for cls in (HyprlandPointer, SwayPointer, XinputPointer):
                    try:
                        b = cls.probe(twin)
                    except Exception:
                        b = None
                    if b:
                        try:
                            b.apply(pointer)
                            log.info("applied pointer settings to virtual device via %s", b.name)
                        except Exception as e:
                            log.warning("pointer settings on virtual device failed: %s", e)
                        return
            return
        for _ in range(20):
            time.sleep(0.25)
            for ev in sorted(devices.SYS_INPUT.glob("event*")):
                try:
                    name = (ev / "device" / "name").read_text().strip()
                except OSError:
                    continue
                if name == VIRTUAL_PREFIX + self.mouse.name:
                    b = KdePointer(self.mouse, [ev.name])
                    if b._get(ev.name, "name") is not None:
                        try:
                            b.apply(pointer, only_changed=True)
                            log.info("applied pointer settings to virtual device %s", ev.name)
                        except Exception as e:
                            log.warning("pointer settings on virtual device failed: %s", e)
                        return

    # -- event translation ----------------------------------------------------
    def lookup(self, src: str) -> dict | None:
        """Action for an input right now (the shift layer wins while it's held)."""
        if self.layer > 0 and src in self.shift_map:
            return self.shift_map[src]
        return self.map.get(src)

    def process(self, data: bytes):
        """Translate one batch of raw input_event structs and forward it to the virtual device."""
        types = data[16::EV_SIZE]          # low byte of each event's type
        if not ((self.watched or self.pending or self.chord_wait or self.click_lock or self.dwell)
                and _TYPE_KEY in types) and not (
                (self.snipers or self.gestures or self.wheel_v or self.wheel_h or self.scaling or self.dwell)
                and _TYPE_REL in types):
            os.write(self.ui_fd, data)     # fast path: nothing to translate in this batch
            return
        out = self.out = bytearray()
        mv = memoryview(data)
        factor = min(self.snipers.values()) if self.snipers else 1.0
        factor *= self.gain
        for i, (_s, _us, t, c, v) in enumerate(EVENT.iter_unpack(data)):
            raw = mv[i * EV_SIZE:(i + 1) * EV_SIZE]
            if self.pending and t == EV_KEY and v == 1 and self.watched.get(c) not in self.pending:
                self._resolve_holds()   # another button pressed while a tap/hold button is down: it's a hold
            if t == EV_KEY and c in self.watched:
                src = self.watched[c]
                if src in self.chords and self._chord_event(src, v):
                    continue
                if self.chord_wait and v == 1:
                    self._flush_chord_waits()    # an unrelated press: waiting buttons act normally first
                if v == 1:
                    self._press(src, raw)
                elif v == 0:
                    self._release(src, raw)
                elif not self.pressed.get(src):
                    out += raw                   # autorepeat of an unmapped press
                continue
            if self.chord_wait and t == EV_KEY and v == 1:
                self._flush_chord_waits()
            if t == EV_KEY and self.dwell and v != 2:
                if v:
                    self.down.add(c)
                    self.dwell_at, self.dwell_moved = None, 0   # a real click: wait for the pointer to move
                else:
                    self.down.discard(c)
            if t == EV_KEY and c == BTN_LEFT and (self.click_lock or self.locked):
                if not self._click_lock(v, raw):
                    continue
            if t == EV_REL:
                if self.dwell and c in (REL_X, REL_Y) and v:
                    self._dwell_moved(abs(v))
                if self.gestures and c in (REL_X, REL_Y):   # gesture held: the pointer stays put
                    i = 0 if c == REL_X else 1
                    for g in self.gestures.values():
                        g[i] += v
                    continue
                if factor != 1.0 and c in (REL_X, REL_Y):
                    acc = self.sniper_acc[c] + v * factor
                    whole = int(acc)
                    self.sniper_acc[c] = acc - whole
                    if whole:
                        out += EVENT.pack(0, 0, EV_REL, c, whole)
                    continue
                src = None
                if c in (REL_WHEEL, REL_WHEEL_HI_RES) and self.wheel_v:
                    src = "WHEEL_UP" if v > 0 else "WHEEL_DOWN"
                elif c in (REL_HWHEEL, REL_HWHEEL_HI_RES) and self.wheel_h:
                    src = "WHEEL_RIGHT" if v > 0 else "WHEEL_LEFT"
                action = self.lookup(src) if src else None
                if action:
                    if c in (REL_WHEEL, REL_HWHEEL):   # low-res = one notch per unit; hi-res duplicates dropped
                        for _ in range(abs(v)):
                            self._do(src, action, 1)
                            self._do(src, action, 0)
                    continue
                if self.scroll_gain != 1.0 and c in (REL_WHEEL, REL_HWHEEL, REL_WHEEL_HI_RES, REL_HWHEEL_HI_RES):
                    self._scaled(c, v, self.scroll_gain)
                    continue
            elif t == EV_SYN and c == SYN_DROPPED:
                continue
            out += raw
        if out:
            os.write(self.ui_fd, out)

    def _press(self, src: str, raw=None):
        action = self.lookup(src)
        self.pressed[src] = action   # remember: the release must undo exactly this
        if action:
            self._do(src, action, 1)
        else:
            self._passthrough(src, 1, raw)

    def _release(self, src: str, raw=None):
        action = self.pressed.pop(src, None)
        if action:
            self._do(src, action, 0)
        else:
            self._passthrough(src, 0, raw)

    def _passthrough(self, src: str, value: int, raw=None):
        if raw is not None:
            self.out += raw
            return
        code = devices.code_of(src)   # a delayed press: no original event to forward, so make one
        if code is not None:
            self._emit(EV_KEY, code, value)
            self._syn()

    # -- chords -------------------------------------------------------------------------------------
    def _chord_event(self, src: str, v: int) -> bool:
        """Handle a press/release of a button that's in a chord. True = consumed here."""
        if v == 2:   # autorepeat: swallow while waiting or chorded
            return src in self.chord_wait or src in self.chord_owner
        if v == 1:
            now = time.monotonic()
            for partner, k, action, _ms in self.chords[src]:
                if partner in self.chord_wait and k not in self.chord_on:
                    del self.chord_wait[partner]
                    self.chord_on[k] = (action, (src, partner))
                    self.chord_owner[src] = self.chord_owner[partner] = k
                    log.debug("%s: chord %s", self.mouse.name, k)
                    self._do(k, action, 1)
                    return True
            if self.chord_wait:
                self._flush_chord_waits()   # a different button first: those act normally
            ms = max(ms for _p, _k, _a, ms in self.chords[src])
            self.chord_wait[src] = now + ms
            self.schedule(now + ms)
            return True
        # release
        if src in self.chord_owner:
            k = self.chord_owner.pop(src)
            if k in self.chord_on:             # first of the two let go: the chord ends
                action, _pair = self.chord_on.pop(k)
                self._do(k, action, 0)
            return True
        if src in self.chord_wait:             # let go before a partner came: a normal click
            del self.chord_wait[src]
            self._press(src)
            self._release(src)
            return True
        return False                           # pressed before the chord was set up, etc.: normal

    def _flush_chord_waits(self, now: float | None = None):
        """Waiting chord buttons whose time is up (all, without `now`) do their own action."""
        for src, deadline in sorted(self.chord_wait.items(), key=lambda kv: kv[1]):
            if now is None or now >= deadline:
                del self.chord_wait[src]
                self._press(src)

    def _emit(self, t, c, v):
        self.out += EVENT.pack(0, 0, t, c, v)

    def _syn(self):
        self.out += EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0)

    def _do(self, src: str, action: dict, value: int):
        ec = _ec()
        t = action.get("type")
        if t == "disabled":
            return
        if t == "layer":
            self.layer = self.layer + 1 if value else max(0, self.layer - 1)
            if value and self.layer == 1:
                self.worker(lambda: osd.show("layer", "Shift layer", self.mouse.label))
        elif t == "sniper" and action.get("toggle"):
            if value:   # press: flip precision mode; the release does nothing
                key = src + ":toggle"
                if self.snipers.pop(key, None) is not None:
                    if not self.snipers:
                        self.sniper_acc = {REL_X: 0.0, REL_Y: 0.0}
                    self.worker(lambda: osd.show("sniper", "Precision off", self.mouse.label))
                else:
                    self.snipers[key] = max(0.05, min(0.95, float(action.get("factor", 0.3))))
                    pct = round(self.snipers[key] * 100)
                    self.worker(lambda: osd.show("sniper", f"Precision on ({pct}%)", self.mouse.label))
        elif t == "sniper":
            if value:
                self.snipers[src] = max(0.05, min(0.95, float(action.get("factor", 0.3))))
                pct = round(self.snipers[src] * 100)
                self.worker(lambda: osd.show("sniper", f"Sniper {pct}%", self.mouse.label))
            else:
                self.snipers.pop(src, None)
                if not self.snipers:
                    self.sniper_acc = {REL_X: 0.0, REL_Y: 0.0}
        elif t == "taphold":
            if value:
                deadline = time.monotonic() + max(80, min(1000, int(action.get("ms", TAPHOLD_MS)))) / 1000
                self.pending[src] = (action, deadline)
                self.schedule(deadline)
            elif src in self.pending:             # released in time: a tap
                self.pending.pop(src)
                self._run_part(src, "tap", action.get("tap"), 1)
                self._run_part(src, "tap", action.get("tap"), 0)
            elif src in self.holding:
                self.holding.discard(src)
                self._run_part(src, "hold", action.get("hold"), 0)
        elif t == "gesture":
            if value:
                self.gestures[src] = [0, 0]
            elif src in self.gestures:
                dx, dy = self.gestures.pop(src)
                self._finish_gesture(src, action, dx, dy)
        elif t == "macro":
            mode = action.get("mode", "once")
            running = self.macros.get(src)
            if value:
                if mode == "toggle" and running and running.is_alive():
                    running.stop()
                    self.macros.pop(src, None)
                elif not (running and running.is_alive()):
                    m = MacroRunner(self.ui_fd, action.get("steps", []), repeat=mode in ("repeat", "toggle"))
                    self.macros[src] = m
                    m.start()
            elif mode == "repeat" and running:
                running.stop()
                self.macros.pop(src, None)
        elif t == "button":
            if value:
                code = getattr(ec, action.get("button", ""), None)
                if code is None:
                    return
                self._emit(EV_KEY, code, 1)
                self.held[src] = [code]
            else:
                for c in self.held.pop(src, []):
                    self._emit(EV_KEY, c, 0)
            self._syn()
        elif t == "keys":
            if value:
                codes = [getattr(ec, k) for k in action.get("keys", []) if hasattr(ec, k)]
                for c in codes:
                    self._emit(EV_KEY, c, 1)
                self.held[src] = codes
            else:
                for c in reversed(self.held.pop(src, [])):
                    self._emit(EV_KEY, c, 0)
            self._syn()
        elif t == "scroll" and value:
            d = action.get("direction", "up")
            if d in ("up", "down"):
                s = 1 if d == "up" else -1
                self._emit(EV_REL, REL_WHEEL, s)
                self._emit(EV_REL, REL_WHEEL_HI_RES, 120 * s)
            else:
                s = 1 if d == "right" else -1
                self._emit(EV_REL, REL_HWHEEL, s)
                self._emit(EV_REL, REL_HWHEEL_HI_RES, 120 * s)
            self._syn()
        elif t == "command" and value:
            cmd = action.get("command", "").strip()
            if cmd:
                subprocess.Popen(cmd, shell=True, start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif t == "profile" and value:
            target = action.get("target", "next")
            self.worker(lambda: _switch_profile(self.mouse, target))
        elif t == "dpi" and value:
            target = str(action.get("target", "next"))
            self.worker(lambda: _change_dpi(self.mouse, target))


    def _run_part(self, src: str, which: str, sub: dict | None, value: int):
        """One half of a tap/hold button. No action (or "default") = the button's own press/release."""
        if not sub or sub.get("type") == "default":
            code = devices.code_of(src)
            if code is not None and src.startswith(("BTN_", "KEY_")):
                self._emit(EV_KEY, code, value)
                self._syn()
            return
        if sub.get("type") in ("taphold", "gesture"):
            return
        self._do(f"{src}:{which}", sub, value)

    def _resolve_holds(self, now: float | None = None):
        """Turn pending tap/hold presses into holds: all of them, or (with `now`) those past their time."""
        for src, (action, deadline) in list(self.pending.items()):
            if now is None or now >= deadline:
                del self.pending[src]
                self.holding.add(src)
                self._run_part(src, "hold", action.get("hold"), 1)

    def next_deadline(self) -> float | None:
        due = [d for _a, d in self.pending.values()] + list(self.chord_wait.values())
        if self.dwell_at is not None:
            due.append(self.dwell_at)
        return min(due, default=None)

    # -- accessibility: click lock and dwell click --------------------------------------------------
    def _click_lock(self, v: int, raw) -> bool:
        """The physical left button with click lock on. True = forward the event as it is."""
        if v == 2:
            return not self.locked
        if self.locked:
            if v == 0:   # the click that ends the lock: let go on release
                self.locked = False
                self.lock_down_at = None
                self.worker(lambda: osd.show("access", "Click lock off", self.mouse.label))
                return True
            return False   # press while locked: the button is already down
        if v == 1:
            self.lock_down_at = time.monotonic()
            return True
        held = time.monotonic() - (self.lock_down_at or time.monotonic())
        self.lock_down_at = None
        if self.click_lock and held >= self.click_lock:
            self.locked = True     # keep holding: swallow this release
            self.worker(lambda: osd.show("access", "Click lock on", self.mouse.label))
            return False
        return True

    def _dwell_moved(self, amount: int):
        if self.locked or self.down:
            return   # dragging: a dwell click would drop it
        self.dwell_moved += amount
        if self.dwell_moved >= DWELL_ARM:
            self.dwell_at = time.monotonic() + self.dwell
            self.schedule(self.dwell_at)

    def _dwell_click(self, now: float):
        if self.dwell_at is None or now < self.dwell_at:
            return
        self.dwell_at, self.dwell_moved = None, 0
        if self.locked or self.down or self.held or self.pressed:
            return   # something's held: don't click over it
        self._emit(EV_KEY, BTN_LEFT, 1); self._syn()
        self._emit(EV_KEY, BTN_LEFT, 0); self._syn()
        log.debug("%s: dwell click", self.mouse.name)

    def tick(self, now: float):
        """Called by the daemon's timer: holds whose time is up start now, and chord buttons whose
        partner never came act normally."""
        if not (self.pending or self.chord_wait or self.dwell_at is not None):
            return
        out = self.out = bytearray()
        self._resolve_holds(now)
        self._flush_chord_waits(now)
        self._dwell_click(now)
        if out:
            try:
                os.write(self.ui_fd, out)
            except OSError:
                pass

    def _finish_gesture(self, src: str, action: dict, dx: int, dy: int):
        """Released: run the action for the swipe direction, or the tap action if it barely moved."""
        from .actions import gesture_direction
        d = gesture_direction(dx, dy, int(action.get("threshold", GESTURE_THRESHOLD)))
        sub = action.get(d or "tap")
        if d:
            log.debug("%s: gesture %s (%d, %d)", self.mouse.name, d, dx, dy)
        if sub is None and not d:   # plain click: the button's normal job
            code = devices.code_of(src)
            if code is not None and src.startswith(("BTN_", "KEY_")):
                self._emit(EV_KEY, code, 1); self._syn()
                self._emit(EV_KEY, code, 0); self._syn()
            return
        if not sub or sub.get("type") in GESTURE_EXCLUDED:
            return
        key = f"{src}:{d or 'tap'}"
        self._do(key, sub, 1)
        self._do(key, sub, 0)


TAPHOLD_MS = 200                            # held longer than this = hold
GESTURE_THRESHOLD = 60                      # counts of travel before a press counts as a swipe
GESTURE_EXCLUDED = {"gesture", "layer", "sniper", "default", "taphold"}
DWELL_ARM = 6                               # counts of travel before a stop counts (ignores sensor jitter)
BTN_LEFT = 0x110


def _actions():
    from . import actions
    return actions


class MacroRunner(threading.Thread):
    """Plays macro steps on the virtual device without blocking input. Stopping releases every
    key the macro is holding."""

    TAP_HOLD = 0.008     # seconds between a tap's press and release, so every app registers it
    MIN_LOOP = 0.010     # a repeating macro with no waits still yields this long per pass

    def __init__(self, fd: int, steps: list[dict], repeat: bool):
        super().__init__(daemon=True, name="macro")
        ec = _ec()
        self.fd, self.repeat = fd, repeat
        self.halt = threading.Event()
        self.down: list[int] = []
        self.steps = []
        for st in steps:
            if st.get("op") == "wait":
                self.steps.append(("wait", max(1, int(st.get("ms", 1))) / 1000))
            else:
                codes = [getattr(ec, k) for k in st.get("keys", []) if hasattr(ec, k)]
                if codes:
                    self.steps.append((st.get("op", "tap"), codes))

    def _send(self, pairs):
        buf = bytearray()
        for code, val in pairs:
            buf += EVENT.pack(0, 0, EV_KEY, code, val)
        buf += EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0)
        os.write(self.fd, buf)

    def run(self):
        try:
            while not self.halt.is_set():
                waited = False
                for op, arg in self.steps:
                    if self.halt.is_set():
                        break
                    if op == "wait":
                        waited = True
                        if self.halt.wait(arg):
                            break
                    elif op == "down":
                        self._send([(c, 1) for c in arg])
                        self.down += [c for c in arg if c not in self.down]
                    elif op == "up":
                        self._send([(c, 0) for c in reversed(arg)])
                        self.down = [c for c in self.down if c not in arg]
                    else:   # tap
                        self._send([(c, 1) for c in arg])
                        self.halt.wait(self.TAP_HOLD)
                        self._send([(c, 0) for c in reversed(arg)])
                if not self.repeat:
                    break
                if not waited and self.halt.wait(self.MIN_LOOP):
                    break
        except OSError:
            pass   # virtual device went away
        finally:
            self.release_all()

    def release_all(self):
        if self.down:
            try:
                self._send([(c, 0) for c in reversed(self.down)])
            except OSError:
                pass
            self.down = []

    def stop(self):
        self.halt.set()


def restore_session_settings():
    """Desktops whose settings don't survive logout (Hyprland, Sway, X11): re-apply each
    mouse's active profile pointer settings when the service starts with the session."""
    from ..backends import context_for
    for m in devices.detect():
        name = profiles.get_active(m.id)
        if not name:
            continue
        try:
            ctx = context_for(m)
            if ctx.pointer and not ctx.pointer.persistent:
                data = profiles.load(m.id, name) or {}
                if data.get("pointer"):
                    ctx.pointer.apply(data["pointer"])
                    log.info("restored pointer settings of '%s' for %s (%s)", name, m.name, ctx.pointer.name)
        except Exception as e:
            log.warning("restoring pointer settings for %s failed: %s", m.name, e)


def _switch_profile(mouse, target: str):
    from ..backends import context_for
    if target in ("next", "prev"):
        name = profiles.neighbour(mouse.id, 1 if target == "next" else -1)
    else:
        name = target
    if not name:
        return
    try:
        ctx = context_for(mouse)
        profiles.apply(ctx, name)
        osd.show("profile", f"Profile: {name}", mouse.label)
        log.info("switched %s to profile %s", mouse.name, name)
    except Exception as e:
        log.error("profile switch failed: %s", e)
        osd.show("error", "Profile switch failed", str(e), force=True)


def _change_dpi(mouse, target: str):
    from ..backends import context_for
    ctx = context_for(mouse)
    hw = ctx.hardware
    if not hw or "active_stage" not in hw.cap_map():
        osd.show("error", "DPI change unavailable", "No hardware driver for this mouse", force=True)
        return
    st = hw.read()
    stages = st.get("dpi_stages") or []
    n = len(stages) or 1
    cur = int(st.get("active_stage", 1))
    if target == "next":
        new = cur % n + 1
    elif target == "prev":
        new = (cur - 2) % n + 1
    else:
        new = max(1, min(n, int(target)))
    try:
        hw.apply({"active_stage": new})
        dpi = stages[new - 1]["dpi"] if stages else "?"
        osd.show("dpi", f"{dpi} DPI", f"Stage {new} of {n}")
    except Exception as e:
        log.error("DPI change failed: %s", e)


class BatteryRecorder(threading.Thread):
    """Records each wireless mouse's battery every few minutes, for the history graph and time-left estimate."""

    INTERVAL = 300
    START_DELAY = 20   # let the session settle first

    def __init__(self, mice_fn):
        super().__init__(daemon=True, name="battery-recorder")
        self.mice_fn = mice_fn
        self.halt = threading.Event()
        self.ctx: dict[str, tuple] = {}   # group -> (mouse id, DeviceContext)

    def run(self):
        from .. import battery_history
        from ..backends import context_for
        self.halt.wait(self.START_DELAY)
        while not self.halt.is_set():
            mice = list(self.mice_fn())
            groups = {m.group for m in mice}
            for g in list(self.ctx):
                if g not in groups:
                    del self.ctx[g]
            for m in mice:
                try:
                    if self.ctx.get(m.group, (None,))[0] != m.id:
                        self.ctx[m.group] = (m.id, context_for(m))
                    battery_history.record(m.id, self.ctx[m.group][1].battery())
                except Exception as e:
                    log.debug("battery reading for %s failed: %s", m.name, e)
            self.halt.wait(self.INTERVAL)


class FocusListener(threading.Thread):
    """Owns org.mouseforge.Daemon on the session bus; KWin's script calls WindowActivated on it."""

    def __init__(self, on_focus):
        super().__init__(daemon=True, name="focus-listener")
        self.on_focus = on_focus

    def run(self):
        from gi.repository import Gio, GLib
        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        loop = GLib.MainLoop.new(ctx, False)
        node = Gio.DBusNodeInfo.new_for_xml(autoswitch.DBUS_XML)

        def on_call(_conn, _sender, _path, _iface, method, params, inv):
            inv.return_value(None)
            if method in ("WindowActivated", "WindowFocused"):
                try:
                    self.on_focus(*params.unpack())
                except Exception as e:  # never let a handler error reach KWin
                    log.error("focus handler: %s", e)

        def on_bus(conn, _name):
            conn.register_object(autoswitch.DBUS_PATH, node.interfaces[0], on_call, None, None)

        def on_name(_conn, name):
            log.info("listening for window focus on %s", name)

        def on_lost(_conn, name):
            log.warning("could not own %s (another MouseForge daemon running?); per-app switching disabled",
                        name)

        Gio.bus_own_name(Gio.BusType.SESSION, autoswitch.DBUS_NAME, Gio.BusNameOwnerFlags.NONE,
                         on_bus, on_name, on_lost)
        loop.run()


class AutoSwitcher(threading.Thread):
    """Applies per-app profile switches one at a time; if focus changes again mid-switch,
    only the newest target per mouse is applied."""

    def __init__(self):
        super().__init__(daemon=True, name="autoswitch")
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.queue: dict[str, tuple] = {}   # mouse.group -> (mouse, profile, notify)
        self.in_flight: dict[str, str] = {}  # mouse.group -> profile being applied right now

    def request(self, mouse, profile: str, notify: bool):
        with self.lock:
            self.queue[mouse.group] = (mouse, profile, notify)
        self.wake.set()

    def intended(self, mouse) -> str:
        """The profile this mouse is on or is about to be on (queued/in-flight switches count)."""
        with self.lock:
            if mouse.group in self.queue:
                return self.queue[mouse.group][1]
            if mouse.group in self.in_flight:
                return self.in_flight[mouse.group]
        return profiles.get_active(mouse.id) or ""

    def run(self):
        from ..backends import context_for
        while True:
            self.wake.wait()
            self.wake.clear()
            while True:
                with self.lock:
                    if not self.queue:
                        break
                    group, (mouse, name, notify) = self.queue.popitem()
                    self.in_flight[group] = name
                try:
                    if (profiles.get_active(mouse.id) or "").lower() == name.lower():
                        continue
                    t = time.monotonic()
                    profiles.apply(context_for(mouse), name, only_changed=True)
                    if notify:
                        osd.show("profile", f"Profile: {name}", mouse.label)
                    log.info("auto-switched %s to '%s' (%.0f ms)", mouse.name, name, (time.monotonic() - t) * 1000)
                except Exception as e:
                    log.error("auto-switch to '%s' failed: %s", name, e)
                finally:
                    with self.lock:
                        self.in_flight.pop(group, None)


FOCUS_SETTLE = 0.3       # seconds a window must keep focus before we switch (alt-tab spam protection)
CONFIG_SETTLE = 0.05     # batch the burst of writes a profile switch makes
DEVICE_SETTLE = 0.5      # udev fixes permissions just after a node appears
FOCUS_CHECK = 60.0       # how often to make sure the KWin script survived a KWin restart
POLL_FALLBACK = 3.0      # without inotify, check for changes this often instead


class Daemon:
    def __init__(self):
        self.ep = select.epoll()
        self.fd_sessions: dict[int, Session] = {}   # grabbed input fd -> its session (the hot path's lookup)
        self.sessions: dict[str, Session] = {}     # mouse.group -> session
        self._wake_r, self._wake_w = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        self.watcher: watch.Watcher | None = None
        self.next_due = float("inf")                # earliest timed task; the loop sleeps until then
        self.config_due = self.devices_due = None
        self.next_focus_check = 0.0
        self.mice: list = []                        # last detect() result (refreshed on hotplug)
        self.seen_groups: set[str] | None = None    # mice present at the last scan (None = none yet)
        self.hw_events: dict[int, tuple] = {}       # hidraw fd -> (path, mouse, handler): changes made on the mouse
        self._busy_logged: dict[str, str] = {}      # group -> grabber already reported (avoid log spam)
        self.running = True
        self.focus_lock = threading.Lock()
        self.focus: tuple[str, str, str, str] | None = None   # class, resource name, title, Steam app id
        self.focus_at: float | None = None          # when focus last changed and hasn't been evaluated
        self.last_recorded = ""
        self.switcher = AutoSwitcher()
        self.focus_src: focus.Source | None = None
        self.focus_failed = False
        # For "go back to the previous profile": per mouse, the profile active before a rule
        # took over, and the profile that rule switched to.
        self.restore_to: dict[str, str] = {}
        self.rule_profile: dict[str, str] = {}
        # Last evaluated (window class, matched profile) per mouse: a title change in the same
        # window that doesn't change the outcome must not undo a manual profile switch.
        self.last_eval: dict[str, tuple] = {}
        self.applied_focus = None                   # focus the per-app button overrides were last worked out for

    # -- per-app switching ---------------------------------------------------
    def on_focus(self, cls: str, name: str, title: str, pid: int = 0):
        """Called from the D-Bus / focus-source thread (focus change or title change of the focused window).
        pid, where the desktop reports it, tells native Steam games apart (see steam.appid_for)."""
        if autoswitch.is_ignored(cls, name):
            return
        appid = steam.appid_for(cls, name, pid)
        with self.focus_lock:
            self.focus = (cls, name, title, appid)
            self.focus_at = time.monotonic()
        self.wake()
        if cls != self.last_recorded:   # title-only changes don't rewrite the recent list
            self.last_recorded = cls
            try:
                autoswitch.record_recent(cls, name, title, appid, apps.app_id_of(pid))
            except OSError:
                pass

    def _evaluate_focus(self):
        with self.focus_lock:
            focus, self.focus_at = self.focus, None
        if not focus:
            return
        cls, name, title, appid = (tuple(focus) + ("",))[:4]
        label = cls or "(desktop / no window)"
        for m in self.mice:
            cfg = autoswitch.load(m.id)
            if not cfg.get("enabled"):
                continue
            g = m.group
            target = autoswitch.matching_profile(cfg, cls, name, title, appid)
            if self.last_eval.get(g) == (cls, target):
                continue   # same window, same outcome (e.g. only its title changed)
            self.last_eval[g] = (cls, target)
            current = self.switcher.intended(m)
            if target:
                # entering a matched app: remember where to come back to
                if g not in self.restore_to and current.lower() != target.lower():
                    self.restore_to[g] = current
                self.rule_profile[g] = target
            else:
                default = cfg.get("default")
                if default == autoswitch.KEEP:
                    self.restore_to.pop(g, None)
                    continue
                if default:
                    target = default
                    self.restore_to.pop(g, None)
                else:
                    prev = self.restore_to.pop(g, None)
                    by_rule = self.rule_profile.pop(g, None)
                    if not prev:
                        continue
                    if by_rule and current.lower() != by_rule.lower():
                        log.info("profile was changed by hand to '%s'; not switching back", current)
                        continue
                    target = prev
            names = {n.lower(): n for n in profiles.list_profiles(m.id)}
            if target.lower() not in names:
                log.warning("per-app switching: profile '%s' doesn't exist", target)
                continue
            if current.lower() != target.lower():
                log.info("focus %s (%s) -> profile '%s' for %s", label, title[:40], names[target.lower()], m.name)
                self.switcher.request(m, names[target.lower()], bool(cfg.get("notify", True)))

    def _sync_focus_source(self):
        """Start/stop the desktop's focused-window watcher to match whether any rules are on."""
        if autoswitch.any_enabled() or self.wants_focus():
            if self.focus_src and self.focus_src.alive():
                return
            src = focus.make_source(self.on_focus)
            if src is None:
                if not self.focus_failed:
                    log.warning("per-app switching unavailable: %s", focus.support()[1])
                self.focus_failed = True
                return
            if src.start():
                self.focus_src, self.focus_failed = src, False
                log.info("watching the focused window via %s", focus.support()[1])
            elif not self.focus_failed:
                self.focus_failed = True
                log.warning("could not start the focus watcher (%s): %s", focus.support()[1], autoswitch.LAST_ERROR)
        elif self.focus_src:
            self.focus_src.stop()
            self.focus_src = None
            log.info("per-app switching off, focus watcher stopped")

    @staticmethod
    def _worker(fn):
        threading.Thread(target=fn, daemon=True).start()

    @staticmethod
    def _mtime(path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    def _config_mtime(self) -> float:
        newest = max(self._mtime(paths.ACTIVE_FILE), self._mtime(autoswitch.RULES_FILE))
        try:
            dirs = [d for d in paths.PROFILES_DIR.iterdir() if d.is_dir()]
        except OSError:
            return newest
        for d in dirs:   # directory mtimes catch new/deleted/renamed profiles
            newest = max(newest, self._mtime(d))
            for p in d.glob("*.json"):
                newest = max(newest, self._mtime(p))
        return newest

    def _desired(self) -> dict[str, tuple]:
        """group -> (mouse, profile) for every mouse whose active profile remaps buttons."""
        out = {}
        for m in self.mice:
            name = profiles.get_active(m.id)
            if not name:
                continue
            prof = profiles.load(m.id, name)
            if wants_session(prof):
                out[m.group] = (m, prof)
        return out

    def wake(self):
        """Interrupt the main loop's sleep (from any thread)."""
        try:
            os.write(self._wake_w, b"w")
        except (BlockingIOError, OSError):
            pass

    def sync(self, rescan: bool = True):
        if rescan or not self.mice:
            self.mice = devices.detect()
            self._sync_hw_events()
            self._connected_profiles()
        desired = self._desired()
        for group in list(self.sessions):
            s = self.sessions[group]
            if group not in desired:
                self._drop(group)
                continue
            m, prof = desired[group]
            nodes = tuple(sorted(e.path for e in grab_nodes(m, prof)))
            if nodes != s.node_paths or m.name != s.mouse.name:
                self._drop(group)          # device re-enumerated: re-grab below
                continue
            shift = {k: v for k, v in (prof.get("buttons_shift") or {}).items() if not _actions().is_layer(v)}
            eff = appbuttons.effective(prof, self._focus())
            new_chords = chords.clean(prof.get("chords"))
            if eff != s.map or shift != s.shift_map or new_chords != s.chord_list:
                s.set_chords(new_chords)
                s.set_map(eff, prof.get("buttons_shift", {}))
                log.info("%s: button map updated (%s%s)", m.name, ", ".join(s.map),
                         f"; shift layer: {', '.join(s.shift_map)}" if s.shift_map else "")
            if motion_of(prof) != motion_of(s.profile):
                s.set_motion(prof.get("motion"))
                log.info("%s: motion scaling %s", m.name, motion_of(prof) or "off")
            old_pointer = s.profile.get("pointer")
            s.profile = prof
            if prof.get("pointer") and prof.get("pointer") != old_pointer:
                self._worker(s._apply_pointer_to_virtual)
        for group, (m, prof) in desired.items():
            if group in self.sessions:
                continue
            try:
                s = Session(m, prof, self._worker)
            except PermissionError as e:
                log.error("permission denied for %s: %s (are you in the 'input' group, and can you write "
                          "/dev/uinput?)", m.name, e)
                continue
            except OSError as e:
                if e.errno == 16:   # EBUSY: someone else holds an exclusive grab
                    from .. import conflicts
                    who = conflicts.grabber_of(m) or "another program"
                    if self._busy_logged.get(group) != who:
                        self._busy_logged[group] = who
                        log.error("%s is exclusively grabbed by %s, so MouseForge's button remaps can't run on it. "
                                  "Stop that program (or remove this mouse from its config).", m.name, who)
                else:
                    log.error("could not set up %s: %s", m.name, e)
                continue
            self.sessions[group] = s
            s.schedule = self._session_due
            for d in s.devs:
                self.ep.register(d.fd, select.EPOLLIN)
                self.fd_sessions[d.fd] = s
            if prof.get("app_buttons"):
                s.set_map(appbuttons.effective(prof, self._focus()), prof.get("buttons_shift", {}))

    def _session_due(self, when: float):
        self.next_due = min(self.next_due, when)

    def _focus(self):
        with self.focus_lock:
            return self.focus

    def _apply_app_buttons(self):
        """Lay the focused app's button overrides over each mouse's map (instant, no re-grab)."""
        f = self._focus()
        if f == self.applied_focus:
            return
        self.applied_focus = f
        for s in self.sessions.values():
            if not s.profile.get("app_buttons"):
                continue
            eff = appbuttons.effective(s.profile, f)
            if eff != s.map:
                s.set_map(eff, s.profile.get("buttons_shift", {}))
                r = appbuttons.matching(s.profile.get("app_buttons"), f)
                log.info("%s: %s", s.mouse.name, f"buttons for {r['pattern']}" if r else "profile's own buttons")

    def wants_focus(self) -> bool:
        return any(s.profile.get("app_buttons") for s in self.sessions.values())

    def _connected_profiles(self):
        """Mice that just appeared (plugged in, or present when the service starts at login) load the
        profile chosen for "when this mouse is connected". Per-app rules still apply on top."""
        now_groups = {m.group for m in self.mice}
        new = now_groups - (self.seen_groups or set())
        self.seen_groups = now_groups
        for m in self.mice:
            if m.group not in new:
                continue
            name = autoswitch.load(m.id).get("on_connect")
            if not name:
                continue
            names = {n.lower(): n for n in profiles.list_profiles(m.id)}
            if name.lower() not in names:
                log.warning("%s connected: profile '%s' doesn't exist", m.name, name)
                continue
            g = m.group
            self.restore_to.pop(g, None)       # a fresh start: leaving a game goes back to this one
            self.rule_profile.pop(g, None)
            self.last_eval.pop(g, None)
            if self.switcher.intended(m).lower() != name.lower():
                log.info("%s connected -> profile '%s'", m.name, names[name.lower()])
                self.switcher.request(m, names[name.lower()], bool(autoswitch.load(m.id).get("notify", True)))
            with self.focus_lock:              # then let the focused app's rule (if any) win
                if self.focus is not None:
                    self.focus_at = time.monotonic() - FOCUS_SETTLE

    def _sync_hw_events(self):
        """Listen for changes made on the mouse itself (DPI button), so they get the on-screen display too."""
        from ..backends import HARDWARE_BACKENDS
        want = {}
        for m in self.mice:
            for cls in HARDWARE_BACKENDS:
                try:
                    src = cls.event_source(m)
                except Exception as e:
                    log.debug("event source of %s for %s: %s", cls.__name__, m.name, e)
                    src = None
                if src:
                    want[src[0]] = (m, src[1])
                    break
        for fd, (path, _m, _h) in list(self.hw_events.items()):
            if path not in want:
                self._close_hw_event(fd)
            else:
                self.hw_events[fd] = (path, *want.pop(path))   # same node: refresh the handler
        for path, (m, handler) in want.items():
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError as e:
                log.info("can't listen for on-mouse changes of %s (%s): %s", m.name, path, e)
                continue
            self.hw_events[fd] = (path, m, handler)
            self.ep.register(fd, select.EPOLLIN)
            log.info("%s: listening for on-mouse DPI changes on %s", m.name, path)

    def _close_hw_event(self, fd):
        self.hw_events.pop(fd, None)
        try:
            self.ep.unregister(fd)
        except OSError:
            pass
        os.close(fd)

    def _on_hw_event(self, fd):
        path, m, handler = self.hw_events[fd]
        try:
            data = os.read(fd, 64)
        except BlockingIOError:
            return
        except OSError:   # unplugged; hotplug handling re-adds it
            self._close_hw_event(fd)
            return
        try:
            ev = handler(data)
        except Exception as e:
            log.warning("%s: bad hardware event %s: %s", m.name, data.hex(" "), e)
            return
        if ev and ev.get("kind") == "dpi":
            n, stage = ev.get("stages") or 0, ev["stage"]
            detail = f"Stage {stage} of {n}" if 1 <= stage <= n else f"Stage {stage}"
            log.info("%s: DPI button -> %s DPI (%s)", m.name, ev["dpi"], detail.lower())
            self._worker(lambda: osd.show("dpi", f"{ev['dpi']} DPI", detail))

    def _drop(self, group):
        s = self.sessions.pop(group, None)
        if not s:
            return
        for d in s.devs:
            self.fd_sessions.pop(d.fd, None)
            try:
                self.ep.unregister(d.fd)
            except (KeyError, ValueError, OSError):
                pass
        s.close()

    # -- main loop -----------------------------------------------------------
    def _setup_watches(self):
        """inotify on the config folders and /dev/input: the loop then sleeps until something changes."""
        try:
            self.watcher = watch.Watcher()
        except (OSError, AttributeError) as e:
            log.warning("inotify unavailable (%s); checking for changes every %.0f s instead", e, POLL_FALLBACK)
            return
        paths.PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        self.watcher.watch(paths.CONFIG_DIR, "config")      # active.json, app_rules.json (atomic renames)
        self.watcher.watch(paths.PROFILES_DIR, "profiles")  # new mouse folders
        self._watch_profile_dirs()
        self.watcher.watch("/dev/input", "devices", watch.IN_CREATE | watch.IN_DELETE | watch.IN_ATTRIB)
        self.ep.register(self.watcher.fd, select.EPOLLIN)

    def _watch_profile_dirs(self):
        if self.watcher:
            for d in paths.PROFILES_DIR.iterdir():
                if d.is_dir():
                    self.watcher.watch(d, "config")

    def _schedule(self):
        now = time.monotonic()
        due = [t for t in (self.config_due, self.devices_due, self.next_focus_check) if t is not None]
        with self.focus_lock:
            if self.focus_at is not None:
                due.append(self.focus_at + FOCUS_SETTLE)
        if self.watcher is None:
            due.append(self._next_poll)
        due += [d for d in (s.next_deadline() for s in self.sessions.values()) if d is not None]
        self.next_due = min(due) if due else float("inf")
        return now

    def _run_timers(self, now: float):
        for s in self.sessions.values():
            if s.pending or s.chord_wait or s.dwell_at is not None:
                s.tick(now)
        with self.focus_lock:
            focus_due = self.focus_at is not None and now - self.focus_at >= FOCUS_SETTLE
        if focus_due:
            self._evaluate_focus()
        if self.watcher is None and now >= self._next_poll:   # fallback: poll for changes
            self._next_poll = now + POLL_FALLBACK
            mt = self._config_mtime()
            if mt != self._last_mtime:
                self._last_mtime = mt
                self.config_due = now
            self.devices_due = now
        if self.devices_due is not None and now >= self.devices_due:
            self.devices_due = None
            self.sync(rescan=True)
        if self.config_due is not None and now >= self.config_due:
            self.config_due = None
            self._reload_config(now)
        if now >= self.next_focus_check:
            self.next_focus_check = now + FOCUS_CHECK
            self._sync_focus_source()

    def _reload_config(self, now: float):
        log.info("configuration changed, reloading")
        self._watch_profile_dirs()
        rules_mt = self._mtime(autoswitch.RULES_FILE)
        if rules_mt != self._last_rules_mtime:
            # rules edited: re-check the focused window against them. (Profile switches alone don't
            # trigger this, so a manual switch mid-game isn't undone.)
            self._last_rules_mtime = rules_mt
            self.last_eval.clear()
            with self.focus_lock:
                if self.focus:
                    self.focus_at = now - FOCUS_SETTLE
        self.sync(rescan=False)
        self._sync_focus_source()

    def _handle_input_error(self, fd: int, s: "Session"):
        """Slow path for the inlined read+process in run(): work out what went wrong and recover."""
        import sys
        err = sys.exc_info()[1]
        if isinstance(err, BlockingIOError):   # spurious wakeup, nothing to read
            return
        if isinstance(err, OSError):
            if not s.ui_alive():
                log.error("%s: writing to the virtual device failed (%s); releasing it", s.mouse.name, err)
            else:                                # ENODEV on the source: unplugged
                log.info("device gone: %s", s.mouse.name)
            self._drop(s.mouse.group)
            return
        # a bug in translation must never take the mouse down with it
        log.exception("%s: error translating input; passing it through unchanged", s.mouse.name)

    def run(self):
        signal.signal(signal.SIGTERM, lambda *_: self.stop())
        signal.signal(signal.SIGINT, lambda *_: self.stop())
        signal.signal(signal.SIGHUP, lambda *_: setattr(self, "config_due", 0.0))
        signal.set_wakeup_fd(self._wake_w)     # signals wake the sleeping loop
        self.ep.register(self._wake_r, select.EPOLLIN)
        log.info("MouseForge remap daemon started (pid %d)", os.getpid())
        self._last_mtime = self._config_mtime()
        self._last_rules_mtime = self._mtime(autoswitch.RULES_FILE)
        self._next_poll = time.monotonic() + POLL_FALLBACK
        self._setup_watches()
        self.sync()
        FocusListener(self.on_focus).start()
        BatteryRecorder(lambda: self.mice).start()
        self.switcher.start()
        self.next_focus_check = time.monotonic() + FOCUS_CHECK
        self._sync_focus_source()
        self._worker(restore_session_settings)
        sessions, wake_r = self.fd_sessions, self._wake_r
        watch_fd = self.watcher.fd if self.watcher else -1
        self._schedule()
        while self.running:
            wait = self.next_due - time.monotonic()
            events = self.ep.poll(-1 if wait == float("inf") else max(0.0, wait))
            resched = False
            for fd, _ev in events:
                s = sessions.get(fd)
                if s is not None:             # hot path: mouse input
                    try:
                        s.process(os.read(fd, READ_SIZE))
                    except Exception:         # rare: unplugged, spurious wakeup, translation error
                        self._handle_input_error(fd, s)
                elif fd == wake_r:            # signal, or a focus change from the D-Bus thread
                    try:
                        os.read(wake_r, 4096)
                    except BlockingIOError:
                        pass
                    self._apply_app_buttons()   # a focus change takes effect at once
                    resched = True
                elif fd in self.hw_events:    # the mouse announced a change made on it (DPI button)
                    self._on_hw_event(fd)
                elif fd == watch_fd:
                    changed = self.watcher.read()
                    now = time.monotonic()
                    if changed & {"config", "profiles"}:
                        self.config_due = now + CONFIG_SETTLE
                    if "devices" in changed:
                        self.devices_due = now + DEVICE_SETTLE
                    resched = True
            if resched:
                self._schedule()
            if time.monotonic() >= self.next_due:
                self._run_timers(time.monotonic())
                self._schedule()
        for g in list(self.sessions):
            self._drop(g)
        for fd in list(self.hw_events):
            self._close_hw_event(fd)
        if self.focus_src:
            self.focus_src.stop()
        log.info("stopped")

    def stop(self):
        self.running = False


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        import evdev  # noqa
    except ImportError:
        log.error("python-evdev is required (sudo pacman -S python-evdev)")
        return 1
    try:
        # Import GLib/Gio (and PyGObject's overrides) once, before any threads start: importing them
        # concurrently from two threads can leave GLib.Variant half-initialised.
        from gi.repository import Gio, GLib  # noqa: F401
        GLib.Variant("(s)", ("",))
    except Exception as e:
        log.warning("PyGObject unavailable (%s); per-app switching and KDE settings won't work", e)
    if not os.access("/dev/uinput", os.W_OK):
        log.error("/dev/uinput is not writable; run install.sh to add the udev rule")
        return 1
    Daemon().run()
    return 0
