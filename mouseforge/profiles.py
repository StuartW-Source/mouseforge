"""Profiles: named bundles of hardware + pointer + button settings, stored per mouse model.

~/.config/mouseforge/profiles/<vid>-<pid>/<slug>.json
~/.config/mouseforge/active.json   {"258a:2036": "Gaming", ...}
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

from . import paths


def _dev_dir(device_id: str) -> Path:
    return paths.PROFILES_DIR / device_id.replace(":", "-")


def slugify(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-.")
    return s or "profile"


def profile_path(device_id: str, name: str) -> Path:
    return _dev_dir(device_id) / f"{slugify(name)}.json"


def list_profiles(device_id: str) -> list[str]:
    d = _dev_dir(device_id)
    names = []
    for p in sorted(d.glob("*.json")):
        data = paths.read_json(p, {}) or {}
        names.append(data.get("name") or p.stem)
    return sorted(names, key=str.lower)


def load(device_id: str, name: str) -> dict | None:
    data = paths.read_json(profile_path(device_id, name))
    if data is None:
        # fall back to a case-insensitive match on the stored name
        for p in _dev_dir(device_id).glob("*.json"):
            d = paths.read_json(p, {}) or {}
            if str(d.get("name", "")).lower() == name.lower():
                return d
    return data


def _clean_buttons(buttons: dict | None) -> dict:
    return {k: v for k, v in (buttons or {}).items() if v and v.get("type") not in (None, "default")}


def save(device_id: str, name: str, *, device_name: str = "", hardware: dict | None = None,
         pointer: dict | None = None, buttons: dict | None = None, buttons_shift: dict | None = None,
         motion: dict | None = None, app_buttons: list | None = None, chords: list | None = None) -> Path:
    """buttons_shift / motion / app_buttons / chords = None keep whatever the profile already has."""
    from . import appbuttons
    from . import chords as _chords
    from . import motion as _motion
    from .remap import actions as _actions
    if buttons_shift is None or motion is None or app_buttons is None or chords is None:
        old = load(device_id, name) or {}
        if buttons_shift is None:
            buttons_shift = old.get("buttons_shift", {})
        if motion is None:
            motion = old.get("motion", {})
        if app_buttons is None:
            app_buttons = old.get("app_buttons", [])
        if chords is None:
            chords = old.get("chords", [])
    data = {
        "name": name,
        "device": device_id,
        "device_name": device_name,
        "hardware": hardware or {},
        "pointer": pointer or {},
        "buttons": _clean_buttons(buttons),
        "buttons_shift": {k: v for k, v in _clean_buttons(buttons_shift).items()
                          if not _actions.is_layer(v)},
        "motion": _motion.clean(motion),
        "app_buttons": appbuttons.clean(app_buttons),
        "chords": _chords.clean(chords),
    }
    p = profile_path(device_id, name)
    paths.write_json(p, data)
    return p


def merge_changes(data: dict, old: dict, new: dict) -> dict:
    """`data` with the differences between `old` and `new` put onto it: key by key, or whole lists for
    app_buttons and chords. Everything that didn't change is left as it is in `data`."""
    out, gone = copy.deepcopy(data), object()
    for part in ("hardware", "pointer", "buttons", "buttons_shift", "motion"):
        a, b = old.get(part) or {}, new.get(part) or {}
        for k in {**a, **b}:
            if a.get(k, gone) == b.get(k, gone):
                continue
            if k in b:
                out.setdefault(part, {})[k] = copy.deepcopy(b[k])
            else:
                out.get(part, {}).pop(k, None)
    for part in ("app_buttons", "chords"):
        if (old.get(part) or []) != (new.get(part) or []):
            out[part] = copy.deepcopy(new.get(part) or [])
    return out


def delete(device_id: str, name: str) -> bool:
    p = profile_path(device_id, name)
    if p.exists():
        p.unlink()
        active = get_active(device_id)
        if active and active.lower() == name.lower():
            set_active(device_id, None)
        return True
    return False


def rename(device_id: str, old: str, new: str) -> None:
    data = load(device_id, old)
    if data is None:
        raise KeyError(old)
    if slugify(old).lower() != slugify(new).lower() and profile_path(device_id, new).exists():
        raise ValueError(f"a profile called '{new}' already exists")
    was_active = (get_active(device_id) or "").lower() == old.lower()
    data["name"] = new
    paths.write_json(profile_path(device_id, new), data)
    if slugify(old) != slugify(new):
        profile_path(device_id, old).unlink(missing_ok=True)
    if was_active:
        set_active(device_id, new)
    # keep per-app rules pointing at the renamed profile
    from . import autoswitch
    cfg = autoswitch.load(device_id)
    changed = False
    for r in cfg.get("rules", []):
        if (r.get("profile") or "").lower() == old.lower():
            r["profile"] = new
            changed = True
    if (cfg.get("default") or "").lower() == old.lower():
        cfg["default"] = new
        changed = True
    if (cfg.get("on_connect") or "").lower() == old.lower():
        cfg["on_connect"] = new
        changed = True
    if changed:
        autoswitch.save(device_id, cfg)


