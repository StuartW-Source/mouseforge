"""Switch health: saved click tests, verdicts, warnings when a switch starts double-clicking; CLI, doctor, tester."""

import contextlib
import io
import os
import sys

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import switch_health as sh  # noqa: E402

ID = "1234:9999"
L, R = 0x110, 0x111
DAY = 86400
check("nothing saved yet", sh.load(ID) == [] and sh.warnings(ID) == [] and sh.assess([]) == {})
check("too few clicks: not saved", sh.record(ID, {L: {"clicks": 5, "chatter": 0, "min_gap": None}}, 60) is None)
e = sh.record(ID, {L: {"clicks": 120, "chatter": 0, "min_gap": 0.09}, R: {"clicks": 40, "chatter": 0, "min_gap": None},
                   0x112: {"clicks": 3, "chatter": 0, "min_gap": None}}, 60, now=1000)
check("saved: buttons by name, gap in ms, rarely-clicked buttons left out",
      e == {"t": 1000, "ms": 60, "b": {"BTN_LEFT": [120, 0, 90.0], "BTN_RIGHT": [40, 0, None]}}, e)
check("healthy: no warnings", sh.warnings(ID) == [])
check("levels", sh.level(100, 0) == "ok" and sh.level(1000, 1) == "ok" and sh.level(100, 1) == "watch" and
      sh.level(100, 3) == "worn" and sh.level(40, 1) == "watch")   # one double click alone isn't "worn"
sh.record(ID, {L: {"clicks": 100, "chatter": 1, "min_gap": 0.012}}, 60, now=1000 + 30 * DAY)
w = sh.warnings(ID)
check("a first double click: watch, and it says it's new", len(w) == 1 and "Left" in w[0] and "Occasional" in w[0]
      and "new" in w[0], w)
sh.record(ID, {L: {"clicks": 100, "chatter": 4, "min_gap": 0.008}}, 60, now=1000 + 60 * DAY)
a = sh.assess(sh.load(ID))["BTN_LEFT"]
check("getting worse: worn, since the first bad test, after a good one",
      a["level"] == "worn" and a["since"] == 1000 + 30 * DAY and a["was_ok"] and a["tests"] == 3, a)
check("right button untouched", sh.assess(sh.load(ID))["BTN_RIGHT"]["level"] == "ok")
check("worn warning suggests debounce", "wearing out" in sh.warnings(ID)[0] and "debounce" in sh.warnings(ID)[0])
sh.record(ID, {L: {"clicks": 100, "chatter": 0, "min_gap": 0.09}}, 60, now=1000 + 61 * DAY)
check("fine again (debounce raised): the warning goes", sh.warnings(ID) == [] and
      sh.assess(sh.load(ID))["BTN_LEFT"]["since"] is None)
with open(sh._file(ID), "a") as f:
    f.write("junk\n{\"t\": 5}\n")
check("broken lines skipped", len(sh.load(ID)) == 4)
for i in range(sh.KEEP + 25):
    sh.record("1:2", {L: {"clicks": 30, "chatter": 0, "min_gap": None}}, 60, now=i)
check("history trimmed", len(sh._file("1:2").read_text().splitlines()) <= sh.KEEP + 20 and
      len(sh.load("1:2")) == sh.KEEP)

# --- doctor and CLI ---------------------------------------------------------------------------------
from mouseforge import cli, doctor  # noqa: E402


class M:
    id, name = ID, "Test mouse"


sh.record(ID, {L: {"clicks": 100, "chatter": 5, "min_gap": 0.008}}, 60, now=1000 + 70 * DAY)
c = doctor.switch_checks(M())
check("setup check warns per double-clicking button", len(c) == 1 and c[0].status == doctor.WARN and
      "Left" in c[0].title, c)
check("setup check silent with no tests", doctor.switch_checks(type("N", (), {"id": "9:9"})()) == [])
cli._pick = lambda args: M()
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = cli.main(["clicks"])
check("CLI: history and warning, exit 2", rc == 2 and "5/100" in out.getvalue() and "warning:" in out.getvalue(),
      out.getvalue())

# --- tester ------------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui import tester  # noqa: E402


class FakeMon:
    errors, via, note, dropped, thread = [], "direct", "", 0, None

    def __init__(self, mouse, on_key=None):
        self.on_key, self.rate = on_key, None

    def start(self):
        return True

    def stop(self):
        pass

    def snapshot(self):
        return {"hz": None, "peak": None, "counts": (0, 0)}

    def reset(self):
        pass


tester.HzMonitor = FakeMon


class Mouse:
    id, name = "5555:6666", "Tester mouse"


d = tester.MouseTester(None, Mouse())
check("tester: history tab exists, empty", any(d.tabs.tabText(i) == "Switch health" for i in range(d.tabs.count()))
      and d.hist_table.rowCount() == 0)
t = 0.0
for i in range(30):
    d._on_key(L, 1, t); d._on_key(L, 0, t + 0.05)
    t += 0.3   # clean clicks
check("tester: save button stores a test and starts a new one",
      d._save_clicks() and len(sh.load(Mouse.id)) == 1 and d.clicks.stats == {} and d.hist_table.rowCount() == 1)
for i in range(25):
    d._on_key(L, 1, t); d._on_key(L, 0, t + 0.04)
    t += 0.05 if i % 5 == 0 else 0.3    # every fifth press comes 10 ms after the last release
d.done(0)
hist = sh.load(Mouse.id)
check("tester: closing saves the rest, and the warning shows", len(hist) == 2 and hist[-1]["b"]["BTN_LEFT"][1] >= 4
      and "Switch health" in d.health.text(), (hist, d.health.text()))
check.finish()
