"""libratbag (ratbagd) backend over D-Bus.

Covers the many Logitech, Razer, SteelSeries, Roccat, older Glorious/Sinowealth etc. mice
that libratbag supports. The capabilities come from whatever the device reports.
"""

from __future__ import annotations

from .base import Backend, BackendError, Capability

BUS = "org.freedesktop.ratbag1"
ROOT = "/org/freedesktop/ratbag1"
IF_MANAGER = "org.freedesktop.ratbag1.Manager"
IF_DEVICE = "org.freedesktop.ratbag1.Device"
IF_PROFILE = "org.freedesktop.ratbag1.Profile"
IF_RES = "org.freedesktop.ratbag1.Resolution"
IF_LED = "org.freedesktop.ratbag1.Led"
# ratbag LED modes
LED_MODES = {0: ("off", "Off"), 1: ("solid", "Solid colour"), 2: ("cycle", "Colour cycle"), 3: ("breathing", "Breathing")}
LED_DEPTH_MONOCHROME = 0   # ratbagd Led.ColorDepth
RES_CAP_DISABLE = 2        # ratbagd Resolution.Capabilities: the slot can be switched off
LED_MODE_IDS = {v[0]: k for k, v in LED_MODES.items()}


def _gio():
    try:
        from gi.repository import Gio, GLib  # noqa: WPS433
    except Exception:  # pragma: no cover
        return None, None
    return Gio, GLib


class _Obj:
    """Tiny synchronous D-Bus property helper."""

    def __init__(self, bus, path: str, iface: str):
        self.bus, self.path, self.iface = bus, path, iface

    def get(self, prop: str):
        Gio, GLib = _gio()
        res = self.bus.call_sync(BUS, self.path, "org.freedesktop.DBus.Properties", "Get",
                                 GLib.Variant("(ss)", (self.iface, prop)), GLib.VariantType("(v)"),
                                 Gio.DBusCallFlags.NONE, 3000, None)
        return res.unpack()[0]

    def get_variant(self, prop: str):
        Gio, GLib = _gio()
        res = self.bus.call_sync(BUS, self.path, "org.freedesktop.DBus.Properties", "Get",
                                 GLib.Variant("(ss)", (self.iface, prop)), GLib.VariantType("(v)"),
                                 Gio.DBusCallFlags.NONE, 3000, None)
        return res.get_child_value(0).get_variant()

    def set(self, prop: str, variant):
        Gio, GLib = _gio()
        self.bus.call_sync(BUS, self.path, "org.freedesktop.DBus.Properties", "Set",
                           GLib.Variant("(ssv)", (self.iface, prop, variant)), None,
                           Gio.DBusCallFlags.NONE, 3000, None)

    def call(self, method: str, args=None):
        Gio, _ = _gio()
        return self.bus.call_sync(BUS, self.path, self.iface, method, args, None,
                                  Gio.DBusCallFlags.NONE, 5000, None)


def _system_bus():
    Gio, _ = _gio()
    if Gio is None:
        return None
    try:
        return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except Exception:
        return None


def list_ratbag_devices() -> list[tuple[str, str, str]]:
    """[(object_path, model, name)] from ratbagd, empty if it isn't running."""
    bus = _system_bus()
    if bus is None:
        return []
    try:
        devs = _Obj(bus, ROOT, IF_MANAGER).get("Devices")
        out = []
        for p in devs:
            d = _Obj(bus, p, IF_DEVICE)
            out.append((p, d.get("Model"), d.get("Name")))
        return out
    except Exception:
        return []


