"""Left/right-handed: swap the primary and secondary buttons in one go (tray, CLI).

The desktop's pointer setting does the swap. It's also written into the mouse's active profile, so
the remap service puts it on its virtual device (which is what the desktop sees while buttons are
remapped) and it comes back after a reboot or a profile switch to this profile.
"""

from __future__ import annotations

from . import profiles

KEY = "left_handed"


def supported(ctx) -> bool:
    try:
        return bool(ctx.pointer) and KEY in {c.key for c in ctx.pointer.capabilities()}
    except Exception:
        return False


def current(mouse) -> bool:
    """Cheap answer for menus: what the active profile says (False if nothing's saved)."""
    active = profiles.get_active(mouse.id)
    data = profiles.load(mouse.id, active) if active else None
    return bool(((data or {}).get("pointer") or {}).get(KEY, False))


def set_left_handed(ctx, on: bool) -> list[str]:
    """Apply to the desktop now and remember it in the active profile. Raises BackendError/OSError."""
    m = ctx.mouse
    log = ctx.apply({"pointer": {KEY: bool(on)}})
    active = profiles.get_active(m.id)
    data = profiles.load(m.id, active) if active else None
    if data is not None:
        pointer = dict(data.get("pointer") or {})
        if pointer.get(KEY, False) != bool(on):
            pointer[KEY] = bool(on)
            profiles.save(m.id, active, device_name=data.get("device_name", m.name), hardware=data.get("hardware"),
                          pointer=pointer, buttons=data.get("buttons", {}))
            log.append(f"saved in profile '{active}'")
    return log


def label(on: bool) -> str:
    return "Left-handed" if on else "Right-handed"
