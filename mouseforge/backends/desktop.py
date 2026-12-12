"""Desktop / libinput pointer settings: speed (sensitivity), acceleration, scrolling, handedness.

Works for every mouse, whether or not its hardware can be configured.
- KDE Plasma (Wayland): live via KWin's D-Bus InputDevice objects, persisted to kcminputrc.
- GNOME / Budgie / Pantheon / Cinnamon: gsettings (these apply to all mice, a desktop limitation).
- Hyprland: hyprctl, per device. Sway: swaymsg, per device. Any X11 desktop: xinput.
Backends with persistent = False only change the running session; the active profile is
re-applied at login.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

from .base import Backend, BackendError, Capability, WriteOnlyState

KWIN = "org.kde.KWin"
KWIN_DEV_PREFIX = "/org/kde/KWin/InputDevice/"
IF_KWIN_DEV = "org.kde.KWin.InputDevice"


TWIN_PREFIX = "MouseForge: "   # the remap service's virtual mouse (see remap/daemon.py)


def _names(mouse) -> tuple[str, str]:
    """The mouse's own name and its remap twin's. While buttons are remapped the desktop only sees the
    twin, so pointer settings go to both."""
    return mouse.name, TWIN_PREFIX + mouse.name


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    """Run a helper command (patched in tests). Never raises for a missing binary."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


# Hold a button and move the mouse to scroll: what trackball users want. evdev code, X11 button number.
SCROLL_BUTTONS = {"BTN_MIDDLE": (0x112, 2), "BTN_SIDE": (0x113, 8), "BTN_EXTRA": (0x114, 9)}
BUTTON_SCROLL_CAP = Capability(
    "button_scroll", "Scroll by holding a button", "choice", "pointer",
    {"options": [("off", "Off"), ("BTN_MIDDLE", "Hold middle button"), ("BTN_SIDE", "Hold back button"),
                 ("BTN_EXTRA", "Hold forward button")]},
    help="Hold the button and move the mouse to scroll. Handy on trackballs and mice without a wheel.")


def _scroll_button_name(code) -> str:
    for name, (c, _x) in SCROLL_BUTTONS.items():
        if c == code:
            return name
    return "off"


def _desktop() -> str:
    d = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
    if "kde" in d or "plasma" in d:
        return "kde"
    if "cinnamon" in d:
        return "cinnamon"
    if any(k in d for k in ("gnome", "unity", "budgie", "pantheon")):
        return "gnome"
    if os.environ.get("KDE_FULL_SESSION") or os.environ.get("KDE_SESSION_VERSION"):
        return "kde"
    return d


POINTER_CAPS = [
    Capability("speed", "Pointer speed (sensitivity)", "float", "pointer", {"min": -1.0, "max": 1.0, "step": 0.05},
               help="Software multiplier on top of hardware DPI. 0 is neutral. "
                    "Gamers usually set DPI on the mouse and leave this at 0 with a flat profile."),
    Capability("accel_profile", "Acceleration profile", "choice", "pointer",
               {"options": [("flat", "Flat (no acceleration)"), ("adaptive", "Adaptive (accelerated)")]},
               help="Flat = the pointer moves the same distance however fast you move the mouse."),
    Capability("natural_scroll", "Natural (reverse) scrolling", "bool", "pointer"),
    Capability("left_handed", "Left-handed (swap left/right)", "bool", "pointer"),
]


