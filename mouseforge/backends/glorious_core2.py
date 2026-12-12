"""Native driver for Glorious "CORE 2" generation mice (Model D 2 PRO / O 2 PRO 4K/8K).

Protocol source: the reverse-engineered TypeScript driver in OpenMouse-Project/mouse-protocol
(src/glorious-core2/index.ts, PRs #181 and #198). It was worked out from a wired capture of the
Model O 2 PRO and from Glorious CORE's own code. Confirmed on a Model D 2 PRO 4K/8K via the 2.4 GHz
receiver (firmware 1.0.15.0, Nov 2026): firmware/battery reads, DPI stages, stage colours and active
stage. Motion sync is still unconfirmed.

Frame = one 64-byte feature report, report ID 0, vendor usage page 0xFFFF, no checksum:

    [0] 00  [1] 00  [2] target (02 = mouse, 00 = receiver)  [3] data length
    [4] bank (00 system, 01 profile, 02 lighting)  [5] register  [6..] data

Replies put a status in byte 0: a1 ok, a0 busy, a2 failed, a4 asleep.

The mouse can't report its settings (CORE never reads them back either). We store the last
values we wrote in ~/.local/state/mouseforge/hardware/ and show those.
"""

from __future__ import annotations

import time

from .base import Backend, BackendError, Capability, WriteOnlyState
from .hidraw import HidRaw, can_open

VENDOR = 0x258A
# pid -> (model name, connection)
MODELS = {
    0x2036: ("Model D 2 PRO 4K/8K", "wireless receiver"),
    0x201C: ("Model D 2 PRO 4K/8K", "wired"),
    0x201B: ("Model O 2 PRO 4K/8K", "wired"),
}

TARGET_MOUSE = 0x02          # (0x00 addresses the receiver itself; not used)
BANK_SYSTEM, BANK_PROFILE, BANK_LIGHTING = 0x00, 0x01, 0x02

REG_PROFILE_SELECT = 0x05      # system:  [slot]
REG_DEBOUNCE = 0x08            # system:  [slot, ms, 0,0,0,0,0]
REG_FIRMWARE = 0x81            # system:  read
REG_BATTERY = 0x83             # system:  read
REG_DPI_TABLE = 0x01           # profile: [slot, count, (x_hi x_lo y_hi y_lo)*count]
REG_ACTIVE_STAGE = 0x02        # profile: [slot, stage(1-based)]
REG_MOTION_SYNC = 0x09         # profile: [slot, 0/1]
REG_POLLING = 0x0A             # profile: [slot, wired_code, wireless_code]
REG_STAGE_COLORS = 0x01        # lighting:[slot, rgb*6]

# Sent by the mouse when the DPI button selects a stage: input report 4 on the vendor 0xFFA0 collection
# of interface 1: 04 01 stage x_hi x_lo y_hi y_lo. Confirmed through the 2.4 GHz receiver (Dec 2026).
EVENT_REPORT_DPI = 0x04

STATUS = {0xA1: "ok", 0xA0: "busy", 0xA2: "failed", 0xA4: "asleep"}

POLLING_CODES = {125: 0x08, 250: 0x04, 500: 0x02, 1000: 0x01, 2000: 0x20, 4000: 0x40, 8000: 0x80}
WIRELESS_MAX_HZ = 4000

MAX_STAGES = 6
DPI_MIN, DPI_MAX, DPI_STEP = 100, 26000, 50
FACTORY_COLORS = ["#ffa40d", "#26b4ff", "#ff2626", "#18b30a", "#5500ff", "#00ffff"]

FRAME_LEN = 64
FRAME_GAP = 0.030
ACTIVE_STAGE_GAP = 0.120
PROFILE_SWITCH_GAP = 0.050
REPLY_DELAY = 0.060

DEFAULTS = {
    "onboard_slot": 1,
    "dpi_stages": [{"dpi": d, "color": c} for d, c in zip([400, 800, 1600, 3200], FACTORY_COLORS)],
    "active_stage": 3,
    "polling_rate": 1000,
    "debounce": 10,
    "motion_sync": False,
}


def build_frame(bank: int, register: int, data: bytes | list[int] = b"", length: int | None = None,
                target: int = TARGET_MOUSE) -> bytes:
    data = bytes(data)
    if len(data) > FRAME_LEN - 6:
        raise ValueError("payload too long")
    body = bytearray(FRAME_LEN)
    body[2] = target
    body[3] = len(data) if length is None else length
    body[4] = bank
    body[5] = register
    body[6:6 + len(data)] = data
    return bytes(body)


def encode_dpi_table(slot: int, stages: list[int]) -> bytes:
    data = [slot, len(stages)]
    for dpi in stages:
        data += [dpi >> 8, dpi & 0xFF, dpi >> 8, dpi & 0xFF]   # X == Y
    return build_frame(BANK_PROFILE, REG_DPI_TABLE, data)


def encode_stage_colors(slot: int, colors: list[str]) -> bytes:
    data = [slot]
    for i in range(MAX_STAGES):
        if i < len(colors):
            c = colors[i].lstrip("#")
            data += [int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)]
        else:
            data += [0, 0, 0]
    return build_frame(BANK_LIGHTING, REG_STAGE_COLORS, data)


