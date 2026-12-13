"""eDPI and converting sensitivity between games.

Each game turns the camera by `yaw` degrees per mouse count at sensitivity 1, so one full turn takes
360 / (DPI × sens × yaw) inches of mouse travel. Keeping that distance (cm/360) the same is what
"the same sensitivity in another game" means. eDPI (DPI × sens) only compares players of one game.

Values are for hipfire with raw input. Games whose slider also depends on field of view or uses a
percentage (Fortnite, Rainbow Six Siege) aren't listed: pick "Custom" and enter a yaw if you know it.

MouseForge's own sensitivity multiplier scales the counts the game sees, so the DPI that matters is
the mouse's DPI × that multiplier ("effective DPI").
"""

from __future__ import annotations

CM_PER_INCH = 2.54

# (key, name, yaw in degrees per count at sensitivity 1)
GAMES = [
    ("cs2", "Counter-Strike 2 / CS:GO", 0.022),
    ("apex", "Apex Legends", 0.022),
    ("tf2", "Team Fortress 2 and other Source games", 0.022),
    ("quake", "Quake Champions", 0.022),
    ("halo", "Halo Infinite", 0.022),
    ("valorant", "Valorant", 0.07),
    ("overwatch", "Overwatch 2", 0.0066),
    ("cod", "Call of Duty (MW 2019 and later)", 0.0066),
    ("destiny2", "Destiny 2", 0.0066),
]
YAW = {k: y for k, _n, y in GAMES}
NAMES = {k: n for k, n, _y in GAMES}
# Steam app ids, so a game from your library can be pre-selected
STEAM_IDS = {"730": "cs2", "1172470": "apex", "440": "tf2", "611500": "quake", "1240440": "halo",
             "2357570": "overwatch", "1938090": "cod", "1085660": "destiny2"}


def game_yaw(game: str) -> float:
    """A game key, a game name (or part of one), or a number = a custom yaw."""
    g = (game or "").strip().lower()
    if g in YAW:
        return YAW[g]
    try:
        y = float(g)
        if y > 0:
            return y
    except ValueError:
        pass
    hits = [k for k, n, _y in GAMES if g and g in n.lower()]
    if len(hits) == 1:
        return YAW[hits[0]]
    raise ValueError(f"unknown game {game!r}: use one of {', '.join(YAW)} or a yaw value like 0.022")


def edpi(dpi: float, sens: float) -> float:
    return dpi * sens


def edpi_text(dpi: float, sens: float) -> str:
    """eDPI as people quote it: a whole number."""
    return str(round(edpi(dpi, sens)))


def cm_per_360(dpi: float, sens: float, yaw: float) -> float:
    if dpi <= 0 or sens <= 0 or yaw <= 0:
        raise ValueError("DPI, sensitivity and yaw must be above zero")
    return 360 / (dpi * sens * yaw) * CM_PER_INCH


def sens_for_cm(cm: float, dpi: float, yaw: float) -> float:
    """The in-game sensitivity giving `cm` of travel per full turn."""
    if cm <= 0 or dpi <= 0 or yaw <= 0:
        raise ValueError("distance, DPI and yaw must be above zero")
    return 360 * CM_PER_INCH / (cm * dpi * yaw)


def convert(sens: float, from_yaw: float, to_yaw: float, dpi: float, to_dpi: float | None = None) -> float:
    """Sensitivity in the other game (optionally at another DPI) with the same cm/360."""
    return sens * from_yaw * dpi / (to_yaw * (to_dpi or dpi))


def nice(x: float) -> str:
    """Enough digits to type into a game's settings."""
    if x >= 100:
        return f"{x:.1f}"
    if x >= 1:
        return f"{x:.3f}".rstrip("0").rstrip(".")
    return f"{x:.4f}".rstrip("0").rstrip(".")


def effective_dpi(profile: dict | None) -> tuple[int | None, float]:
    """(the active DPI stage of a profile, MouseForge's sensitivity multiplier)."""
    from . import motion
    p = profile or {}
    hw = p.get("hardware") or {}
    dpi = None
    stages = hw.get("dpi_stages")
    if isinstance(stages, list) and stages:
        i = max(1, min(len(stages), int(hw.get("active_stage") or 1))) - 1
        s = stages[i]
        dpi = s.get("dpi") if isinstance(s, dict) else s
    elif isinstance(hw.get("dpi"), (int, float)):
        dpi = hw["dpi"]
    mult = float(motion.full(p.get("motion"))["sensitivity"])
    return (int(dpi) if dpi else None), mult
