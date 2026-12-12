"""Logitech mice through Solaar's command line (https://github.com/pwr-Solaar/Solaar).

Covers the Logitech mice libratbag doesn't (MX Master / Anywhere / Vertical, M-series, Lift and
other office and productivity mice): DPI, report rate, SmartShift, scroll-wheel and thumb-wheel
options. Controls are built from what `solaar config` lists for the device, so each model gets
exactly its own settings. libratbag is preferred when it supports the mouse.
"""

from __future__ import annotations

import re
import shutil
import subprocess

from .base import Backend, BackendError, Capability

VENDOR = 0x046D
TIMEOUT = 20   # solaar talks to the device over HID++, which can be slow on a sleeping wireless mouse

# Setting names worth showing on the Performance page; the rest go to Advanced
PERFORMANCE = {"dpi", "dpi_extended", "report_rate", "report_rate_extended", "smart-shift", "scroll-ratchet",
               "hires-smooth-resolution", "hires-smooth-invert", "thumb-scroll-invert", "thumb-scroll-mode"}
# Range settings whose limits `solaar config` doesn't print (from Solaar's settings_templates.py)
RANGES = {"smart-shift": (1, 50, 1)}
TRUE = {"on", "true", "t", "yes", "y", "1"}


def _run(args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["solaar", *args], capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 127, "", str(e))


def parse_show(text: str) -> list[dict]:
    """Devices from `solaar show`: [{"name", "wpid", "pid", "serial"}] (ids as ints, None if absent).

    Receiver-paired devices start with "  N: Name"; directly connected ones with an unindented "Name".
    Either way the device's own details follow, indented by five spaces ("     Device path  : ...").
    """
    devs, cur, header = [], None, None
    for line in text.splitlines():
        m = re.match(r"^  (\d+): (.+)$", line)
        if m:
            header, cur = m.group(2).strip(), None
            continue
        if line and not line[0].isspace():
            header, cur = line.strip(), None
            continue
        if line.startswith("     Device path") and header:
            cur = {"name": header, "wpid": None, "pid": None, "serial": None}
            devs.append(cur)
            header = None
            continue
        if cur is None:
            continue
        m = re.match(r"^\s+WPID\s*:\s*([0-9A-Fa-f]{4})", line)
        if m:
            cur["wpid"] = int(m.group(1), 16)
        m = re.match(r"^\s+USB id\s*:\s*[0-9A-Fa-f]{4}:([0-9A-Fa-f]{4})", line)
        if m:
            cur["pid"] = int(m.group(1), 16)
        m = re.match(r"^\s+Serial number:\s*(\S+)", line)
        if m:
            cur["serial"] = m.group(1)
    return devs


def parse_config(text: str) -> list[dict]:
    """Settings from `solaar config DEVICE`: [{"name", "label", "kind", "choices", "value"}]."""
    out, label, choices, kind = [], "", None, None
    for line in text.splitlines():
        if line.startswith("# possible values") or line.startswith("#   possible values"):
            body = line.split("possible values:", 1)[1].strip()
            if body.startswith("on/true"):
                kind = "bool"
            else:
                m = re.match(r"one of \[(.*)\]", body)
                if m:
                    kind, choices = "choice", [c.strip() for c in m.group(1).split(",") if c.strip()]
            continue
        if line.startswith("# "):
            if not label:
                label = line[2:].strip()
            continue
        m = re.match(r"^([\w-]+)\s*=\s*(.*)$", line)
        if m:
            name, value = m.group(1), m.group(2).strip()
            if kind is None and name in RANGES:
                kind = "int"
            if kind and not value.startswith("?") and not value.startswith("{"):
                out.append({"name": name, "label": label or name, "kind": kind, "choices": choices, "value": value})
            label, choices, kind = "", None, None
            continue
        if not line.strip():
            label, choices, kind = "", None, None
    return out


def _num(s: str):
    try:
        return int(s)
    except ValueError:
        return s


_cache: tuple[float, list[dict]] = (0.0, [])


def _devices() -> list[dict]:
    """`solaar show`, parsed; cached briefly because it queries every paired device."""
    global _cache
    import time
    if time.monotonic() - _cache[0] > 30:
        r = _run(["show"])
        _cache = (time.monotonic(), parse_show(r.stdout) if r.returncode == 0 else [])
    return _cache[1]


class Solaar(Backend):
    role = "hardware"
    name = "solaar"
    description = "Solaar (Logitech HID++)"

    def __init__(self, mouse, device: str):
        super().__init__(mouse)
        self.device = device   # what we pass to `solaar config` (serial number, else name)
        self._settings = None
        self._caps = None

    @classmethod
    def probe(cls, mouse):
        if mouse.vendor != VENDOR or not shutil.which("solaar"):
            return None
        found = _devices()
        for d in found:
            if mouse.product in (d["wpid"], d["pid"]):
                return cls(mouse, d["serial"] or d["name"])
        short = mouse.name.lower().replace("logitech", "").strip()
        for d in found:
            if short and (short in d["name"].lower() or d["name"].lower() in short):
                return cls(mouse, d["serial"] or d["name"])
        return None

    def _load(self) -> list[dict]:
        if self._settings is None:
            r = _run(["config", self.device])
            self._settings = parse_config(r.stdout) if r.returncode == 0 else []
        return self._settings

    def capabilities(self):
        if self._caps is not None:
            return self._caps
        caps = []
        for s in self._load():
            key = f"sol_{s['name']}"
            group = "performance" if s["name"] in PERFORMANCE else "advanced"
            label = s["label"]
            if s["kind"] == "bool":
                caps.append(Capability(key, label, "bool", group))
            elif s["kind"] == "choice" and s["choices"]:
                opts = [(_num(c), f"{c} DPI" if s["name"].startswith("dpi") and c.isdigit() else c)
                        for c in s["choices"]]
                caps.append(Capability(key, label, "choice", group, {"options": opts}))
            elif s["kind"] == "int":
                lo, hi, step = RANGES[s["name"]]
                caps.append(Capability(key, label, "int", group, {"min": lo, "max": hi, "step": step}))
        self._caps = caps
        return caps

    def read(self):
        out = {}
        for s in self._load():
            key, v = f"sol_{s['name']}", s["value"]
            if s["kind"] == "bool":
                out[key] = v.lower() in TRUE
            elif s["kind"] == "int":
                try:
                    out[key] = int(v)
                except ValueError:
                    pass
            else:
                out[key] = _num(v)
        return out

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if only_changed:
            cur = self.read()
            values = {k: v for k, v in values.items() if cur.get(k) != v}
        if not values:
            return []
        log = [f"Solaar -> {self.device}"]
        for key, v in values.items():
            name = key[len("sol_"):]
            val = ("true" if v else "false") if isinstance(v, bool) else str(v)
            r = _run(["config", self.device, name, val])
            if r.returncode:
                raise BackendError(f"solaar {name}={val}: {(r.stderr or r.stdout).strip()[-300:]}")
            log.append(f"  {name} = {val}")
        self._settings = None   # re-read next time
        return log

    def info(self):
        return {"Solaar device": self.device}