class KdePointer(Backend):
    persistent = True
    role = "pointer"
    name = "kde-kwin"
    description = "KDE Plasma / KWin input settings"

    def __init__(self, mouse, sysnames: list[str]):
        super().__init__(mouse)
        self.sysnames = sysnames

    @classmethod
    def probe(cls, mouse):
        if _desktop() != "kde":
            return None
        try:
            from gi.repository import Gio  # noqa
        except Exception:
            return None
        names = [e.sysname for e in mouse.pointer_nodes]
        # If the remap daemon has grabbed this mouse, the desktop is reading its virtual twin instead
        from ..devices import SYS_INPUT
        twin = "MouseForge: " + mouse.name
        for ev in SYS_INPUT.glob("event*"):
            try:
                if (ev / "device" / "name").read_text().strip() == twin:
                    names.append(ev.name)
            except OSError:
                pass
        # Check KWin knows at least one node
        b = cls(mouse, names)
        live = [n for n in names if b._get(n, "name") is not None]
        if not live:
            return None
        b.sysnames = live
        return b

    # -- dbus helpers -------------------------------------------------------
    def _bus(self):
        from gi.repository import Gio
        return Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def _get(self, sysname, prop):
        from gi.repository import Gio, GLib
        try:
            res = self._bus().call_sync(KWIN, KWIN_DEV_PREFIX + sysname, "org.freedesktop.DBus.Properties", "Get",
                                        GLib.Variant("(ss)", (IF_KWIN_DEV, prop)), GLib.VariantType("(v)"),
                                        Gio.DBusCallFlags.NONE, 2000, None)
            return res.unpack()[0]
        except Exception:
            return None

    def _set(self, sysname, prop, variant):
        from gi.repository import Gio, GLib
        self._bus().call_sync(KWIN, KWIN_DEV_PREFIX + sysname, "org.freedesktop.DBus.Properties", "Set",
                              GLib.Variant("(ssv)", (IF_KWIN_DEV, prop, variant)), None,
                              Gio.DBusCallFlags.NONE, 2000, None)

    def capabilities(self):
        caps = list(POINTER_CAPS)
        caps.append(Capability("scroll_factor", "Scroll speed", "float", "pointer",
                               {"min": 0.1, "max": 5.0, "step": 0.1},
                               help="Lines per wheel notch multiplier (1.0 = default)."))
        caps.append(Capability("middle_emulation", "Middle-click emulation (left+right)", "bool", "pointer"))
        if self._get(self.sysnames[0], "supportsScrollOnButtonDown"):
            caps.append(BUTTON_SCROLL_CAP)
        return caps

    def read(self):
        n = self.sysnames[0]
        extra = {}
        if self._get(n, "supportsScrollOnButtonDown"):
            extra["button_scroll"] = (_scroll_button_name(self._get(n, "scrollButton"))
                                      if self._get(n, "scrollOnButtonDown") else "off")
        flat = self._get(n, "pointerAccelerationProfileFlat")
        return {
            "speed": round(float(self._get(n, "pointerAcceleration") or 0.0), 2),
            "accel_profile": "flat" if flat else "adaptive",
            "natural_scroll": bool(self._get(n, "naturalScroll")),
            "left_handed": bool(self._get(n, "leftHanded")),
            "scroll_factor": round(float(self._get(n, "scrollFactor") or 1.0), 2),
            "middle_emulation": bool(self._get(n, "middleEmulation")),
            **extra,
        }

    def apply(self, values, only_changed: bool = False):
        from gi.repository import GLib
        values = self.clean(values)
        if only_changed and values:
            cur = self.read()
            values = {k: v for k, v in values.items()
                      if not (isinstance(v, float) and abs(cur.get(k, v + 1) - v) < 1e-3) and cur.get(k) != v}
        if not values:
            return []
        log = ["KDE pointer settings"]
        props = []
        if "speed" in values:
            props.append(("pointerAcceleration", GLib.Variant("d", float(values["speed"])),
                          "PointerAcceleration", f"{values['speed']:.3f}"))
        if "accel_profile" in values:
            flat = values["accel_profile"] == "flat"
            props.append(("pointerAccelerationProfileFlat", GLib.Variant("b", flat), None, None))
            props.append(("pointerAccelerationProfileAdaptive", GLib.Variant("b", not flat),
                          "PointerAccelerationProfile", "1" if flat else "2"))
        for key, prop, cfg in (("natural_scroll", "naturalScroll", "NaturalScroll"),
                               ("left_handed", "leftHanded", "LeftHanded"),
                               ("middle_emulation", "middleEmulation", "MiddleButtonEmulation")):
            if key in values:
                props.append((prop, GLib.Variant("b", bool(values[key])), cfg, "true" if values[key] else "false"))
        if "scroll_factor" in values:
            props.append(("scrollFactor", GLib.Variant("d", float(values["scroll_factor"])),
                          "ScrollFactor", f"{values['scroll_factor']:.2f}"))
        if "button_scroll" in values:
            on = values["button_scroll"] != "off"
            if on:   # button first, so libinput never scrolls with the old one
                code = SCROLL_BUTTONS[values["button_scroll"]][0]
                props.append(("scrollButton", GLib.Variant("u", code), "ScrollButton", str(code)))
            # KWin stores libinput's scroll method: 4 = on button down, 0 = none
            props.append(("scrollOnButtonDown", GLib.Variant("b", on), "ScrollMethod", "4" if on else "0"))

        errors = []
        for sysname in self.sysnames:
            for prop, var, _cfg, _val in props:
                try:
                    self._set(sysname, prop, var)
                except Exception as e:
                    errors.append(f"{sysname}.{prop}: {e}")
        # Persist the way System Settings does, so it survives logout
        kw = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        name = self._get(self.sysnames[0], "name") or self.mouse.name
        if kw:   # one process per key (kwriteconfig's limit), started together rather than one by one
            procs = [subprocess.Popen([kw, "--file", "kcminputrc", "--group", "Libinput",
                                       "--group", str(self.mouse.vendor), "--group", str(self.mouse.product),
                                       "--group", name, "--key", cfg, val])
                     for _prop, _var, cfg, val in props if cfg]
            for p in procs:
                p.wait()
        for k, v in values.items():
            log.append(f"  {k} = {v}")
        if errors:
            raise BackendError("KWin refused: " + "; ".join(errors))
        return log


