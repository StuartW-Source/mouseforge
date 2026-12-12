"""OpenRazer backend against tools/fake_openrazer.py (a stand-in daemon with one DeathAdder)."""

import json
import subprocess
import sys
import tempfile

from _common import private_bus_if_taken, ROOT, Checker, isolate

isolate()
private_bus_if_taken("org.razer")
log = tempfile.mktemp(prefix="mf-razer-calls-")
open(log, "w").close()
p = subprocess.Popen([sys.executable, str(ROOT / "tools/fake_openrazer.py"), log], stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL, text=True)
status = p.stdout.readline().strip()
if status == "taken":
    print("SKIP a real openrazer-daemon owns org.razer on this session bus; stop it to run this suite")
    print("ALL PASS")
    raise SystemExit(0)
if status != "ready":
    raise SystemExit("fake OpenRazer daemon didn't start")

from mouseforge import devices  # noqa: E402
from mouseforge.backends import context_for  # noqa: E402
from mouseforge.backends.openrazer import OpenRazer  # noqa: E402

check = Checker()
m = devices.Mouse(vendor=0x1532, product=0x0084, name="Razer DeathAdder V2", bus=3, group="fake-razer")
try:
    ctx = context_for(m)
    check("OpenRazer claims the Razer mouse", isinstance(ctx.hardware, OpenRazer), ctx.hardware)
    caps = {c.key: c for c in ctx.hardware.capabilities()}
    check("capabilities discovered", set(caps) >= {"dpi_stages", "active_stage", "polling_rate", "logo_effect",
                                                   "logo_color", "logo_brightness", "scroll_effect", "scroll_color"},
          sorted(caps))
    check("no brightness for scroll (no method)", "scroll_brightness" not in caps)
    check("left side zone discovered", [o[0] for o in caps["left_effect"].params["options"]] == ["static", "spectrum", "off"]
          and "left_brightness" not in caps)
    check("scroll offers only static/off", [o[0] for o in caps["scroll_effect"].params["options"]] == ["static", "off"])
    check("max DPI from device", caps["dpi_stages"].params["max"] == 20000)
    r = ctx.hardware.read()
    check("reads DPI stages", [s["dpi"] for s in r["dpi_stages"]] == [800, 1600, 3200] and r["active_stage"] == 2, r)
    check("reads poll rate", r["polling_rate"] == 1000, r)
    check("battery", ctx.battery() == {"percent": 63, "charging": True, "status": "ok"}, ctx.battery())
    ctx.apply({"hardware": {"dpi_stages": [{"dpi": 400}, {"dpi": 1200}], "active_stage": 2, "polling_rate": 500,
                            "logo_effect": "static", "logo_color": "#ff8000", "logo_brightness": 40,
                            "scroll_effect": "off"}})
    calls = [json.loads(line) for line in open(log)]

    def called(name):
        return [c[1] for c in calls if c[0] == name]
    check("setDPIStages(active, stages)", called("setDPIStages")[-1] == [2, [[400, 400], [1200, 1200]]])
    check("setPollRate(500)", called("setPollRate")[-1] == [500])
    check("setLogoStatic(255,128,0)", called("setLogoStatic")[-1] == [255, 128, 0])
    check("setLogoBrightness(40)", called("setLogoBrightness")[-1] == [40.0])
    check("setScrollNone()", called("setScrollNone") == [[]])
    n = len(calls)
    ctx.apply({"hardware": {"dpi_stages": [{"dpi": 400}, {"dpi": 1200}], "active_stage": 2, "polling_rate": 500,
                            "logo_effect": "static", "logo_color": "#ff8000"}}, only_changed=True)
    sets = [c for c in [json.loads(line) for line in open(log)][n:] if c[0].startswith("set")]
    check("only_changed sends nothing when unchanged", sets == [], sets)
    check("info", ctx.hardware.info().get("Firmware") == "v1.2")
finally:
    p.terminate()
check.finish()