# -- sharing ------------------------------------------------------------------

EXPORT_MARKER = "mouseforge_profile"


def unique_name(device_id: str, wanted: str) -> str:
    names = {n.lower() for n in list_profiles(device_id)}
    if wanted.lower() not in names:
        return wanted
    i = 2
    while f"{wanted} ({i})".lower() in names:
        i += 1
    return f"{wanted} ({i})"


def export_profile(device_id: str, name: str, path) -> Path:
    data = load(device_id, name)
    if data is None:
        raise KeyError(f"no profile {name!r}")
    out = {EXPORT_MARKER: 1, **data}
    path = Path(path)
    if path.suffix.lower() != ".json":
        path = path.with_suffix(".mouseforge.json")
    paths.write_json(path, out)
    return path


def import_profile(device_id: str, path, name: str | None = None, device_name: str = "",
                   keep_commands: bool = False) -> tuple[str, list[str]]:
    """Import a shared profile file for this mouse. Returns (saved name, notes for the user)."""
    from . import sharing
    data = sharing.load_source(str(path))
    return import_data(device_id, data, name or data.get("name") or Path(path).stem.removesuffix(".mouseforge"),
                       device_name, keep_commands)


def import_data(device_id: str, data: dict, name: str | None = None, device_name: str = "",
                keep_commands: bool = False) -> tuple[str, list[str]]:
    """Save shared profile data (from a file, link, share code or the library) as a new profile.
    Command actions are dropped unless keep_commands. Returns (saved name, notes for the user)."""
    from . import sharing
    data = sharing._as_profile(data)
    notes = []
    cmds = sharing.commands(data)
    if cmds and not keep_commands:
        data = sharing.strip_commands(data)
        notes.append(f"left out {len(cmds)} command action(s); those buttons act normally")
    src = data.get("device")
    if src and src not in (device_id, sharing.ANY_DEVICE):
        notes.append(f"made for {data.get('device_name') or src}: hardware settings this mouse doesn't have "
                     "will be ignored")
    final = unique_name(device_id, (name or data.get("name") or "").strip() or "Imported")
    save(device_id, final, device_name=device_name or data.get("device_name", ""),
         hardware=data.get("hardware") or {}, pointer=data.get("pointer") or {},
         buttons=data.get("buttons") or {}, buttons_shift=data.get("buttons_shift") or {},
         motion=data.get("motion") if isinstance(data.get("motion"), dict) else {},
         app_buttons=data.get("app_buttons") if isinstance(data.get("app_buttons"), list) else [],
         chords=data.get("chords") if isinstance(data.get("chords"), list) else [])
    return final, notes


def duplicate(device_id: str, name: str, new_name: str | None = None) -> str:
    data = load(device_id, name)
    if data is None:
        raise KeyError(f"no profile {name!r}")
    final = unique_name(device_id, new_name or f"{data['name']} copy")
    save(device_id, final, device_name=data.get("device_name", ""), hardware=data.get("hardware"),
         pointer=data.get("pointer"), buttons=data.get("buttons"), buttons_shift=data.get("buttons_shift") or {},
         motion=data.get("motion") or {}, app_buttons=data.get("app_buttons") or [],
         chords=data.get("chords") or [])
    return final


# -- active profile -----------------------------------------------------------

def _active_map() -> dict:
    return paths.read_json(paths.ACTIVE_FILE, {}) or {}


def get_active(device_id: str) -> str | None:
    return _active_map().get(device_id)


def set_active(device_id: str, name: str | None) -> None:
    m = _active_map()
    if name is None:
        m.pop(device_id, None)
    else:
        m[device_id] = name
    paths.write_json(paths.ACTIVE_FILE, m)


def neighbour(device_id: str, step: int) -> str | None:
    names = list_profiles(device_id)
    if not names:
        return None
    cur = get_active(device_id)
    lower = [n.lower() for n in names]
    i = lower.index(cur.lower()) if cur and cur.lower() in lower else -1
    return names[(i + step) % len(names)]


def apply(ctx, name: str, notify: bool = False, only_changed: bool = False) -> list[str]:
    """Apply a profile to a DeviceContext: hardware + pointer now, buttons via the remap daemon."""
    dev_id = ctx.mouse.id
    data = load(dev_id, name)
    if data is None:
        raise KeyError(f"no profile {name!r} for {dev_id}")
    log = [f"Applying profile '{data['name']}' to {ctx.mouse.name}"]
    log += ctx.apply({"hardware": data.get("hardware", {}), "pointer": data.get("pointer", {})},
                     only_changed=only_changed)
    set_active(dev_id, data["name"])   # the remap daemon watches this file and reloads button maps
    if data.get("buttons"):
        log.append(f"  {len(data['buttons'])} button mapping(s) handed to the remap daemon")
    if notify:
        from . import osd
        osd.show("profile", f"Profile: {data['name']}", ctx.mouse.label)
    return log


def notify_user(title: str, body: str = "") -> None:
    from . import osd
    osd.show("error", title, body, force=True)
