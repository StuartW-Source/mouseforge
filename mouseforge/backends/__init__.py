"""Backend registry: given a detected Mouse, pick the best backend for each role."""

from __future__ import annotations

from dataclasses import dataclass, field

from .base import Backend, BackendError, Capability
from .desktop import GsettingsPointer, HyprlandPointer, KdePointer, SwayPointer, XinputPointer
from .glorious_core2 import GloriousCore2
from .openrazer import OpenRazer
from .ratbag import Ratbag
from .rivalcfg_backend import RivalCfg
from .solaar_backend import Solaar

# Order matters: the first backend whose probe() succeeds wins for that role.
# libratbag before rivalcfg: ratbag can read settings back, rivalcfg can't.
HARDWARE_BACKENDS = [GloriousCore2, OpenRazer, Ratbag, RivalCfg, Solaar]   # Solaar last: slowest to probe
POINTER_BACKENDS = [KdePointer, GsettingsPointer, HyprlandPointer, SwayPointer, XinputPointer]


@dataclass
class DeviceContext:
    """A mouse plus the backends that can configure it."""
    mouse: object
    hardware: Backend | None = None
    pointer: Backend | None = None
    notes: list[str] = field(default_factory=list)
    advice: dict | None = None      # set when no hardware backend claimed the mouse (see vendors.advice)

    @property
    def backends(self) -> list[Backend]:
        return [b for b in (self.hardware, self.pointer) if b]

    def capabilities(self) -> dict[str, list[Capability]]:
        return {
            "hardware": self.hardware.capabilities() if self.hardware else [],
            "pointer": self.pointer.capabilities() if self.pointer else [],
        }

    def battery(self) -> dict | None:
        """Battery from the hardware driver, else from the kernel (power_supply), else None."""
        if self.hardware:
            b = self.hardware.battery()
            if b:
                return b
        return kernel_battery(self.mouse)

    def read(self) -> dict:
        return {
            "hardware": self.hardware.read() if self.hardware else {},
            "pointer": self.pointer.read() if self.pointer else {},
        }

    def apply(self, settings: dict, only_changed: bool = False) -> list[str]:
        """settings = {"hardware": {...}, "pointer": {...}}. Raises BackendError on the first failure."""
        log: list[str] = []
        if self.hardware and settings.get("hardware"):
            log += self.hardware.apply(settings["hardware"], only_changed=only_changed)
        if self.pointer and settings.get("pointer"):
            log += self.pointer.apply(settings["pointer"], only_changed=only_changed)
        return log


def kernel_battery(mouse) -> dict | None:
    """Mice whose kernel driver reports battery (Logitech HID++, many Bluetooth mice)."""
    from pathlib import Path
    root = Path("/sys/class/power_supply")
    if not root.exists():
        return None
    for ps in root.iterdir():
        try:
            if (ps / "scope").read_text().strip().lower() != "device":
                continue
            dev = str((ps / "device").resolve())
        except OSError:
            continue
        if not (dev.startswith(mouse.group + "/") or dev == mouse.group or
                any(dev.startswith(str(Path(f"/sys/class/input/{e.sysname}/device").resolve().parent))
                    for e in mouse.pointer_nodes)):
            continue
        try:
            pct = int((ps / "capacity").read_text().strip())
        except (OSError, ValueError):
            continue
        status = (ps / "status").read_text().strip() if (ps / "status").exists() else ""
        return {"percent": pct, "charging": status.lower() == "charging", "status": "ok"}
    return None


def _probe(classes, mouse, notes):
    for cls in classes:
        try:
            b = cls.probe(mouse)
        except Exception as e:  # a broken backend must never stop detection
            notes.append(f"{cls.__name__} probe failed: {e}")
            continue
        if b:
            return b
    return None


def context_for(mouse) -> DeviceContext:
    notes: list[str] = []
    ctx = DeviceContext(mouse=mouse)
    ctx.hardware = _probe(HARDWARE_BACKENDS, mouse, notes)
    ctx.pointer = _probe(POINTER_BACKENDS, mouse, notes)
    if not ctx.hardware:
        from .. import vendors
        ctx.advice = vendors.advice(mouse)
    if not ctx.pointer:
        notes.append("This desktop's own pointer settings can't be changed from here (supported: KDE Plasma, GNOME, "
                     "Cinnamon, Budgie, Hyprland, Sway and any X11 desktop). The sensitivity and scroll "
                     "multipliers on the Pointer page work everywhere.")
    ctx.notes = notes
    return ctx


