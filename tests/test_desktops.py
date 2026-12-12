"""Pointer backends (Hyprland, Sway, X11, Cinnamon/GNOME) and focus watchers, against simulated command output."""

import json
import os
import shutil
import subprocess

from _common import Checker, isolate

isolate()
for k in ("XDG_CURRENT_DESKTOP", "KDE_FULL_SESSION", "KDE_SESSION_VERSION", "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK",
          "WAYLAND_DISPLAY", "DISPLAY", "XDG_SESSION_TYPE"):
    os.environ.pop(k, None)
from mouseforge import devices, focus  # noqa: E402
from mouseforge.backends import desktop as D  # noqa: E402

real_which = shutil.which
shutil.which = lambda n: f"/usr/bin/{n}" if n in ("hyprctl", "swaymsg", "xinput", "gsettings", "xprop") else real_which(n)
check = Checker()
CALLS = []


def fake(responses):
    """Answer commands by prefix; the last element of a prefix may be a string prefix of the argument."""
    def run(cmd):
        CALLS.append(cmd)
        for match, out in responses:
            if len(cmd) >= len(match) and all(c == m or (i == len(match) - 1 and c.startswith(m))
                                               for i, (c, m) in enumerate(zip(cmd, match))):
                return subprocess.CompletedProcess(cmd, 0, out, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


m = devices.Mouse(vendor=0x258A, product=0x2036, name="Glorious Model D 2 PRO - 4K/8KHz Edition", bus=3, group="g")
dev = "glorious-model-d-2-pro---4k/8khz-edition"

# Hyprland
os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = "abc"
D._run = fake([(["hyprctl", "devices", "-j"], json.dumps({"mice": [{"name": dev}]})), (["hyprctl", "keyword"], "ok")])
b = D.HyprlandPointer.probe(m)
check("Hyprland matches the device by normalised name", b and b.devname == dev, b)
CALLS.clear(); b.apply({"speed": -0.25, "accel_profile": "flat", "natural_scroll": True})
check("Hyprland keyword commands", ["hyprctl", "keyword", f"device[{dev}]:sensitivity", "-0.250"] in CALLS
      and ["hyprctl", "keyword", f"device[{dev}]:accel_profile", "flat"] in CALLS
      and ["hyprctl", "keyword", f"device[{dev}]:natural_scroll", "1"] in CALLS, CALLS)
check("Hyprland remembers values", b.read()["speed"] == -0.25 and b.read()["accel_profile"] == "flat")
check("Hyprland not persistent", b.persistent is False)
D._run = fake([(["hyprctl", "keyword", "device["], "error: invalid"), (["hyprctl", "keyword", "device:"], "ok")])
CALLS.clear(); b.apply({"left_handed": True})
check("Hyprland falls back to the old device: syntax", CALLS[-1][2].startswith("device:glorious"), CALLS)
twin = "mouseforge:-" + dev
D._run = fake([(["hyprctl", "devices", "-j"], json.dumps({"mice": [{"name": dev}, {"name": twin}]})),
               (["hyprctl", "keyword"], "ok")])
b = D.HyprlandPointer.probe(m)
CALLS.clear(); D.HyprlandPointer(m, dev).apply({"button_scroll": "BTN_EXTRA"})
check("Hyprland button scrolling", ["hyprctl", "keyword", f"device[{dev}]:scroll_button", str(0x114)] in CALLS
      and ["hyprctl", "keyword", f"device[{dev}]:scroll_method", "on_button_down"] in CALLS, CALLS)
CALLS.clear(); b.apply({"speed": 0.5})
check("Hyprland also sets the remap twin", ["hyprctl", "keyword", f"device[{twin}]:sensitivity", "0.500"] in CALLS
      and ["hyprctl", "keyword", f"device[{dev}]:sensitivity", "0.500"] in CALLS, CALLS)
os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE")

# Sway
os.environ["SWAYSOCK"] = "/x"
ident = "9610:8246:Glorious_Model_D_2_PRO_-_4K/8KHz_Edition"
inputs = [{"identifier": ident, "name": m.name, "vendor": 9610, "product": 8246, "type": "pointer", "scroll_factor": 1.5,
           "libinput": {"accel_speed": 0.2, "accel_profile": "flat", "natural_scroll": "enabled",
                        "left_handed": "disabled", "middle_emulation": "disabled"}}]
D._run = fake([(["swaymsg", "-r", "-t", "get_inputs"], json.dumps(inputs))])
b = D.SwayPointer.probe(m)
check("Sway matches by vendor/product/name", b and b.ident == ident, b)
check("Sway reads libinput state", b.read() == {"speed": 0.2, "accel_profile": "flat", "natural_scroll": True,
                                                "left_handed": False, "middle_emulation": False, "scroll_factor": 1.5,
                                                "button_scroll": "off"},
      b.read())
CALLS.clear(); b.apply({"speed": 0.2, "left_handed": True}, only_changed=True)
sets = [c for c in CALLS if c[:2] == ["swaymsg", "input"]]
check("Sway sends only the change", sets == [["swaymsg", "input", ident, "left_handed", "enabled"]], sets)
tident = "9610:8246:MouseForge:_Glorious_Model_D_2_PRO_-_4K/8KHz_Edition"
D._run = fake([(["swaymsg", "-r", "-t", "get_inputs"],
                json.dumps(inputs + [{**inputs[0], "identifier": tident, "name": "MouseForge: " + m.name}]))])
b = D.SwayPointer.probe(m)
CALLS.clear(); b.apply({"natural_scroll": False})
sets = [c for c in CALLS if c[:2] == ["swaymsg", "input"]]
CALLS.clear(); D.SwayPointer(m, ident).apply({"button_scroll": "BTN_SIDE"})
check("Sway button scrolling", [c for c in CALLS if c[:2] == ["swaymsg", "input"]] ==
      [["swaymsg", "input", ident, "scroll_button", "BTN_SIDE"],
       ["swaymsg", "input", ident, "scroll_method", "on_button_down"]], CALLS)
inputs_b = [{**inputs[0], "libinput": {**inputs[0]["libinput"], "scroll_method": "on_button_down",
                                       "scroll_button": 0x112}}]
D._run = fake([(["swaymsg", "-r", "-t", "get_inputs"], json.dumps(inputs_b))])
check("Sway reads button scrolling", D.SwayPointer(m, ident).read()["button_scroll"] == "BTN_MIDDLE")
D._run = fake([(["swaymsg", "-r", "-t", "get_inputs"],
                json.dumps(inputs + [{**inputs[0], "identifier": tident, "name": "MouseForge: " + m.name}]))])
check("Sway also sets the remap twin", sets == [["swaymsg", "input", ident, "natural_scroll", "disabled"],
                                                ["swaymsg", "input", tident, "natural_scroll", "disabled"]], sets)
os.environ.pop("SWAYSOCK")

# X11
os.environ["XDG_SESSION_TYPE"] = "x11"; os.environ["DISPLAY"] = ":0"
xlist = ("⎡ Virtual core pointer                    \tid=2\t[master pointer  (3)]\n"
         f"⎜   ↳ {m.name}                \tid=10\t[slave  pointer  (2)]\n"
         f"⎜   ↳ {m.name} Keyboard       \tid=11\t[slave  pointer  (2)]\n")
props = ("Device 'x':\n\tlibinput Accel Speed (300):\t0.500000\n\tlibinput Accel Profile Enabled (301):\t1, 0, 0\n"
         "\tlibinput Natural Scrolling Enabled (302):\t0\n\tlibinput Left Handed Enabled (303):\t1\n")
D._run = fake([(["xinput", "list-props"], props), (["xinput", "list"], xlist)])
b = D.XinputPointer.probe(m)
check("X11 finds the exact pointer id", b and b.ids == ["10"], b and b.ids)
check("X11 offers only properties that exist",
      {c.key for c in b.capabilities()} == {"speed", "accel_profile", "natural_scroll", "left_handed"})
check("X11 reads", b.read() == {"speed": 0.5, "accel_profile": "adaptive", "natural_scroll": False,
                                "left_handed": True}, b.read())
CALLS.clear(); b.apply({"accel_profile": "flat", "speed": 0.0})
check("X11 sets flat with three flags", ["xinput", "set-prop", "10", "libinput Accel Profile Enabled", "0", "1", "0"]
      in CALLS, CALLS)
props_b = props + ("\tlibinput Scroll Methods Available (310):\t0, 0, 1\n"
                   "\tlibinput Scroll Method Enabled (311):\t0, 0, 1\n\tlibinput Button Scrolling Button (312):\t8\n")
D._run = fake([(["xinput", "list-props"], props_b), (["xinput", "list"], xlist)])
b = D.XinputPointer(m, ["10"])
check("X11 offers button scrolling when libinput can", "button_scroll" in {c.key for c in b.capabilities()})
check("X11 reads the scroll button (X button 8 = back)", b.read()["button_scroll"] == "BTN_SIDE", b.read())
CALLS.clear(); b.apply({"button_scroll": "BTN_MIDDLE"})
check("X11 sets button 2 and the button scroll method",
      ["xinput", "set-prop", "10", "libinput Button Scrolling Button", "2"] in CALLS and
      ["xinput", "set-prop", "10", "libinput Scroll Method Enabled", "0", "0", "1"] in CALLS, CALLS)
D._run = fake([(["xinput", "list-props"], props),
               (["xinput", "list"], xlist + f"⎜   ↳ MouseForge: {m.name}\tid=14\t[slave  pointer  (2)]\n")])
b = D.XinputPointer.probe(m)
check("X11 also targets the remap twin", b and b.ids == ["10", "14"], b and b.ids)
for k in ("XDG_SESSION_TYPE", "DISPLAY"):
    os.environ.pop(k)

# Cinnamon / Budgie
os.environ["XDG_CURRENT_DESKTOP"] = "X-Cinnamon"
D._run = fake([(["gsettings", "list-keys"], "speed\naccel-profile\nnatural-scroll\nleft-handed\ndouble-click\n"),
               (["gsettings", "get", "org.cinnamon.desktop.peripherals.mouse", "speed"], "0.3\n"),
               (["gsettings", "get"], "false\n")])
b = D.GsettingsPointer.probe(m)
check("Cinnamon uses its own schema", b and b.schema == "org.cinnamon.desktop.peripherals.mouse")
check("Cinnamon: missing key not offered", "middle_emulation" not in {c.key for c in b.capabilities()})
CALLS.clear(); b.apply({"speed": -0.5})
check("Cinnamon gsettings set", ["gsettings", "set", "org.cinnamon.desktop.peripherals.mouse", "speed", "-0.500"]
      in CALLS, CALLS)
os.environ["XDG_CURRENT_DESKTOP"] = "Budgie:GNOME"
D._run = fake([(["gsettings", "list-keys"], "speed\naccel-profile\nnatural-scroll\nleft-handed\n")])
check("Budgie -> GNOME schema", D.GsettingsPointer.probe(m).schema == "org.gnome.desktop.peripherals.mouse")
os.environ.pop("XDG_CURRENT_DESKTOP")

# focus watchers
got = []
h = focus.HyprlandSource(lambda *a: got.append(a))
real_run = subprocess.run
subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a[0], 0, json.dumps({"pid": 4242}), "")
h.handle("activewindow>>steam_app_570,Dota 2"); h.handle("activewindow>>,"); h.handle("workspace>>2")
subprocess.run = real_run
check("Hyprland focus events (pid from hyprctl)",
      got == [("steam_app_570", "steam_app_570", "Dota 2", 4242), ("", "", "", 0)], got)
