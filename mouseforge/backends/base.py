"""Backend interface and the capability model the GUI/CLI are built from.

A backend says *what* it can change (capabilities) and the UI renders a
matching control for each one, so each mouse only shows the settings it
actually supports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Capability:
    key: str                 # settings key, e.g. "polling_rate"
    label: str               # human label
    kind: str                # dpi_stages | choice | int | float | bool | color
    group: str = "performance"   # performance | pointer | lighting | advanced
    params: dict[str, Any] = field(default_factory=dict)
    help: str = ""
    experimental: bool = False

    def validate(self, value):
        """Clamp/normalise a value for this capability. Raises ValueError if hopeless."""
        p = self.params
        if self.kind == "bool":
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "on")
            return bool(value)
        if self.kind == "int":
            v = int(value)
            v = max(p.get("min", v), min(p.get("max", v), v))
            step = p.get("step", 1)
            base = p.get("min", 0)
            return base + round((v - base) / step) * step
        if self.kind == "float":
            v = float(value)
            return max(p.get("min", v), min(p.get("max", v), v))
        if self.kind == "choice":
            opts = [o[0] for o in p["options"]]
            for o in opts:
                if str(o) == str(value):
                    return o
            raise ValueError(f"{self.key}: {value!r} not one of {opts}")
        if self.kind == "color":
            return normalise_color(value)
        if self.kind == "dpi_stages":
            return validate_dpi_stages(value, p)
        return value


def normalise_color(value: str) -> str:
    v = str(value).strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    int(v, 16)
    if len(v) != 6:
        raise ValueError(f"bad colour {value!r}")
    return "#" + v.lower()


def validate_dpi_stages(value, p: dict) -> list[dict]:
    """Stages are a list of {"dpi": int, "color": "#rrggbb"?}; plain ints are accepted too."""
    lo, hi, step = p.get("min", 100), p.get("max", 26000), p.get("step", 50)
    max_stages = p.get("max_stages", 6)
    out = []
    for s in list(value)[:max_stages]:
        if isinstance(s, (int, float, str)):
            s = {"dpi": int(s)}
        dpi = int(s["dpi"])
        dpi = max(lo, min(hi, round(dpi / step) * step))
        stage = {"dpi": dpi}
        if p.get("colors"):
            stage["color"] = normalise_color(s.get("color") or "#ffffff")
        out.append(stage)
    if not out:
        raise ValueError("at least one DPI stage is required")
    while len(out) < p.get("min_stages", 1):   # mice whose slots can't be switched off
        out.append(dict(out[-1]))
    return out


class Backend:
    """Base class. `role` is "hardware" (talks to the mouse) or "pointer" (desktop/libinput)."""

    role = "hardware"
    name = "base"
    description = ""
    #: True when the device can't report its settings and we show the last values we wrote
    write_only = False
    #: False when settings only last for the running session (re-applied at login)
    persistent = True

    def __init__(self, mouse):
        self.mouse = mouse

    @classmethod
    def probe(cls, mouse) -> "Backend | None":
        return None

    @classmethod
    def event_source(cls, mouse):
        """(hidraw path, handler) for hardware that announces changes made on the mouse itself (e.g. the
        DPI button), or None. handler(report bytes) -> {"kind": "dpi", "dpi": .., "stage": .., "stages": ..}
        or None. Must be cheap: no D-Bus, no device I/O."""
        return None

    def capabilities(self) -> list[Capability]:
        return []

    def read(self) -> dict:
        """Current values (best effort)."""
        return {}

    def apply(self, values: dict, only_changed: bool = False) -> list[str]:
        """Apply the given settings; returns human-readable log lines.

        only_changed lets write-only hardware skip values it already sent (used for fast auto-switching).
        """
        return []

    def info(self) -> dict:
        """Extra read-only info (firmware, battery, warnings...)."""
        return {}

    def battery(self) -> dict | None:
        """{"percent": int|None, "charging": bool, "status": "ok"|"asleep"|...} or None if no battery."""
        return None

    def problems(self) -> list[str]:
        """Things stopping this backend from working (e.g. permissions)."""
        return []

    # helpers -------------------------------------------------------------
    def cap_map(self) -> dict[str, Capability]:
        return {c.key: c for c in self.capabilities()}

    def clean(self, values: dict) -> dict:
        """Drop unknown keys and validate the rest."""
        caps = self.cap_map()
        return {k: caps[k].validate(v) for k, v in values.items() if k in caps}


class BackendError(RuntimeError):
    pass


class WriteOnlyState:
    """Mixin for hardware that can't report its settings: remember what we last sent.

    Stored per backend + device in ~/.local/state/mouseforge/hardware/.
    Subclasses set STATE_DEFAULTS and call _load_state()/_save_state().
    """

    STATE_DEFAULTS: dict = {}

    @property
    def _state_file(self):
        from .. import paths
        return paths.HW_STATE_DIR / f"{self.name}-{self.mouse.vendor:04x}-{self.mouse.product:04x}.json"

    def _load_state(self) -> dict:
        import copy
        from .. import paths
        out = copy.deepcopy(self.STATE_DEFAULTS)   # callers may mutate nested values
        out.update(paths.read_json(self._state_file, {}) or {})
        return out

    def _save_state(self, state: dict) -> None:
        from .. import paths
        paths.write_json(self._state_file, state)

    def _changed_only(self, values: dict) -> dict:
        """values minus those we already sent last time (only meaningful once something was sent)."""
        if not self._state_file.exists():
            return values
        st = self._load_state()
        return {k: v for k, v in values.items() if st.get(k) != v}