class GsettingsPointer(Backend):
    """GNOME-family desktops (GNOME, Budgie, Pantheon, Unity, Cinnamon) via gsettings.

    These settings apply to every mouse at once (a limitation of these desktops). Only keys the
    installed schema actually has are offered.
    """
    role = "pointer"
    name = "gsettings"
    SCHEMAS = {"gnome": "org.gnome.desktop.peripherals.mouse",
               "cinnamon": "org.cinnamon.desktop.peripherals.mouse"}
    KEYS = {"speed": "speed", "accel_profile": "accel-profile", "natural_scroll": "natural-scroll",
            "left_handed": "left-handed", "middle_emulation": "middle-click-emulation"}

    def __init__(self, mouse, schema: str, keys: set[str], label: str):
        super().__init__(mouse)
        self.schema, self.keys = schema, keys
        self.description = f"{label} settings (apply to all mice)"

    @classmethod
    def probe(cls, mouse):
        d = _desktop()
        if d not in cls.SCHEMAS or not shutil.which("gsettings"):
            return None
        schema = cls.SCHEMAS[d]
        r = _run(["gsettings", "list-keys", schema])
        if r.returncode:
            return None
        return cls(mouse, schema, set(r.stdout.split()), "Cinnamon" if d == "cinnamon" else "GNOME")

    def capabilities(self):
        caps = [c for c in POINTER_CAPS if self.KEYS[c.key] in self.keys]
        if "middle-click-emulation" in self.keys:
            caps.append(Capability("middle_emulation", "Middle-click emulation (left+right)", "bool", "pointer"))
        return caps

    def _get(self, key):
        r = _run(["gsettings", "get", self.schema, key])
        return r.stdout.strip().strip("'")

    def read(self):
        out = {}
        for c in self.capabilities():
            v = self._get(self.KEYS[c.key])
            if c.key == "speed":
                out[c.key] = round(float(v or 0), 2)
            elif c.key == "accel_profile":
                out[c.key] = "flat" if v == "flat" else "adaptive"
            else:
                out[c.key] = v == "true"
        return out

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            cur = self.read()
            values = {k: v for k, v in values.items() if cur.get(k) != v}
        log = [f"{self.description.split(' settings')[0]} pointer settings"] if values else []
        for k, v in values.items():
            val = f"{v:.3f}" if k == "speed" else str(v) if k == "accel_profile" else ("true" if v else "false")
            r = _run(["gsettings", "set", self.schema, self.KEYS[k], val])
            if r.returncode:
                raise BackendError(r.stderr.strip())
            log.append(f"  {k} = {v}")
        return log


