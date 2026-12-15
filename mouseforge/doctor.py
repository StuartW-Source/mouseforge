"""Setup checker: what works, what doesn't, and the exact command to fix it."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

from . import devices, focus, vendors

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
SERVICE = "mouseforge-remap.service"


@dataclass
class Check:
    status: str
    title: str
    detail: str = ""
    fix: str = ""


def _run(cmd) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""




def input_checks() -> list[Check]:
    """Can the remap service read the mouse and create its own?"""
    out: list[Check] = []
    status = vendors.group_status("input")
    if status == "member":
        out.append(Check(OK, "Can read mouse input (input group)"))
    elif status == "relogin":
        out.append(Check(WARN, "Added to the 'input' group, but not since logging in",
                         "Button remapping can't read the mouse until you log out and back in.",
                         "log out and back in"))
    else:
        out.append(Check(FAIL, "Not in the 'input' group", "Button remapping can't read the mouse.",
                         "sudo usermod -aG input $USER   # then log out and back in"))
    if os.access("/dev/uinput", os.W_OK):
        out.append(Check(OK, "Can create the virtual remap mouse (/dev/uinput)"))
    else:
        out.append(Check(FAIL, "/dev/uinput isn't writable", "Button remapping needs it.",
                         "run ./install.sh (installs the udev rule)"))
    return out


def service_state() -> str:
    return _run(["systemctl", "--user", "is-active", SERVICE]) or "unknown"


def system_checks() -> list[Check]:
    out = input_checks()
    state = service_state()
    if state == "active":
        out.append(Check(OK, "MouseForge service running"))
    else:
        out.append(Check(WARN, f"MouseForge service is {state}",
                         "Needed for button remapping, per-app switching and restoring settings at login.",
                         f"systemctl --user enable --now {SERVICE}"))

    kind = focus.session_kind()
    ok, why = focus.support()
    out.append(Check(OK if ok else INFO, f"Per-app profile switching: {'available' if ok else 'unavailable'}", why,
                     "install xprop (Arch: xorg-xprop, Debian/Ubuntu: x11-utils, Fedora: xprop)"
                     if kind == "x11" and not ok else ""))
    # Compositors whose session variables must reach systemd for the service to talk to them
    env_var = {"hyprland": "HYPRLAND_INSTANCE_SIGNATURE", "sway": "SWAYSOCK"}.get(kind)
    if env_var and env_var not in _run(["systemctl", "--user", "show-environment"]):
        out.append(Check(WARN, f"The service can't see your {kind.capitalize()} session",
                         f"{env_var} isn't in the systemd user environment, so the service can't switch "
                         "profiles per app or restore pointer settings at login.",
                         "add to your compositor config:  exec-once = dbus-update-activation-environment "
                         "--systemd --all" if kind == "hyprland" else
                         "add to your sway config:  exec dbus-update-activation-environment --systemd --all"))
    if os.path.exists("/usr/bin/ratbagd") or shutil.which("ratbagd"):
        on_demand = os.path.exists("/usr/share/dbus-1/system-services/org.freedesktop.ratbag1.service")
        if not on_demand and _run(["systemctl", "is-active", "ratbagd"]) != "active":
            out.append(Check(WARN, "libratbag is installed but ratbagd isn't running",
                             "Mice supported by libratbag won't get hardware settings.",
                             "sudo systemctl enable --now ratbagd"))
    razer = vendors.openrazer_access()
    if razer:
        out.append(Check(WARN, "OpenRazer can't be used yet" if razer["status"] == "relogin"
                         else f"Not in the '{razer['group']}' group (needed for OpenRazer)",
                         razer["message"], razer["fix"]))
    elif vendors.tool_installed("openrazer") and "org.razer" not in _run(
            ["busctl", "--user", "list", "--no-legend"]):
        out.append(Check(WARN, "OpenRazer is installed but its daemon isn't running", "",
                         "systemctl --user enable --now openrazer-daemon"))
    return out


def hardware_check(mouse, ctx) -> Check:
    """Can settings stored on the mouse be changed, and if not, what would it take?"""
    if ctx.hardware:
        probs = ctx.hardware.problems()
        if probs:
            return Check(FAIL, f"Hardware settings via {ctx.hardware.description}: blocked", probs[0])
        return Check(OK, f"Hardware settings via {ctx.hardware.description}",
                     ", ".join(c.label for c in ctx.hardware.capabilities()))
    adv = ctx.advice or vendors.advice(mouse)
    missing = [t for t in adv["tools"] if not t["installed"]]
    if adv.get("access"):
        return Check(WARN, f"{adv['vendor']} mouse: hardware settings blocked by group membership",
                     adv["access"]["message"], adv["access"]["fix"])
    if adv.get("apps") and not adv["tools"]:
        a = adv["apps"][0]
        return Check(INFO, f"{adv['vendor']} mouse: hardware settings are set in {a['tool'].name}",
                     f"{a['tool'].name} is {a['tool'].what}." +
                     ("" if a["installed"] else " Install it with the command below."),
                     "" if a["installed"] else a["command"])
    if missing:
        t = missing[0]
        return Check(WARN, f"{adv['vendor']} mouse: hardware settings need {t['tool'].name}",
                     f"{t['tool'].name} is {t['tool'].what}.", t["command"])
    if adv["tools"]:
        names = " / ".join(t["tool"].name for t in adv["tools"])
        return Check(INFO, f"{adv['vendor']} mouse: {names} installed but doesn't support this model",
                     "DPI and polling rate can't be changed from Linux for this one yet.")
    return Check(INFO, f"{adv['vendor']} mouse: no Linux hardware driver",
                 adv["note"] or "DPI and polling rate stay as set on the mouse.")


def mouse_checks(mouse, ctx) -> list[Check]:
    from . import conflicts
    out: list[Check] = []
    who = conflicts.grabber_of(mouse)
    if who:
        out.append(Check(WARN, f"{who} has exclusive control of this mouse",
                         "While it does, MouseForge's button remaps can't run on this mouse, and the tester has "
                         "to read through that program's virtual device. Hardware settings, pointer settings and "
                         "profiles still work.",
                         "stop it, or remove this mouse from its configuration "
                         "(for xremap: drop the --mouse / --device option for it)"))
    out.append(hardware_check(mouse, ctx))
    if ctx.pointer:
        out.append(Check(OK, f"Pointer settings via {ctx.pointer.description}"))
    else:
        out.append(Check(INFO, "This desktop's pointer settings can't be changed from here",
                         "Pointer and scroll speed still work: MouseForge applies them itself."))
    if who:
        out.append(Check(INFO, f"Button remapping: unavailable while {who.split(' (')[0]} holds the mouse"))
    else:
        out.append(Check(OK, f"Button remapping: {len(mouse.buttons)} inputs"))
    out += switch_checks(mouse)
    return out


def switch_checks(mouse) -> list[Check]:
    """From saved click tests: nothing until there's one, then healthy or a warning per button."""
    from . import switch_health
    hist = switch_health.load(mouse.id)
    if not hist:
        return []
    warn = switch_health.warnings(mouse.id)
    if not warn:
        last = max(h["t"] for h in hist)
        return [Check(OK, f"Switches healthy in the last click test ({switch_health.when(last)})")]
    return [Check(WARN, "Switch double-clicking: " + w.split(":", 1)[0], w.split(":", 1)[1].strip(),
                  "Test again with Test mouse → Click test to follow it.") for w in warn]


def run_all():
    from .backends import context_for
    report = [("System", system_checks())]
    for m in devices.detect():
        report.append((f"{m.name} ({m.id})", mouse_checks(m, context_for(m))))
    return report