got.clear()
s = focus.SwaySource(lambda *a: got.append(a))
s.handle(json.dumps({"change": "focus", "container": {"focused": True, "app_id": "firefox", "name": "News",
                                                     "pid": 77}}))
s.handle(json.dumps({"change": "title", "container": {"focused": True, "app_id": None,
                     "window_properties": {"class": "Steam", "instance": "steam"}, "name": "Library"}}))
s.handle(json.dumps({"change": "title", "container": {"focused": False, "app_id": "x", "name": "bg"}}))
check("Sway focus + title events", got == [("firefox", "firefox", "News", 77), ("Steam", "steam", "Library", 0)], got)
subprocess.run = lambda *a, **k: subprocess.CompletedProcess(
    a[0], 0, 'WM_CLASS(STRING) = "steam_app_570", "steam_app_570"\n_NET_WM_NAME(UTF8_STRING) = "Dota 2"\n'
    '_NET_WM_PID(CARDINAL) = 31337\n', "")
check("X11 window info parse", focus.X11Source.window_info("0x1") == ("steam_app_570", "steam_app_570", "Dota 2", 31337))
subprocess.run = real_run
os.environ["XDG_CURRENT_DESKTOP"] = "GNOME"; os.environ["WAYLAND_DISPLAY"] = "wayland-0"
check("GNOME Wayland honestly reported unsupported", focus.support()[0] is False)
check.finish()
