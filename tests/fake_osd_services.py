"""Fake org.kde.plasmashell OSD and org.freedesktop.Notifications; logs every call as a JSON line.

Usage: python3 fake_osd_services.py LOGFILE [plasma] [notifications]
"""

import json
import sys

from gi.repository import Gio, GLib

LOG = sys.argv[1]
WANT = set(sys.argv[2:])
XML = """<node>
<interface name="org.kde.osdService"><method name="showText"><arg type="s" direction="in"/><arg type="s" direction="in"/></method></interface>
<interface name="org.freedesktop.Notifications"><method name="Notify">
<arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/>
<arg type="u" direction="out"/></method></interface></node>"""
node = Gio.DBusNodeInfo.new_for_xml(XML)
counter = [0]


def call(conn, sender, path, iface, method, params, inv):
    args = params.unpack()
    with open(LOG, "a") as f:
        f.write(json.dumps({"method": method, "args": [a if not isinstance(a, dict) else sorted(a) for a in args]}) + "\n")
    if method == "Notify":
        counter[0] += 1
        inv.return_value(GLib.Variant("(u)", (args[1] or counter[0] + 40,)))
    else:
        inv.return_value(None)


bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
if "plasma" in WANT:
    bus.register_object("/org/kde/osdService", node.interfaces[0], call, None, None)
    Gio.bus_own_name_on_connection(bus, "org.kde.plasmashell", 0, None, None)
if "notifications" in WANT:
    bus.register_object("/org/freedesktop/Notifications", node.interfaces[1], call, None, None)
    Gio.bus_own_name_on_connection(bus, "org.freedesktop.Notifications", 0, None, None)
print("ready", flush=True)
GLib.MainLoop().run()
