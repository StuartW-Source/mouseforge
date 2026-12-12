"""Who made a mouse, and what it takes to unlock its hardware settings on Linux.

Used when no hardware backend could claim a mouse: instead of a dead end, the user gets the
one thing to install (with the command for their distro), or an honest "this one is configured
on the mouse itself".
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    key: str
    name: str
    what: str
    packages: dict          # distro family -> package name (None = not packaged there)
    pip: str | None = None  # pip/pipx fallback
    after: str = ""         # extra step after installing
    external: bool = False  # a separate app the user configures the mouse in (MouseForge can't drive it)


TOOLS = {
    "libratbag": Tool(
        "libratbag", "libratbag (ratbagd)",
        "the engine behind Piper; supports many Logitech, SteelSeries, ASUS ROG, Roccat and older Glorious mice",
        {"arch": "libratbag", "debian": "ratbagd", "fedora": "libratbag-ratbagd", "suse": "libratbag-tools"},
        after="sudo systemctl enable --now ratbagd"),
    "openrazer": Tool(
        "openrazer", "OpenRazer",
        "the Razer driver and daemon; DPI, polling rate, lighting and battery for Razer mice",
        {"arch": "openrazer-daemon", "debian": "openrazer-meta", "fedora": "openrazer-meta", "suse": "openrazer-meta"},
        after="sudo gpasswd -a $USER openrazer   # then log out and back in"),
    "solaar": Tool(
        "solaar", "Solaar",
        "Logitech device manager; DPI, report rate, SmartShift and wheel settings for MX and other Logitech mice",
        {"arch": "solaar", "debian": "solaar", "fedora": "solaar", "suse": "solaar"},
        pip="solaar", after="unplug and replug the receiver (Solaar installs a udev rule)"),
    "ckb-next": Tool(
        "ckb-next", "ckb-next",
        "the Linux app for Corsair mice and keyboards (DPI, polling rate, lighting)",
        {"arch": "ckb-next", "debian": "ckb-next", "fedora": "ckb-next", "suse": "ckb-next"},
        after="sudo systemctl enable --now ckb-next-daemon", external=True),
    "rivalcfg": Tool(
        "rivalcfg", "rivalcfg",
        "SteelSeries mouse configuration (Rival, Sensei, Aerox, Prime...)",
        {"arch": "rivalcfg", "debian": None, "fedora": None, "suse": None},
        pip="rivalcfg", after="sudo rivalcfg --update-udev"),
}

# vendor id -> (vendor name, tools that can configure it, note)
VENDORS: dict[int, tuple[str, tuple[str, ...], str]] = {
    0x046D: ("Logitech", ("libratbag", "solaar"),
             "libratbag covers most G-series gaming mice; Solaar covers MX, M-series and other office mice."),
    0x1532: ("Razer", ("openrazer",), ""),
    0x1038: ("SteelSeries", ("rivalcfg", "libratbag"), ""),
    0x0B05: ("ASUS ROG", ("libratbag",), ""),
    0x1E7D: ("Roccat", ("libratbag",), ""),
    0x258A: ("Glorious / SinoWealth", ("libratbag",),
             "MouseForge has a native driver for the Model D 2 PRO / O 2 PRO 4K/8K; older Glorious models "
             "(Model O/D/I) go through libratbag."),
    0x1B1C: ("Corsair", ("ckb-next",), "Corsair mice are configured with ckb-next, a separate app."),
    0x1AF3: ("Zowie (BenQ)", (), "Zowie mice are driverless: DPI and polling rate are set with the buttons "
                                 "underneath the mouse."),
    0x3554: ("Compx (VXE, ATK and some Pulsar mice)", (),
             "These mice are configured with the maker's web configurator, which works on Linux in a "
             "Chromium-based browser (it uses WebHID)."),
    0x093A: ("Pixart (generic)", (), "Generic sensor/controller vendor ID used by many budget mice."),
    0x24AE: ("Rapoo", (), ""),
    0x04D9: ("Holtek (generic)", ("libratbag",),
             "Generic controller vendor ID used by many budget gaming mice; libratbag supports only the "
             "Mars Gaming MM4 among them."),
    0x28DA: ("G.Skill", ("libratbag",), "libratbag supports the MX-780."),
    0x1EA7: ("Sharkoon", ("libratbag",), "This vendor ID is also used by Etekcity; libratbag supports the "
                                         "Etekcity Scroll Alpha."),
    0x2516: ("Cooler Master", (), "Configured with Cooler Master's MasterPlus+ (Windows); some newer models "
                                  "have a web configurator that works in a Chromium-based browser."),
    0x0738: ("Mad Catz", (), ""),
    0x145F: ("Trust", (), ""),
    0x2717: ("Xiaomi", (), ""),
    0x1915: ("Nordic Semiconductor (generic wireless)", (),
             "Generic wireless chip vendor ID used by many 2.4 GHz mice (e.g. ATK, Lamzu, some Pulsar). They're "
             "usually configured with the maker's web configurator in a Chromium-based browser (WebHID)."),
    0x0461: ("Primax (OEM)", (), "Makes mice sold under Dell, HP, Lenovo and other brands."),
    0x1C4F: ("SiGma Micro (generic)", (), "Generic controller vendor ID used by many budget mice."),
    0x0C45: ("Microdia (generic)", (), "Generic controller vendor ID used by many budget mice."),
    0x1BCF: ("Sunplus (generic)", (), "Generic controller vendor ID used by many budget mice."),
    0x1D50: ("OpenMoko (open hardware)", ("libratbag",), "openinput-based mice are supported by libratbag."),
    0x045E: ("Microsoft", (), ""),
    0x413C: ("Dell", (), ""),
    0x17EF: ("Lenovo", (), ""),
    0x05AC: ("Apple", (), ""),
    0x0951: ("HyperX (Kingston)", (), "Configured with HyperX NGENUITY (Windows)."),
    0x03F0: ("HP / HyperX", (), "Configured with HyperX NGENUITY (Windows)."),
    0x3842: ("EVGA", (), ""),
    0x25A7: ("Areson (generic)", (), "Generic controller vendor ID used by many budget mice."),
}


def distro_family() -> str:
    try:
        data = open("/etc/os-release", encoding="utf-8").read().lower()
    except OSError:
        return "unknown"
    ids = ""
    for line in data.splitlines():
        if line.startswith(("id=", "id_like=")):
            ids += " " + line.split("=", 1)[1].strip('"')
    for fam, keys in (("arch", ("arch", "cachyos", "manjaro", "endeavouros", "garuda")),
                      ("fedora", ("fedora", "rhel", "nobara", "bazzite")),
                      ("suse", ("suse", "opensuse")),
                      ("debian", ("debian", "ubuntu", "mint", "pop", "elementary", "zorin"))):
        if any(k in ids for k in keys):
            return fam
    return "unknown"


INSTALLERS = {"arch": "sudo pacman -S", "debian": "sudo apt install", "fedora": "sudo dnf install",
              "suse": "sudo zypper install"}


def install_command(tool: Tool) -> str:
    fam = distro_family()
    pkg = tool.packages.get(fam)
    if pkg and fam in INSTALLERS:
        cmd = f"{INSTALLERS[fam]} {pkg}"
    elif tool.pip:
        cmd = f"pipx install {tool.pip}"
    else:
        cmd = f"install {tool.name} from your distribution's packages"
    return cmd + (f"\n{tool.after}" if tool.after else "")


def tool_installed(key: str) -> bool:
    if key == "libratbag":
        return bool(shutil.which("ratbagd") or os.path.exists("/usr/bin/ratbagd") or shutil.which("ratbagctl"))
    if key == "openrazer":
        return bool(shutil.which("openrazer-daemon") or os.path.exists("/usr/bin/openrazer-daemon"))
    if key == "ckb-next":
        return bool(shutil.which("ckb-next") or shutil.which("ckb-next-daemon"))
    if key == "solaar":
        return bool(shutil.which("solaar"))
    if key == "rivalcfg":
        try:
            import importlib.util
            return importlib.util.find_spec("rivalcfg") is not None or bool(shutil.which("rivalcfg"))
        except Exception:
            return False
    return False


# -- group membership ------------------------------------------------------------------

def group_status(name: str) -> str:
    """'member' (active in this session), 'relogin' (added, but not since logging in), 'missing', or
    'no_group'. Group changes only reach processes started after the next login, hence 'relogin'."""
    import grp
    import pwd
    try:
        g = grp.getgrnam(name)
    except KeyError:
        return "no_group"
    if g.gr_gid in os.getgroups():
        return "member"
    try:
        me = pwd.getpwuid(os.getuid())
    except KeyError:
        return "missing"
    return "relogin" if me.pw_name in g.gr_mem or me.pw_gid == g.gr_gid else "missing"


def openrazer_access() -> dict | None:
    """Why OpenRazer can't be used yet, or None when it's fine (or not installed).

    OpenRazer only talks to users in its group: 'openrazer' on Arch and most distributions,
    'plugdev' on older Debian/Ubuntu packages."""
    if not tool_installed("openrazer"):
        return None
    import grp
    group = None
    for name in ("openrazer", "plugdev"):
        try:
            grp.getgrnam(name)
            group = name
            break
        except KeyError:
            continue
    if group is None:
        return None
    status = group_status(group)
    if status == "member":
        return None
    if status == "relogin":
        return {"group": group, "status": status,
                "message": f"You've been added to the '{group}' group, but your current login session doesn't "
                           "have it yet. Log out and back in (or reboot) so OpenRazer can talk to your Razer mouse.",
                "fix": "log out and back in"}
    return {"group": group, "status": status,
            "message": f"OpenRazer only works for users in the '{group}' group, and you're not in it. Add "
                       "yourself, then log out and back in.",
            "fix": f"sudo gpasswd -a $USER {group}   # then log out and back in"}


USB_IDS = ("/usr/share/hwdata/usb.ids", "/usr/share/misc/usb.ids", "/usr/share/usb.ids")
_usb_names: dict[int, str] | None = None

UNKNOWN_NOTE = ("No Linux driver is known for this maker's hardware settings. Many mice from smaller brands "
                "are set with buttons on the mouse or with the maker's web configurator in a Chromium-based "
                "browser (WebHID). Settings saved on the mouse that way keep working here.")


def vendor_name(vid: int) -> str:
    """Name from the system's USB ID database (hwdata), for makers not in VENDORS."""
    global _usb_names
    if _usb_names is None:
        _usb_names = {}
        for path in USB_IDS:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if len(line) > 6 and line[4:6] == "  " and not line[0] in "#\t":
                            try:
                                _usb_names[int(line[:4], 16)] = line[6:].strip()
                            except ValueError:
                                continue
                break
            except OSError:
                continue
    return _usb_names.get(vid, f"vendor {vid:04x}")


def advice(mouse) -> dict:
    """What to tell the user about a mouse no hardware backend claimed.

    Returns {"vendor", "note", "tools": [{"tool", "installed", "command"}]}.
    """
    if mouse.vendor in VENDORS:
        name, tool_keys, note = VENDORS[mouse.vendor]
    else:
        name, tool_keys, note = vendor_name(mouse.vendor), (), UNKNOWN_NOTE
    access = openrazer_access() if "openrazer" in tool_keys else None
    tools, apps = [], []
    for k in tool_keys:
        t = TOOLS[k]
        (apps if t.external else tools).append({"tool": t, "installed": tool_installed(k),
                                                "command": install_command(t)})
    return {"vendor": name, "note": note, "tools": tools, "apps": apps, "access": access}
