"""Razer mice through the OpenRazer daemon (org.razer on the session bus).

Features are discovered by D-Bus introspection, so each Razer model only shows what it supports:
DPI (single value or up to 5 stages), polling rate (incl. HyperPolling rates when reported),
battery, and per-zone lighting (logo / scroll wheel / backlight / whole-device matrix).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import Backend, BackendError, Capability, WriteOnlyState

BUS = "org.razer"
ROOT = "/org/razer"

# zone key, label, method infix (set<Infix>Static ...), brightness setter, brightness getter
ZONES = [
    ("logo", "Logo", "Logo", "setLogoBrightness", "getLogoBrightness"),
    ("scroll", "Scroll wheel", "Scroll", "setScrollBrightness", "getScrollBrightness"),
    ("backlight", "Backlight", "Backlight", "setBacklightBrightness", "getBacklightBrightness"),
    ("left", "Left side", "Left", "setLeftBrightness", "getLeftBrightness"),
    ("right", "Right side", "Right", "setRightBrightness", "getRightBrightness"),
    ("all", "All lighting", "", "setBrightness", "getBrightness"),
]
EFFECTS = [("static", "Static colour", "Static"), ("spectrum", "Spectrum cycle", "Spectrum"),
           ("breathing", "Breathing", "BreathSingle"), ("reactive", "Reactive (on click)", "Reactive"),
           ("off", "Off", "None")]
DEFAULT_RATES = [125, 500, 1000]
MAX_STAGES = 5


def _gio():
    from gi.repository import Gio, GLib
    return Gio, GLib


def _bus():
    Gio, _ = _gio()
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


class _Dev:
    """Introspected OpenRazer device: method name -> interface."""

    def __init__(self, bus, path):
        self.bus, self.path = bus, path
        Gio, GLib = _gio()
        res = bus.call_sync(BUS, path, "org.freedesktop.DBus.Introspectable", "Introspect", None,
                            GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 3000, None)
        self.methods: dict[str, str] = {}
        for iface in ET.fromstring(res.unpack()[0]).findall("interface"):
            for m in iface.findall("method"):
                self.methods.setdefault(m.get("name"), iface.get("name"))

    def has(self, method: str) -> bool:
        return method in self.methods

    def call(self, method: str, sig: str | None = None, args=None):
        Gio, GLib = _gio()
        res = self.bus.call_sync(BUS, self.path, self.methods[method], method,
                                 GLib.Variant(sig, args) if sig else None, None,
                                 Gio.DBusCallFlags.NONE, 5000, None)
        out = res.unpack() if res is not None else ()
        return out[0] if len(out) == 1 else out


def list_devices() -> list[_Dev]:
    try:
        Gio, GLib = _gio()
        bus = _bus()
        res = bus.call_sync(BUS, ROOT, "razer.devices", "getDevices", None, None,
                            Gio.DBusCallFlags.NONE, 3000, None)
        serials = res.unpack()[0]
    except Exception:
        return []
    out = []
    for serial in serials:
        try:
            out.append(_Dev(bus, f"{ROOT}/device/{serial}"))
        except Exception:
            continue
    return out


class OpenRazer(WriteOnlyState, Backend):
    role = "hardware"
    name = "openrazer"
    description = "OpenRazer daemon"
    STATE_DEFAULTS: dict = {}

    def __init__(self, mouse, dev: _Dev):
        super().__init__(mouse)
        self.dev = dev
        self._caps = None

    def problems(self):
        from .. import vendors
        access = vendors.openrazer_access()
        return [access["message"]] if access else []

    @classmethod
    def probe(cls, mouse):
        if mouse.vendor != 0x1532:
            return None
        for d in list_devices():
            try:
                vid, pid = list(d.call("getVidPid"))[:2]
            except Exception:
                continue
            if (vid, pid) == (mouse.vendor, mouse.product):
                return cls(mouse, d)
        return None

    # -- capabilities -------------------------------------------------------
    def _zones(self):
        for key, label, infix, set_b, get_b in ZONES:
            effects = [(k, lab) for k, lab, verb in EFFECTS if self.dev.has(f"set{infix}{verb}")]
            if effects:
                yield key, label, infix, effects, (set_b if self.dev.has(set_b) else None), get_b

    def _rates(self) -> list[int]:
        for m in ("getSupportedPollRates", "getPollRates"):
            if self.dev.has(m):
                try:
                    rates = sorted(int(r) for r in self.dev.call(m))
                    if rates:
                        return rates
                except Exception:
                    pass
        return DEFAULT_RATES

    def capabilities(self):
        if self._caps is not None:
            return self._caps
        d = self.dev
        caps: list[Capability] = []
        if d.has("setDPI") or d.has("setDPIStages"):
            try:
                hi = int(d.call("maxDPI")) if d.has("maxDPI") else 16000
            except Exception:
                hi = 16000
            stages = MAX_STAGES if d.has("setDPIStages") else 1
            caps.append(Capability("dpi_stages", "DPI stages" if stages > 1 else "DPI", "dpi_stages", "performance",
                                   {"min": 100, "max": hi, "step": 50, "max_stages": stages, "colors": False},
                                   help="Cycled with the DPI buttons." if stages > 1 else ""))
            if stages > 1:
                caps.append(Capability("active_stage", "Active DPI stage", "int", "performance",
                                       {"min": 1, "max": stages, "step": 1}))
        if d.has("setPollRate"):
            caps.append(Capability("polling_rate", "Polling rate", "choice", "performance",
                                   {"options": [(r, f"{r} Hz") for r in self._rates()]}))
        for key, label, _infix, effects, set_b, _get_b in self._zones():
            caps.append(Capability(f"{key}_effect", f"{label} effect", "choice", "lighting", {"options": effects}))
            caps.append(Capability(f"{key}_color", f"{label} colour", "color", "lighting",
                                   help="Used by the static, breathing and reactive effects."))
            if set_b:
                caps.append(Capability(f"{key}_brightness", f"{label} brightness", "int", "lighting",
                                       {"min": 0, "max": 100, "step": 5, "suffix": "%"}))
        if d.has("setIdleTime"):
            caps.append(Capability("idle_time", "Sleep after", "int", "advanced",
                                   {"min": 60, "max": 900, "step": 30, "suffix": "s"},
                                   help="Wireless only: idle time before the mouse sleeps."))
        self._caps = caps
        return caps

    # -- read / apply ---------------------------------------------------------
    def read(self):
        d = self.dev
        out = self._load_state()          # lighting can't be read back reliably
        try:
            if d.has("getDPIStages"):
                active, stages = d.call("getDPIStages")
                out["dpi_stages"] = [{"dpi": int(x)} for x, _y in stages] or out.get("dpi_stages", [])
                out["active_stage"] = int(active) or 1
            elif d.has("getDPI"):
                out["dpi_stages"] = [{"dpi": int(list(d.call("getDPI"))[0])}]
            if d.has("getPollRate"):
                out["polling_rate"] = int(d.call("getPollRate"))
            for key, _l, _i, _e, set_b, get_b in self._zones():
                if set_b and d.has(get_b):
                    out[f"{key}_brightness"] = int(round(float(d.call(get_b))))
            if d.has("getIdleTime"):
                out["idle_time"] = int(d.call("getIdleTime"))
        except Exception:
            pass
        out.setdefault("dpi_stages", [{"dpi": 800}])
        for key, *_rest in self._zones():   # lighting can't be read: show Razer's default until we set it
            out.setdefault(f"{key}_effect", "static")
            out.setdefault(f"{key}_color", "#00ff00")
        return out

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            cur = self.read()
            values = {k: v for k, v in values.items() if cur.get(k) != v}
        if not values:
            return []
        d = self.dev
        log = [f"OpenRazer -> {d.path}"]
        state = self._load_state()
        try:
            if "dpi_stages" in values or "active_stage" in values:
                cur = self.read()
                stages = values.get("dpi_stages", cur.get("dpi_stages"))
                active = max(1, min(len(stages), int(values.get("active_stage", cur.get("active_stage", 1)))))
                if d.has("setDPIStages"):
                    d.call("setDPIStages", "(ya(qq))", (active, [(s["dpi"], s["dpi"]) for s in stages]))
                    log.append(f"  DPI stages {[s['dpi'] for s in stages]}, active {active}")
                else:
                    dpi = stages[active - 1]["dpi"]
                    d.call("setDPI", "(qq)", (dpi, dpi))
                    log.append(f"  DPI {dpi}")
            if "polling_rate" in values:
                d.call("setPollRate", "(q)", (int(values["polling_rate"]),))
                log.append(f"  polling {values['polling_rate']} Hz")
            if "idle_time" in values:
                d.call("setIdleTime", "(q)", (int(values["idle_time"]),))
                log.append(f"  sleep after {values['idle_time']} s")
            for key, label, infix, _effects, set_b, _g in self._zones():
                if not any(k in values for k in (f"{key}_effect", f"{key}_color", f"{key}_brightness")):
                    continue
                effect = values.get(f"{key}_effect", state.get(f"{key}_effect", "static"))
                color = values.get(f"{key}_color", state.get(f"{key}_color", "#00ff00"))
                r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
                verb = dict((k, v) for k, _l, v in EFFECTS)[effect]
                method = f"set{infix}{verb}"
                if effect in ("static", "breathing"):
                    d.call(method, "(yyy)", (r, g, b))
                elif effect == "reactive":
                    d.call(method, "(yyyy)", (r, g, b, 2))    # 2 = medium fade time
                else:
                    d.call(method)
                log.append(f"  {label}: {effect}" + (f" {color}" if effect in ("static", "breathing", "reactive") else ""))
                if set_b and f"{key}_brightness" in values:
                    d.call(set_b, "(d)", (float(values[f"{key}_brightness"]),))
                    log.append(f"  {label} brightness {values[f'{key}_brightness']}%")
                state[f"{key}_effect"], state[f"{key}_color"] = effect, color
        except Exception as e:
            raise BackendError(f"OpenRazer: {e}") from e
        self._save_state(state)
        return log

    def battery(self):
        d = self.dev
        if not d.has("getBattery"):
            return None
        try:
            pct = int(round(float(d.call("getBattery"))))
            charging = bool(d.call("isCharging")) if d.has("isCharging") else False
            return {"percent": max(0, min(100, pct)), "charging": charging, "status": "ok"}
        except Exception as e:
            return {"percent": None, "charging": False, "status": f"error: {e}"}

    def info(self):
        out = {"Daemon object": self.dev.path}
        for k, m in (("Name", "getDeviceName"), ("Firmware", "getFirmware"), ("Serial", "getSerial")):
            if self.dev.has(m):
                try:
                    out[k] = str(self.dev.call(m))
                except Exception:
                    pass
        b = self.battery()
        if b and b.get("percent") is not None:
            out["Battery"] = f"{b['percent']}%" + (" (charging)" if b["charging"] else "")
        return out
