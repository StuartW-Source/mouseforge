"""rivalcfg backend against a fake rivalcfg package (tests/fakes/rivalcfg)."""

import sys

from _common import ROOT, Checker, isolate

isolate()
sys.path.insert(0, str(ROOT / "tests/fakes"))
import rivalcfg  # noqa: E402

from mouseforge import devices  # noqa: E402
from mouseforge.backends import context_for  # noqa: E402
from mouseforge.backends.rivalcfg_backend import RivalCfg  # noqa: E402

check = Checker()
m = devices.Mouse(vendor=0x1038, product=0x1824, name="SteelSeries Rival 3", bus=3, group="fake-ss")
ctx = context_for(m)
check("rivalcfg claims the SteelSeries mouse", isinstance(ctx.hardware, RivalCfg), ctx.hardware)
caps = {c.key: c for c in ctx.hardware.capabilities()}
check("caps from the rivalcfg profile", set(caps) == {"dpi_stages", "polling_rate", "rc_z1_color", "rc_light_effect"},
      sorted(caps))
check("DPI range/presets", caps["dpi_stages"].params["max"] == 8500 and caps["dpi_stages"].params["max_stages"] == 5)
check("colour in the lighting group", caps["rc_z1_color"].group == "lighting" and caps["rc_z1_color"].kind == "color")
r = ctx.hardware.read()
check("defaults shown before the first write",
      [s["dpi"] for s in r["dpi_stages"]] == [800, 1600, 3200] and r["polling_rate"] == 1000, r)
ctx.apply({"hardware": {"dpi_stages": [{"dpi": 400}, {"dpi": 1200}], "polling_rate": 500,
                        "rc_z1_color": "#00ff00", "rc_light_effect": "breath"}})
c = rivalcfg.CALLS
check("set_sensitivity('400,1200')", ("set_sensitivity", "400,1200") in c, c)
check("set_polling_rate(500)", ("set_polling_rate", 500) in c, c)
check("set_z1_color('#00ff00')", ("set_z1_color", "#00ff00") in c, c)
check("set_light_effect('breath')", ("set_light_effect", "breath") in c, c)
check("saved + closed", c[-2:] == [("save", None), ("close", None)], c[-2:])
check("remembers what it sent", ctx.hardware.read()["polling_rate"] == 500)
n = len(c)
ctx.apply({"hardware": {"polling_rate": 500}}, only_changed=True)
check("only_changed skips unchanged", len(rivalcfg.CALLS) == n, rivalcfg.CALLS[n:])
check("battery", ctx.battery() == {"percent": 55, "charging": False, "status": "ok"}, ctx.battery())
check("firmware", ctx.hardware.info().get("Firmware") == "1.34", ctx.hardware.info())
c2 = context_for(devices.Mouse(vendor=0x1038, product=0x9999, name="SteelSeries Unknown", bus=3, group="x"))
check("unsupported SteelSeries -> advice, no backend", c2.hardware is None and c2.advice["vendor"] == "SteelSeries")
check.finish()