class HyprlandPointer(WriteOnlyState, Backend):
    """Hyprland: per-device settings via `hyprctl keyword device[...]`. Runtime only, so MouseForge
    re-applies the active profile at login."""
    role = "pointer"
    name = "hyprland"
    description = "Hyprland (hyprctl)"
    persistent = False

    def __init__(self, mouse, devname: str, extra: list[str] | None = None):
        super().__init__(mouse)
        self.devname = devname
        self.devnames = [devname] + (extra or [])

    @staticmethod
    def _norm(name: str) -> str:
        return name.strip().lower().replace(" ", "-")

    @classmethod
    def probe(cls, mouse):
        if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not shutil.which("hyprctl"):
            return None
        r = _run(["hyprctl", "devices", "-j"])
        try:
            mice = json.loads(r.stdout).get("mice", [])
        except (ValueError, AttributeError):
            return None
        found = []
        for want in map(cls._norm, _names(mouse)):
            hit = next((m["name"] for m in mice if m.get("name") == want), None) or \
                next((m["name"] for m in mice if m.get("name", "").startswith(want)), None)  # suffixed names
            if hit and hit not in found:
                found.append(hit)
        return cls(mouse, found[0], found[1:]) if found else None

    def capabilities(self):
        return list(POINTER_CAPS) + [Capability("scroll_factor", "Scroll speed", "float", "pointer",
                                                {"min": 0.1, "max": 5.0, "step": 0.1}), BUTTON_SCROLL_CAP]

    STATE_DEFAULTS = {"speed": 0.0, "accel_profile": "adaptive", "natural_scroll": False, "left_handed": False,
                      "scroll_factor": 1.0, "button_scroll": "off"}
    OPTS = {"speed": "sensitivity", "accel_profile": "accel_profile", "natural_scroll": "natural_scroll",
            "left_handed": "left_handed", "scroll_factor": "scroll_factor"}

    def read(self):
        return self._load_state()

    def _keyword(self, opt: str, val: str):
        for dev in self.devnames:
            self._keyword_one(dev, opt, val)

    @staticmethod
    def _keyword_one(devname: str, opt: str, val: str):
        for key in (f"device[{devname}]:{opt}", f"device:{devname}:{opt}"):   # new, then old syntax
            r = _run(["hyprctl", "keyword", key, val])
            if r.returncode == 0 and "error" not in r.stdout.lower() and "invalid" not in r.stdout.lower():
                return
        raise BackendError(f"hyprctl refused {opt}={val}: {r.stdout.strip() or r.stderr.strip()}")

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            values = self._changed_only(values)
        if not values:
            return []
        log = [f"Hyprland device {self.devname}"]
        for k, v in values.items():
            if k == "button_scroll":
                if v != "off":
                    self._keyword("scroll_button", str(SCROLL_BUTTONS[v][0]))
                self._keyword("scroll_method", "no_scroll" if v == "off" else "on_button_down")
                log.append(f"  {k} = {v}")
                continue
            val = str(int(v)) if isinstance(v, bool) else (f"{v:.3f}" if isinstance(v, float) else str(v))
            self._keyword(self.OPTS[k], val)
            log.append(f"  {k} = {v}")
        st = self._load_state()
        st.update(values)
        self._save_state(st)
        return log