class Ratbag(Backend):
    role = "hardware"
    name = "libratbag"
    description = "libratbag / ratbagd (same engine as Piper)"

    def __init__(self, mouse, path: str):
        super().__init__(mouse)
        self.bus = _system_bus()
        self.path = path
        self.dev = _Obj(self.bus, path, IF_DEVICE)
        self._caps = None

    @classmethod
    def probe(cls, mouse):
        for path, model, _name in list_ratbag_devices():
            # model looks like "usb:046d:c08b:0"
            parts = str(model).split(":")
            if len(parts) >= 3:
                try:
                    vid, pid = int(parts[1], 16), int(parts[2], 16)
                except ValueError:
                    continue
                if (vid, pid) == (mouse.vendor, mouse.product):
                    return cls(mouse, path)
        return None

    # -- helpers ----------------------------------------------------------
    def _profiles(self) -> list[_Obj]:
        return [_Obj(self.bus, p, IF_PROFILE) for p in self.dev.get("Profiles")]

    def _active_profile(self) -> _Obj:
        profs = self._profiles()
        for p in profs:
            try:
                if p.get("IsActive"):
                    return p
            except Exception:
                pass
        return profs[0]

    def _profile_for_slot(self, slot: int | None) -> _Obj:
        profs = self._profiles()
        if slot is None:
            return self._active_profile()
        for p in profs:
            if int(p.get("Index")) == slot - 1:
                return p
        raise BackendError(f"no onboard profile {slot}")

    @staticmethod
    def _res_value(v):
        return v[0] if isinstance(v, tuple) else int(v)

    # -- capabilities -------------------------------------------------------
    def capabilities(self):
        if self._caps is not None:
            return self._caps
        caps: list[Capability] = []
        try:
            prof = self._active_profile()
            res_paths = prof.get("Resolutions")
            if res_paths:
                r0 = _Obj(self.bus, res_paths[0], IF_RES)
                allowed = sorted(int(x) for x in r0.get("Resolutions")) or [400, 800, 1600]
                step = min((b - a for a, b in zip(allowed, allowed[1:]) if b > a), default=50)
                try:
                    can_disable = RES_CAP_DISABLE in [int(c) for c in r0.get("Capabilities")]
                except Exception:
                    can_disable = True
                params = {"min": allowed[0], "max": allowed[-1], "step": step,
                          "max_stages": len(res_paths), "colors": False}
                note = f"This mouse has {len(res_paths)} resolution slots."
                if not can_disable:   # every slot is always in the DPI-button cycle
                    params["min_stages"] = len(res_paths)
                    note += " It can't switch slots off, so each one needs a DPI."
                caps.append(Capability("dpi_stages", "DPI stages", "dpi_stages", "performance", params, help=note))
                caps.append(Capability("active_stage", "Active DPI stage", "int", "performance",
                                       {"min": 1, "max": len(res_paths), "step": 1}))
            rates = sorted(int(x) for x in (prof.get("ReportRates") or []))
            if rates:
                caps.append(Capability("polling_rate", "Polling rate", "choice", "performance",
                                       {"options": [(r, f"{r} Hz") for r in rates]}))
            try:
                debs = sorted(int(x) for x in (prof.get("Debounces") or []))
                if debs:
                    caps.append(Capability("debounce", "Click debounce", "choice", "advanced",
                                           {"options": [(d, f"{d} ms") for d in debs]}))
            except Exception:
                pass
            try:
                if int(prof.get("AngleSnapping")) >= 0:
                    caps.append(Capability("angle_snapping", "Angle snapping", "bool", "advanced", {},
                                           help="Straightens near-horizontal/vertical movement."))
            except Exception:
                pass
            for i, lp in enumerate(prof.get("Leds") or []):
                led = _Obj(self.bus, lp, IF_LED)
                modes = [int(m) for m in (led.get("Modes") or [])]
                opts = [LED_MODES[m] for m in modes if m in LED_MODES]
                name = f"LED {i + 1}" if len(prof.get("Leds")) > 1 else "Lighting"
                if opts:
                    caps.append(Capability(f"led{i}_effect", f"{name} effect", "choice", "lighting", {"options": opts}))
                try:
                    mono = int(led.get("ColorDepth")) == LED_DEPTH_MONOCHROME
                except Exception:
                    mono = False
                if not mono:   # single-colour LEDs only take effect and brightness
                    caps.append(Capability(f"led{i}_color", f"{name} colour", "color", "lighting"))
                try:
                    led.get("Brightness")
                    caps.append(Capability(f"led{i}_brightness", f"{name} brightness", "int", "lighting",
                                           {"min": 0, "max": 100, "step": 5, "suffix": "%"}))
                except Exception:
                    pass
            nprof = len(self._profiles())
            if nprof > 1:
                caps.append(Capability("onboard_slot", "Onboard profile slot", "choice", "advanced",
                                       {"options": [(i + 1, f"Slot {i + 1}") for i in range(nprof)]}))
        except Exception as e:  # ratbagd hiccup: expose nothing rather than crash
            self._err = str(e)
        self._caps = caps
        return caps

    def read(self):
        out: dict = {}
        try:
            prof = self._active_profile()
            out["onboard_slot"] = int(prof.get("Index")) + 1
            stages, active = [], 1
            for i, rp in enumerate(prof.get("Resolutions")):
                r = _Obj(self.bus, rp, IF_RES)
                try:
                    if r.get("IsDisabled"):
                        continue
                except Exception:
                    pass
                stages.append({"dpi": self._res_value(r.get("Resolution"))})
                if r.get("IsActive"):
                    active = len(stages)
            out["dpi_stages"] = stages
            out["active_stage"] = active
            out["polling_rate"] = int(prof.get("ReportRate"))
            for i, lp in enumerate(prof.get("Leds") or []):
                led = _Obj(self.bus, lp, IF_LED)
                try:
                    out[f"led{i}_effect"] = LED_MODES.get(int(led.get("Mode")), ("solid",))[0]
                    r, g, b = (int(x) for x in led.get("Color"))
                    out[f"led{i}_color"] = f"#{r:02x}{g:02x}{b:02x}"
                    out[f"led{i}_brightness"] = round(int(led.get("Brightness")) * 100 / 255)
                except Exception:
                    pass
            try:
                out["debounce"] = int(prof.get("Debounce"))
            except Exception:
                pass
            try:
                out["angle_snapping"] = int(prof.get("AngleSnapping")) == 1
            except Exception:
                pass
        except Exception:
            pass
        return out

    def info(self):
        out = {"ratbagd object": self.path}
        for k in ("Name", "Model", "FirmwareVersion"):
            try:
                out[k] = str(self.dev.get(k))
            except Exception:
                pass
        return out

    def apply(self, values, only_changed: bool = False):
        _, GLib = _gio()
        values = self.clean(values)
        if only_changed:
            cur = self.read()
            values = {k: v for k, v in values.items() if cur.get(k) != v}
            if not values:
                return []
        log = [f"libratbag -> {self.path}"]
        try:
            prof = self._profile_for_slot(values.get("onboard_slot"))
            if "onboard_slot" in values:
                prof.call("SetActive")
                log.append(f"  active onboard profile {values['onboard_slot']}")
            res_paths = prof.get("Resolutions")
            if "dpi_stages" in values:
                stages = values["dpi_stages"]
                for i, rp in enumerate(res_paths):
                    r = _Obj(self.bus, rp, IF_RES)
                    if i < len(stages):
                        cur = r.get_variant("Resolution")
                        while cur.get_type_string() == "v":   # ratbagd declares Resolution as 'v'
                            cur = cur.get_variant()
                        dpi = stages[i]["dpi"]
                        inner = GLib.Variant("(uu)", (dpi, dpi)) if cur.get_type_string() == "(uu)" else GLib.Variant("u", dpi)
                        v = GLib.Variant("v", inner)
                        try:
                            r.set("IsDisabled", GLib.Variant("b", False))
                        except Exception:
                            pass
                        r.set("Resolution", v)
                        log.append(f"  resolution {i + 1} = {dpi}")
                    else:
                        try:
                            r.set("IsDisabled", GLib.Variant("b", True))
                            log.append(f"  resolution {i + 1} disabled")
                        except Exception:
                            pass
            if "active_stage" in values and res_paths:
                idx = min(values["active_stage"], len(res_paths)) - 1
                r = _Obj(self.bus, res_paths[idx], IF_RES)
                r.call("SetActive")
                try:
                    r.call("SetDefault")
                except Exception:
                    pass
                log.append(f"  active resolution {idx + 1}")
            if "polling_rate" in values:
                prof.set("ReportRate", GLib.Variant("u", int(values["polling_rate"])))
                log.append(f"  report rate {values['polling_rate']} Hz")
            if "debounce" in values:
                prof.set("Debounce", GLib.Variant("i", int(values["debounce"])))
                log.append(f"  debounce {values['debounce']} ms")
            if "angle_snapping" in values:
                prof.set("AngleSnapping", GLib.Variant("i", 1 if values["angle_snapping"] else 0))
                log.append(f"  angle snapping {'on' if values['angle_snapping'] else 'off'}")
            for i, lp in enumerate(prof.get("Leds") or []):
                led = _Obj(self.bus, lp, IF_LED)
                if f"led{i}_effect" in values:
                    led.set("Mode", GLib.Variant("u", LED_MODE_IDS[values[f"led{i}_effect"]]))
                    log.append(f"  LED {i + 1} effect {values[f'led{i}_effect']}")
                if f"led{i}_color" in values:
                    c = values[f"led{i}_color"]
                    led.set("Color", GLib.Variant("(uuu)", tuple(int(c[j:j + 2], 16) for j in (1, 3, 5))))
                    log.append(f"  LED {i + 1} colour {c}")
                if f"led{i}_brightness" in values:
                    led.set("Brightness", GLib.Variant("u", round(values[f"led{i}_brightness"] * 255 / 100)))
                    log.append(f"  LED {i + 1} brightness {values[f'led{i}_brightness']}%")
            self.dev.call("Commit")
            log.append("  committed")
        except BackendError:
            raise
        except Exception as e:
            raise BackendError(f"ratbagd: {e}") from e
        return log
