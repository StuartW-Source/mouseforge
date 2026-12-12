"""SteelSeries mice through rivalcfg (https://github.com/flozz/rivalcfg).

rivalcfg ships a profile per mouse model that lists its settings and their value types; we
turn each one into a Capability, so every SteelSeries model gets exactly its own controls.
SteelSeries mice can't report their settings, so we remember the last values sent.
"""

from __future__ import annotations

from .base import Backend, BackendError, Capability, WriteOnlyState

VENDOR = 0x1038


def _rivalcfg():
    try:
        import rivalcfg
        import rivalcfg.devices  # noqa: F401
        return rivalcfg
    except Exception:
        return None


def _profile(rc, vid: int, pid: int) -> dict | None:
    for getter in (lambda: rc.devices.get_profile(vendor_id=vid, product_id=pid),
                   lambda: rc.devices.get_profile(vid, pid)):
        try:
            prof = getter()
            if prof:
                return prof
        except Exception:
            continue
    return None


def _open_mouse(rc, vid: int, pid: int):
    for getter in (lambda: rc.get_mouse(vendor_id=vid, product_id=pid),
                   lambda: rc.mouse.get_mouse(vendor_id=vid, product_id=pid)):
        try:
            m = getter()
            if m:
                return m
        except AttributeError:
            continue
    raise BackendError("rivalcfg could not open the mouse")


# rivalcfg handler types (rivalcfg/handlers/*.py). "buttons" is left out on purpose: MouseForge remaps
# buttons in software for every mouse, and "none" settings are one-shot actions, not settings.
MULTIDPI_TYPES = ("multidpi_range", "multidpi_range_choice", "multidpi_range_choice_xy")
RANGE_TYPES = ("range", "range_choice")
COLOR_TYPES = ("rgbcolor", "rgbgradient", "rgbgradientv2", "reactive_rgbcolor")


class RivalCfg(WriteOnlyState, Backend):
    role = "hardware"
    name = "rivalcfg"
    description = "rivalcfg (SteelSeries)"
    write_only = True
    STATE_DEFAULTS: dict = {}

    def __init__(self, mouse, rc, profile: dict):
        super().__init__(mouse)
        self.rc = rc
        self.profile = profile
        self._caps = None
        self._keymap: dict[str, str] = {}   # our key -> rivalcfg setting name

    @classmethod
    def probe(cls, mouse):
        if mouse.vendor != VENDOR:
            return None
        rc = _rivalcfg()
        if rc is None:
            return None
        prof = _profile(rc, mouse.vendor, mouse.product)
        return cls(mouse, rc, prof) if prof else None

    def problems(self):
        for h in self.mouse.hidraws:
            import os
            if not os.access(h["path"], os.R_OK | os.W_OK):
                return ["No permission to talk to the mouse. Run: sudo rivalcfg --update-udev, then replug it."]
        return []

    def capabilities(self):
        if self._caps is not None:
            return self._caps
        caps: list[Capability] = []
        for name, s in (self.profile.get("settings") or {}).items():
            vt = s.get("value_type", "")
            label = s.get("label") or name.replace("_", " ").capitalize()
            label = label.rstrip(":").strip()
            helptext = s.get("description", "") if isinstance(s.get("description"), str) else ""
            key = "polling_rate" if name == "polling_rate" else f"rc_{name}"
            if vt in MULTIDPI_TYPES:
                lo, hi, step = (list(s.get("input_range", [100, 18000, 100])) + [100])[:3]
                n = int(s.get("max_preset_count") or s.get("max_count") or 5)
                caps.append(Capability("dpi_stages", "DPI presets", "dpi_stages", "performance",
                                       {"min": lo, "max": hi, "step": step, "max_stages": n, "colors": False},
                                       help=helptext))
                key = "dpi_stages"
            elif vt in RANGE_TYPES:
                lo, hi, step = (list(s.get("input_range", [0, 100, 1])) + [1])[:3]
                group = "performance" if "sensitivity" in name else "advanced"
                caps.append(Capability(key, label, "int", group, {"min": lo, "max": hi, "step": step}, help=helptext))
            elif vt == "choice":
                choices = list((s.get("choices") or {}).keys())
                if not choices:
                    continue
                opts = [(c, f"{c} Hz" if name == "polling_rate" else str(c)) for c in choices]
                group = "performance" if name == "polling_rate" else "advanced"
                caps.append(Capability(key, "Polling rate" if name == "polling_rate" else label, "choice", group,
                                       {"options": opts}, help=helptext))
            elif vt in COLOR_TYPES:
                caps.append(Capability(key, label, "color", "lighting", help=helptext))
            else:
                continue   # "none" actions and exotic types aren't settings
            self._keymap[key] = name
        self._caps = caps
        return caps

    def read(self):
        st = self._load_state()
        for c in self.capabilities():
            if c.key not in st:
                d = (self.profile.get("settings") or {}).get(self._keymap.get(c.key, ""), {}).get("default")
                if c.kind == "dpi_stages" and d is not None:
                    st[c.key] = [{"dpi": int(x)} for x in str(d).split(",") if str(x).strip().isdigit()] or [{"dpi": 800}]
                elif d is not None:
                    try:
                        st[c.key] = c.validate(d)
                    except (ValueError, TypeError):
                        pass
        return st

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            values = self._changed_only(values)
        if not values:
            return []
        log = [f"rivalcfg -> {self.profile.get('name', self.mouse.name)}"]
        state = self._load_state()
        mouse = None
        try:
            mouse = _open_mouse(self.rc, self.mouse.vendor, self.mouse.product)
            for key, v in values.items():
                name = self._keymap[key]
                if key == "dpi_stages":
                    arg = ",".join(str(s["dpi"]) for s in v)
                else:
                    arg = v
                getattr(mouse, f"set_{name}")(arg)
                log.append(f"  {name} = {arg}")
            if hasattr(mouse, "save"):
                try:
                    mouse.save()   # persist to the mouse's onboard memory where supported
                except Exception:
                    pass
        except BackendError:
            raise
        except Exception as e:
            raise BackendError(f"rivalcfg: {e}") from e
        finally:
            if mouse is not None and hasattr(mouse, "close"):
                try:
                    mouse.close()
                except Exception:
                    pass
        state.update(values)
        self._save_state(state)
        return log

    def battery(self):
        if not self.profile.get("battery_level_command") and not self.profile.get("battery"):
            return None
        mouse = None
        try:
            mouse = _open_mouse(self.rc, self.mouse.vendor, self.mouse.product)
            b = mouse.battery
            if not b or b.get("level") is None:
                return {"percent": None, "charging": False, "status": "asleep"}
            return {"percent": int(b["level"]), "charging": bool(b.get("is_charging")), "status": "ok"}
        except Exception as e:
            return {"percent": None, "charging": False, "status": f"error: {e}"}
        finally:
            if mouse is not None and hasattr(mouse, "close"):
                try:
                    mouse.close()
                except Exception:
                    pass

    def info(self):
        out = {"rivalcfg model": self.profile.get("name", "?")}
        try:
            mouse = _open_mouse(self.rc, self.mouse.vendor, self.mouse.product)
            try:
                fw = getattr(mouse, "firmware_version_tuple", None) or getattr(mouse, "firmware_version", None)
                if fw:
                    out["Firmware"] = ".".join(map(str, fw)) if isinstance(fw, (tuple, list)) else str(fw)
            finally:
                if hasattr(mouse, "close"):
                    mouse.close()
        except Exception:
            pass
        return out