class SwayPointer(Backend):
    """Sway (and other sway-IPC compositors): `swaymsg input <id> ...`. Readable, runtime only."""
    role = "pointer"
    name = "sway"
    description = "Sway (swaymsg)"
    persistent = False
    CMDS = {"speed": "pointer_accel", "accel_profile": "accel_profile", "natural_scroll": "natural_scroll",
            "left_handed": "left_handed", "scroll_factor": "scroll_factor", "middle_emulation": "middle_emulation"}

    def __init__(self, mouse, ident: str, extra: list[str] | None = None):
        super().__init__(mouse)
        self.ident = ident
        self.idents = [ident] + (extra or [])

    @staticmethod
    def _inputs():
        r = _run(["swaymsg", "-r", "-t", "get_inputs"])
        try:
            return json.loads(r.stdout)
        except ValueError:
            return []

    @classmethod
    def probe(cls, mouse):
        if not os.environ.get("SWAYSOCK") or not shutil.which("swaymsg"):
            return None
        idents = []
        for name in _names(mouse):
            for i in cls._inputs():
                if i.get("type") == "pointer" and i.get("vendor") == mouse.vendor \
                        and i.get("product") == mouse.product and i.get("name") == name \
                        and i["identifier"] not in idents:
                    idents.append(i["identifier"])
        return cls(mouse, idents[0], idents[1:]) if idents else None

    def capabilities(self):
        return list(POINTER_CAPS) + [
            Capability("scroll_factor", "Scroll speed", "float", "pointer", {"min": 0.1, "max": 5.0, "step": 0.1}),
            Capability("middle_emulation", "Middle-click emulation (left+right)", "bool", "pointer"),
            BUTTON_SCROLL_CAP]

    def read(self):
        for i in self._inputs():
            if i.get("identifier") == self.ident:
                li = i.get("libinput", {})
                bscroll = (_scroll_button_name(li.get("scroll_button"))
                           if li.get("scroll_method") == "on_button_down" else "off")
                return {"speed": round(float(li.get("accel_speed", 0.0)), 2),
                        "accel_profile": li.get("accel_profile", "adaptive"),
                        "natural_scroll": li.get("natural_scroll") == "enabled",
                        "left_handed": li.get("left_handed") == "enabled",
                        "middle_emulation": li.get("middle_emulation") == "enabled",
                        "scroll_factor": round(float(i.get("scroll_factor", 1.0)), 2),
                        "button_scroll": bscroll}
        return {}

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            cur = self.read()
            values = {k: v for k, v in values.items() if cur.get(k) != v}
        if not values:
            return []
        log = [f"Sway input {self.ident}"]
        for k, v in values.items():
            if k == "button_scroll":
                cmds = [["scroll_method", "none"]] if v == "off" else \
                    [["scroll_button", v], ["scroll_method", "on_button_down"]]
            else:
                val = ("enabled" if v else "disabled") if isinstance(v, bool) else \
                    (f"{v:.3f}" if isinstance(v, float) else str(v))
                cmds = [[self.CMDS[k], val]]
            for ident in self.idents:
                for cmd in cmds:
                    r = _run(["swaymsg", "input", ident, *cmd])
                    if r.returncode:
                        raise BackendError(f"swaymsg: {r.stdout.strip() or r.stderr.strip()}")
            log.append(f"  {k} = {v}")
        return log


