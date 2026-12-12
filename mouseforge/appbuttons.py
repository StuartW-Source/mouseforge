"""Per-app button overrides: a few buttons behave differently in chosen apps, without switching profile.

Stored in the profile as "app_buttons": a list of {"pattern", "field": "class"|"title"|"steam", "buttons": {...}}
("steam" entries hold an app id or "*" as the pattern, plus the game's "name" for display).
Patterns work like per-app rules (shell wildcards, case-insensitive). The first matching entry wins; its
buttons are laid over the profile's own. An override of type "default" makes that button do its normal
thing in that app even if the profile remaps it.
"""

from __future__ import annotations

from . import autoswitch

PASS = "default"


def clean(rules) -> list[dict]:
    out = []
    for r in rules or []:
        if not isinstance(r, dict):
            continue
        pat = str(r.get("pattern") or "").strip()
        buttons = {k: v for k, v in (r.get("buttons") or {}).items() if isinstance(v, dict) and v.get("type")}
        if pat and buttons:
            field = r.get("field") if r.get("field") in ("title", "steam") else "class"
            entry = {"pattern": pat, "field": field, "buttons": buttons}
            if field == "steam" and r.get("name"):
                entry["name"] = str(r["name"])
            out.append(entry)
    return out


def matching(rules, focus) -> dict | None:
    """The first entry matching focus = (window class, resource name, title[, steam app id]), or None."""
    if not focus:
        return None
    cls, name, title = focus[:3]
    appid = focus[3] if len(focus) > 3 else ""
    if (cls or name).lower() in autoswitch.DESKTOP_CLASSES:
        return None
    for r in rules or []:
        if autoswitch.match_rule(r, cls or "", name or "", title or "", appid or ""):
            return r
    return None


def effective(profile: dict | None, focus) -> dict:
    """The button map to use while `focus` has the keyboard focus."""
    base = dict((profile or {}).get("buttons") or {})
    r = matching((profile or {}).get("app_buttons"), focus)
    if r:
        for k, v in r["buttons"].items():
            if v.get("type") == PASS:
                base.pop(k, None)
            else:
                base[k] = v
    return base


def names(profile: dict | None) -> set[str]:
    """Every button some app override touches."""
    return {k for r in (profile or {}).get("app_buttons") or [] for k in (r.get("buttons") or {})}
