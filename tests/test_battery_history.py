"""Battery history: recording, de-duplication, the time-left estimate, the graph and the CLI."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import battery_history as bh  # noqa: E402

DEV = "1234:5678"
NOW = time.time()
B = lambda p, c=False: {"percent": p, "charging": c}  # noqa: E731

# --- recording ------------------------------------------------------------------------------------
check("first reading stored", bh.record(DEV, B(80), NOW - 3600))
check("same reading a minute later skipped", not bh.record(DEV, B(80), NOW - 3540))
check("changed reading within 5 min skipped", not bh.record(DEV, B(79), NOW - 3500))
check("changed reading after 5 min stored", bh.record(DEV, B(79), NOW - 3200))
check("plugging in is stored at once", bh.record(DEV, B(79, True), NOW - 3190))
check("unreadable / asleep readings ignored", not bh.record(DEV, {"percent": None, "status": "asleep"}) and
      not bh.record(DEV, {"percent": 50, "stale": True}) and not bh.record(DEV, None))
check("readings load in order", [s["p"] for s in bh.load(DEV)] == [80, 79, 79])
check("file is line-per-sample JSON in the state folder", bh._file(DEV).parent.name == "battery" and
      len(bh._file(DEV).read_text().splitlines()) == 3)

# --- estimate -------------------------------------------------------------------------------------
H = 3600
dis = [{"t": NOW - 48 * H + i * H, "p": 90 - i * 10 // 48, "c": False} for i in range(49)]   # 90% -> 80% in 2 days
est = bh.estimate(dis, NOW)
check("discharge: ~5% a day from 80% = ~16 days", est and not est["charging"] and
      15 * 86400 < est["seconds"] < 17.5 * 86400 and -5.5 < est["rate_per_day"] < -4.5, est)
check("described in days", bh.describe_estimate(est).startswith("about 1") and "days left" in bh.describe_estimate(est))
old_charge = [{"t": NOW - 60 * H + i * 600, "p": 40 + i * 5, "c": True} for i in range(12)]
check("only the run since the last charge counts", bh.estimate(old_charge + dis, NOW)["seconds"] == est["seconds"])
unseen = dis + [{"t": NOW + 600, "p": 95, "c": False}]
check("a charge we didn't see starts a new run (no estimate from one reading)", bh.estimate(unseen, NOW + 600) is None)
chg = [{"t": NOW - 40 * 60 + i * 300, "p": 50 + i * 3, "c": True} for i in range(9)]
e2 = bh.estimate(chg, NOW)
check("charging: 74% at 0.6%/min = ~43 min to full", e2 and e2["charging"] and 40 * 60 < e2["seconds"] < 46 * 60, e2)
check("described in minutes/hours to full", "to full" in bh.describe_estimate(e2), bh.describe_estimate(e2))
check("too little data: no estimate", bh.estimate(dis[-2:], NOW) is None and bh.estimate([], NOW) is None)
flat = [{"t": NOW - 10 * H + i * H, "p": 70, "c": False} for i in range(11)]
check("no drop yet: no estimate", bh.estimate(flat, NOW) is None)

# --- pruning --------------------------------------------------------------------------------------
DEV2 = "1234:9999"
bh._file(DEV2).write_text("".join(f'{{"t":{NOW - 40 * 86400 + i},"p":50,"c":false}}\n' for i in range(9000)) +
                          f'{{"t":{NOW - 3600},"p":60,"c":false}}\n')
bh.record(DEV2, B(59), NOW)
check("old samples pruned past 30 days", [s["p"] for s in bh.load(DEV2, 365)] == [60, 59])

# --- the service's recorder ------------------------------------------------------------------------
import mouseforge.backends as backends  # noqa: E402
from mouseforge import devices  # noqa: E402
from mouseforge.remap import daemon  # noqa: E402


class FakeCtx:
    def battery(self):
        return {"percent": 64, "charging": False}


backends.context_for = lambda m: FakeCtx()
mouse = devices.Mouse(vendor=0xABCD, product=0x0001, name="Wireless", bus=3, group="w")
rec = daemon.BatteryRecorder(lambda: [mouse])
rec.START_DELAY, rec.INTERVAL = 0, 0.05
rec.start(); time.sleep(0.3); rec.halt.set(); rec.join(1)
check("service records each mouse's battery (once, not every poll)", [s["p"] for s in bh.load("abcd:0001")] == [64])

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli  # noqa: E402

days = cli._battery_days(dis)
check("CLI: one row per day with range", len(days) in (3, 4) and all(lo <= last <= hi for _d, lo, hi, last in days),
      days)

# --- graph ----------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.battery import BatteryGraph  # noqa: E402

g = BatteryGraph()
g.resize(600, 180)
g.set_samples(old_charge + dis)
img = g.grab().toImage()
check("graph renders", not img.isNull() and img.width() == 600)
g.set_samples([])
check("empty graph renders its hint", not g.grab().toImage().isNull())
check.finish()