class XinputPointer(Backend):
    """Any X11 desktop (XFCE, MATE, i3, Openbox, Cinnamon on X11...) via xinput's libinput properties."""
    role = "pointer"
    name = "xinput"
    description = "X11 (xinput / libinput)"
    persistent = False
    PROPS = {"speed": "libinput Accel Speed", "accel_profile": "libinput Accel Profile Enabled",
             "natural_scroll": "libinput Natural Scrolling Enabled", "left_handed": "libinput Left Handed Enabled",
             "middle_emulation": "libinput Middle Emulation Enabled",
             "button_scroll": "libinput Scroll Method Enabled"}
    SCROLL_BUTTON_PROP = "libinput Button Scrolling Button"

    def __init__(self, mouse, ids: list[str]):
        super().__init__(mouse)
        self.ids = ids

    @classmethod
    def probe(cls, mouse):
        x11 = os.environ.get("XDG_SESSION_TYPE") == "x11" or (os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"))
        if not x11 or not shutil.which("xinput"):
            return None
        ids = []
        for line in _run(["xinput", "list"]).stdout.splitlines():
            m = re.match(r"^\W*(.+?)\s+id=(\d+)\s+\[slave\s+pointer", line)
            if m and m.group(1).strip() in _names(mouse):
                ids.append(m.group(2))
        return cls(mouse, ids) if ids else None

    def _props(self) -> dict[str, str]:
        out = {}
        for line in _run(["xinput", "list-props", self.ids[0]]).stdout.splitlines():
            m = re.match(r"^\s*(.+?) \(\d+\):\s*(.*)$", line)
            if m:
                out[m.group(1)] = m.group(2)
        return out

    def capabilities(self):
        props = self._props()
        caps = [c for c in POINTER_CAPS if self.PROPS[c.key] in props]
        if self.PROPS["middle_emulation"] in props:
            caps.append(Capability("middle_emulation", "Middle-click emulation (left+right)", "bool", "pointer"))
        avail = [x.strip() for x in props.get("libinput Scroll Methods Available", "").split(",")]
        if len(avail) == 3 and avail[2] == "1" and self.SCROLL_BUTTON_PROP in props:
            caps.append(BUTTON_SCROLL_CAP)
        return caps

    def read(self):
        p = self._props()
        out = {}
        if self.PROPS["speed"] in p:
            out["speed"] = round(float(p[self.PROPS["speed"]]), 2)
        if self.PROPS["accel_profile"] in p:
            vals = [x.strip() for x in p[self.PROPS["accel_profile"]].split(",")]
            out["accel_profile"] = "flat" if len(vals) > 1 and vals[1] == "1" else "adaptive"
        for k in ("natural_scroll", "left_handed", "middle_emulation"):
            if self.PROPS[k] in p:
                out[k] = p[self.PROPS[k]].strip() == "1"
        flags = [x.strip() for x in p.get(self.PROPS["button_scroll"], "").split(",")]
        if len(flags) == 3 and self.SCROLL_BUTTON_PROP in p:
            xbtn = p[self.SCROLL_BUTTON_PROP].strip()
            out["button_scroll"] = "off" if flags[2] != "1" else next(
                (n for n, (_c, x) in SCROLL_BUTTONS.items() if str(x) == xbtn), "off")
        return out

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            cur = self.read()
            values = {k: v for k, v in values.items() if cur.get(k) != v}
        if not values:
            return []
        props = self._props()
        log = ["X11 pointer settings (xinput)"]
        for dev in self.ids:
            for k, v in values.items():
                if k == "accel_profile":
                    n = len(props.get(self.PROPS[k], "0, 0").split(","))   # 2 or 3 flags (adaptive, flat[, custom])
                    flags = ["1", "0"] if v == "adaptive" else ["0", "1"]
                    args = flags + ["0"] * (n - 2)
                elif k == "button_scroll":
                    if v != "off":
                        r = _run(["xinput", "set-prop", dev, self.SCROLL_BUTTON_PROP, str(SCROLL_BUTTONS[v][1])])
                        if r.returncode:
                            raise BackendError(f"xinput: {r.stderr.strip()}")
                    args = ["0", "0", "1" if v != "off" else "0"]
                elif k == "speed":
                    args = [f"{v:.3f}"]
                else:
                    args = ["1" if v else "0"]
                r = _run(["xinput", "set-prop", dev, self.PROPS[k], *args])
                if r.returncode:
                    raise BackendError(f"xinput: {r.stderr.strip()}")
        for k, v in values.items():
            log.append(f"  {k} = {v}")
        return log