def encode_polling(slot: int, hz: int) -> bytes:
    wireless = min(hz, WIRELESS_MAX_HZ)
    return build_frame(BANK_PROFILE, REG_POLLING, [slot, POLLING_CODES[hz], POLLING_CODES[wireless]])


class GloriousCore2(WriteOnlyState, Backend):
    role = "hardware"
    name = "glorious-core2"
    description = "Native Glorious CORE 2 protocol over hidraw"
    write_only = True

    def __init__(self, mouse, hidraw_path: str):
        super().__init__(mouse)
        self.hidraw_path = hidraw_path
        self.model, self.connection = MODELS.get(mouse.product, ("Glorious CORE 2 mouse", "unknown"))
        # the 2.4 GHz link can't go above 4 kHz even when the mouse is set to 8 kHz
        self.wireless_max_hz = WIRELESS_MAX_HZ if "receiver" in self.connection else None

    # -- probing ----------------------------------------------------------
    @classmethod
    def probe(cls, mouse):
        if mouse.vendor != VENDOR or mouse.product not in MODELS:
            return None
        for h in mouse.hidraws:
            d = h["descriptor"]
            # Vendor page 0xFFFF collection with a 64-byte feature report (0x95 0x40 ... 0xB1)
            if d.startswith(b"\x06\xff\xff") and b"\x95\x40" in d and b"\xb1" in d:
                return cls(mouse, h["path"])
        return None

    @classmethod
    def event_source(cls, mouse):
        hw = cls.probe(mouse)
        if not hw:
            return None
        for h in mouse.hidraws:
            d = h["descriptor"]
            if b"\x06\xa0\xff" in d and b"\x85\x04" in d:   # vendor page 0xFFA0, report ID 4
                return h["path"], hw.handle_event
        return None

    def handle_event(self, data: bytes):
        """A stage picked with the DPI button: remember it (the mouse can't be asked) and describe it."""
        if len(data) < 7 or data[0] != EVENT_REPORT_DPI or data[1] != 0x01:
            return None
        stage, dpi = data[2], (data[3] << 8) | data[4]
        st = self._load_state()
        stages = st.get("dpi_stages") or []
        if 1 <= stage <= MAX_STAGES:
            st["active_stage"] = stage
            if stage <= len(stages) and stages[stage - 1].get("dpi") != dpi:
                stages[stage - 1]["dpi"] = dpi   # the mouse is the authority on what it's running
            self._save_state(st)
        return {"kind": "dpi", "dpi": dpi, "stage": stage, "stages": len(stages)}

    def problems(self):
        if not can_open(self.hidraw_path):
            return [f"No permission to open {self.hidraw_path}. Run install.sh (installs a udev rule), "
                    f"then unplug and replug the receiver/mouse."]
        return []

    # -- capabilities -------------------------------------------------------
    def capabilities(self):
        wireless_note = (" The wireless link tops out at 4000 Hz: choosing 8000 Hz sets 8000 Hz wired and "
                         "4000 Hz wireless.")
        return [
            Capability("dpi_stages", "DPI stages", "dpi_stages", "performance",
                       {"min": DPI_MIN, "max": DPI_MAX, "step": DPI_STEP, "max_stages": MAX_STAGES, "colors": True},
                       help="Up to 6 stages, cycled by the DPI button. Each stage has its own indicator colour."),
            Capability("active_stage", "Active DPI stage", "int", "performance",
                       {"min": 1, "max": MAX_STAGES, "step": 1}),
            Capability("polling_rate", "Polling rate", "choice", "performance",
                       {"options": [(hz, f"{hz} Hz") for hz in POLLING_CODES], "suffix": "Hz"},
                       help="How many times a second the mouse reports." + wireless_note),
            Capability("debounce", "Click debounce", "int", "advanced",
                       {"min": 4, "max": 16, "step": 2, "suffix": "ms"},
                       help="How long a switch must settle before a click registers. Lower is faster, "
                            "higher prevents double-clicks from worn switches."),
            Capability("motion_sync", "Motion Sync", "bool", "advanced", {},
                       help="Lines sensor reads up with USB polls. Smoother but adds ~0.5 ms latency.",
                       experimental=True),
            Capability("onboard_slot", "Onboard profile slot", "choice", "advanced",
                       {"options": [(1, "Slot 1"), (2, "Slot 2"), (3, "Slot 3")]},
                       help="The mouse stores 3 profiles. Settings are written to this slot and it is made active."),
        ]

    STATE_DEFAULTS = DEFAULTS

    def read(self):
        return self._load_state()

    # -- I/O ---------------------------------------------------------------
    def _open(self) -> HidRaw:
        try:
            return HidRaw(self.hidraw_path)
        except PermissionError as e:
            raise BackendError(self.problems()[0] if self.problems() else str(e)) from e
        except (OSError, TimeoutError) as e:
            raise BackendError(f"Could not open {self.hidraw_path}: {e}") from e

    def _query(self, dev: HidRaw, frame: bytes) -> bytes:
        dev.set_feature(0, frame)
        time.sleep(REPLY_DELAY)
        reply = dev.get_feature(0, FRAME_LEN)
        return reply

    def _send(self, dev: HidRaw, frame: bytes, gap: float = FRAME_GAP, log: list | None = None, what: str = ""):
        dev.set_feature(0, frame)
        if log is not None:
            log.append(f"  -> {what}: {frame[:6 + frame[3]].hex(' ')}")
        time.sleep(gap)

    def info(self):
        out = {"Model": self.model, "Connection": self.connection, "Config interface": self.hidraw_path,
               "Protocol": "Glorious CORE 2 (community reverse-engineered)"}
        if self.problems():
            return out
        try:
            with self._open() as dev:
                fw = self._query(dev, build_frame(BANK_SYSTEM, REG_FIRMWARE, b"", length=3))
                st = STATUS.get(fw[0], f"{fw[0]:#04x}")
                if fw[0] == 0xA1:
                    n = fw[3]
                    data = fw[6:6 + max(n, 6)]
                    out["Firmware"] = ".".join(str(b) for b in data[:4])
                    if len(data) >= 6 and (data[4] or data[5]):
                        out["Reported PID"] = f"{(data[4] << 8) | data[5]:04x}"
                else:
                    out["Firmware"] = f"unavailable (status {st})"
                out["Firmware reply (raw)"] = fw[:16].hex(" ")
        except (BackendError, OSError) as e:
            out["Error"] = str(e)
        bat = self.battery()
        if bat:
            out["Battery"] = (f"{bat['percent']}%" + (" (charging)" if bat["charging"] else "")
                              if bat["status"] == "ok" else bat["status"])
        return out

    @property
    def has_battery(self) -> bool:
        return self.mouse.product == 0x2036 or "receiver" in self.connection

    def battery(self):
        """{"percent", "charging", "status"} or None. status is ok / asleep / error text."""
        if not self.has_battery or self.problems():
            return None
        try:
            with self._open() as dev:
                rep = self._query(dev, build_frame(BANK_SYSTEM, REG_BATTERY, b"", length=2))
        except (BackendError, OSError) as e:
            return {"percent": None, "charging": False, "status": f"error: {e}"}
        if rep[0] == 0xA1:
            return {"percent": max(1, min(100, rep[7])), "charging": bool(rep[6]), "status": "ok"}
        if rep[0] == 0xA4:
            return {"percent": None, "charging": False, "status": "asleep"}
        return {"percent": None, "charging": False, "status": STATUS.get(rep[0], f"status {rep[0]:#04x}")}

    def apply(self, values, only_changed: bool = False):
        values = self.clean(values)
        if not values:
            return []
        if only_changed:
            values = self._changed_only(values)
            if not values:
                return ["Glorious CORE 2: hardware already matches, nothing sent"]
        state = self._load_state()
        state.update(values)
        slot = int(state["onboard_slot"])
        stages = state["dpi_stages"]
        active = max(1, min(len(stages), int(state["active_stage"])))
        state["active_stage"] = active
        log = [f"Glorious CORE 2 -> {self.hidraw_path} (onboard slot {slot})"]

        with self._open() as dev:
            self._send(dev, build_frame(BANK_SYSTEM, REG_PROFILE_SELECT, [slot]), PROFILE_SWITCH_GAP, log,
                       "select onboard slot")
            if set(values) == {"active_stage"}:
                # DPI-button actions and profile switches that only move the stage: one frame, not three
                self._send(dev, build_frame(BANK_PROFILE, REG_ACTIVE_STAGE, [slot, active]), FRAME_GAP, log,
                           f"active stage {active}")
            elif "dpi_stages" in values or "active_stage" in values or "onboard_slot" in values:
                self._send(dev, encode_dpi_table(slot, [s["dpi"] for s in stages]), FRAME_GAP, log,
                           f"DPI stages {[s['dpi'] for s in stages]}")
                self._send(dev, encode_stage_colors(slot, [s.get("color", "#ffffff") for s in stages]), FRAME_GAP,
                           log, "stage colours")
                self._send(dev, build_frame(BANK_PROFILE, REG_ACTIVE_STAGE, [slot, active]), ACTIVE_STAGE_GAP, log,
                           f"active stage {active}")
            if "polling_rate" in values or "onboard_slot" in values:
                hz = int(state["polling_rate"])
                self._send(dev, encode_polling(slot, hz), FRAME_GAP, log, f"polling {hz} Hz")
            if "debounce" in values or "onboard_slot" in values:
                ms = int(state["debounce"])
                self._send(dev, build_frame(BANK_SYSTEM, REG_DEBOUNCE, [slot, ms, 0, 0, 0, 0, 0]), FRAME_GAP, log,
                           f"debounce {ms} ms")
            if "motion_sync" in values:
                on = 1 if state["motion_sync"] else 0
                self._send(dev, build_frame(BANK_PROFILE, REG_MOTION_SYNC, [slot, on]), FRAME_GAP, log,
                           f"motion sync {'on' if on else 'off'}")
        self._save_state(state)
        return log
