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

# Every rivalcfg handler type that carries a setting maps to a control
def caps_of(pid):
    c = context_for(devices.Mouse(vendor=0x1038, product=pid, name="SS", bus=3, group=f"ss{pid}"))
    return {k.key: k for k in c.hardware.capabilities()}, c
aerox, actx = caps_of(0x1836)
check("multidpi_range_choice_xy -> DPI presets", aerox.get("dpi_stages") and aerox["dpi_stages"].params["max_stages"] == 5)
check("reactive_rgbcolor -> colour", aerox.get("rc_reactive_color") and aerox["rc_reactive_color"].kind == "color")
check("buttons handler isn't exposed (remapped in software)", "rc_buttons_mapping" not in aerox)
r110, _ = caps_of(0x1729)
check("range_choice -> DPI slider", r110.get("rc_sensitivity") and r110["rc_sensitivity"].params["max"] == 7200)
r700, _ = caps_of(0x1700)
check("rgbgradientv2 -> colour", r700.get("rc_logo_color") and r700["rc_logo_color"].kind == "color")
rivalcfg.CALLS.clear()
actx.apply({"hardware": {"dpi_stages": [{"dpi": 400}, {"dpi": 1600}], "rc_reactive_color": "#00ff00"}})
check("Aerox apply sends DPI string and colour", ("set_sensitivity", "400,1600") in rivalcfg.CALLS and
      ("set_reactive_color", "#00ff00") in rivalcfg.CALLS, rivalcfg.CALLS)
check.finish()
