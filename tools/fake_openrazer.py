# Minimal stand-in for the OpenRazer daemon (org.razer on the session bus): one "DeathAdder" mouse.
# Used by tools/screenshots.py and for testing the OpenRazer backend without Razer hardware.
# Usage: python3 fake_openrazer.py CALL_LOG_FILE   (prints "ready" once it owns the bus name)
import json, sys
from gi.repository import Gio, GLib
LOG = open(sys.argv[1], "a", buffering=1)
state = {"poll": 1000, "stages": (2, [(800, 800), (1600, 1600), (3200, 3200)]), "logo_b": 80.0}
ROOT_XML = """<node><interface name='razer.devices'><method name='getDevices'><arg type='as' direction='out'/></method></interface></node>"""
DEV_XML = """<node>
<interface name='razer.device.misc'>
 <method name='getVidPid'><arg type='ai' direction='out'/></method>
 <method name='getDeviceName'><arg type='s' direction='out'/></method>
 <method name='getFirmware'><arg type='s' direction='out'/></method>
 <method name='getPollRate'><arg type='i' direction='out'/></method>
 <method name='setPollRate'><arg type='q' direction='in'/></method>
</interface>
<interface name='razer.device.dpi'>
 <method name='getDPIStages'><arg type='(ya(qq))' direction='out'/></method>
 <method name='setDPIStages'><arg type='y' direction='in'/><arg type='a(qq)' direction='in'/></method>
 <method name='maxDPI'><arg type='i' direction='out'/></method>
</interface>
<interface name='razer.device.power'>
 <method name='getBattery'><arg type='d' direction='out'/></method>
 <method name='isCharging'><arg type='b' direction='out'/></method>
</interface>
<interface name='razer.device.lighting.logo'>
 <method name='setLogoStatic'><arg type='y' direction='in'/><arg type='y' direction='in'/><arg type='y' direction='in'/></method>
 <method name='setLogoSpectrum'/>
 <method name='setLogoNone'/>
 <method name='setLogoBreathSingle'><arg type='y' direction='in'/><arg type='y' direction='in'/><arg type='y' direction='in'/></method>
 <method name='setLogoBrightness'><arg type='d' direction='in'/></method>
 <method name='getLogoBrightness'><arg type='d' direction='out'/></method>
</interface>
<interface name='razer.device.lighting.left'>
 <method name='setLeftStatic'><arg type='y' direction='in'/><arg type='y' direction='in'/><arg type='y' direction='in'/></method>
 <method name='setLeftSpectrum'/>
 <method name='setLeftNone'/>
</interface>
<interface name='razer.device.lighting.scroll'>
 <method name='setScrollStatic'><arg type='y' direction='in'/><arg type='y' direction='in'/><arg type='y' direction='in'/></method>
 <method name='setScrollNone'/>
</interface>
</node>"""
def root_call(conn, sender, path, iface, method, params, inv):
    inv.return_value(GLib.Variant("(as)", (["FAKE123"],)))
def dev_call(conn, sender, path, iface, method, params, inv):
    args = params.unpack()
    LOG.write(json.dumps([method, list(args)]) + "\n")
    r = {"getVidPid": ("(ai)", ([0x1532, 0x0084],)), "getDeviceName": ("(s)", ("Razer DeathAdder V2",)),
         "getFirmware": ("(s)", ("v1.2",)), "getPollRate": ("(i)", (state["poll"],)),
         "getDPIStages": ("((ya(qq)))", (state["stages"],)), "maxDPI": ("(i)", (20000,)),
         "getBattery": ("(d)", (63.0,)), "isCharging": ("(b)", (True,)),
         "getLogoBrightness": ("(d)", (state["logo_b"],))}.get(method)
    if method == "setPollRate": state["poll"] = args[0]
    if method == "setDPIStages": state["stages"] = (args[0], args[1])
    if method == "setLogoBrightness": state["logo_b"] = args[0]
    inv.return_value(GLib.Variant(*r) if r else None)
def on_bus(conn, name):
    conn.register_object("/org/razer", Gio.DBusNodeInfo.new_for_xml(ROOT_XML).interfaces[0], root_call, None, None)
    for i in Gio.DBusNodeInfo.new_for_xml(DEV_XML).interfaces:
        conn.register_object("/org/razer/device/FAKE123", i, dev_call, None, None)
loop = GLib.MainLoop()
Gio.bus_own_name(Gio.BusType.SESSION, "org.razer", Gio.BusNameOwnerFlags.DO_NOT_QUEUE, on_bus,
                 lambda *a: print("ready", flush=True), lambda *a: (print("taken", flush=True), loop.quit()))
loop.run()
