"""Sharing profiles: short share codes, import from links, and the profile library.

A share code is the profile as compact JSON, zlib-compressed and base64url-encoded, behind
"mouseforge:1:" so it can be pasted into a chat. Links can be any https URL to a profile file
(GitHub "blob" and Gist page links are turned into their raw files), or a page holding a code.

Shared profiles are reviewed before they're saved: "command" actions run programs when a button is
pressed, so they're listed and dropped unless the user chooses to keep them.

The library is a list of ready-made profiles shipped with MouseForge (mouseforge/library) and
refreshed from GitHub when online, so new ones arrive without an update.
"""

from __future__ import annotations

import base64
import json
import re
import zlib
from pathlib import Path

CODE_PREFIX = "mouseforge:1:"
SHARED_KEYS = ("name", "device", "device_name", "hardware", "pointer", "buttons", "buttons_shift", "motion",
               "app_buttons", "chords", "description")
MAX_BYTES = 512 * 1024
TIMEOUT = 10
LIBRARY_DIR = Path(__file__).parent / "library"
LIBRARY_URL = "https://raw.githubusercontent.com/StuartW-Source/mouseforge/main/mouseforge/library/"
ANY_DEVICE = "*"


class ShareError(ValueError):
    pass


# -- share codes ---------------------------------------------------------------------------------

def encode(profile: dict) -> str:
    data = {k: profile[k] for k in SHARED_KEYS if profile.get(k) not in (None, {}, [], "")}
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    return CODE_PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("=")


_CODE = re.compile(r"mouseforge:1:([A-Za-z0-9_\-\s]+)")


def decode(text: str) -> dict:
    m = _CODE.search(text or "")
    if not m:
        raise ShareError("that isn't a MouseForge share code")
    body = re.sub(r"\s+", "", m.group(1))
    try:
        d = zlib.decompressobj()
        raw = d.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)), MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or d.unconsumed_tail:
            raise ShareError("that share code is too large")
        return _as_profile(json.loads(raw))
    except (ValueError, zlib.error) as e:
        if isinstance(e, ShareError):
            raise
        raise ShareError("that share code is damaged (was it copied completely?)") from None


def _as_profile(data) -> dict:
    if not isinstance(data, dict) or not ({"buttons", "pointer", "hardware", "chords"} & set(data)):
        raise ShareError("that isn't a MouseForge profile")
    for key in ("buttons", "buttons_shift", "hardware", "pointer", "motion"):
        if not isinstance(data.get(key, {}), dict):
            raise ShareError(f"'{key}' in that profile isn't valid")
    for key in ("app_buttons", "chords"):
        if not isinstance(data.get(key, []), list):
            raise ShareError(f"'{key}' in that profile isn't valid")
    return data


# -- links ---------------------------------------------------------------------------------------

def raw_url(url: str) -> str:
    """GitHub file pages and Gists -> their raw content."""
    m = re.match(r"https://github\.com/([^/]+)/([^/]+)/blob/(.+)$", url)
    if m:
        return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}"
    m = re.match(r"https://gist\.github\.com/([^/]+)/([0-9a-f]+)/?$", url)
    if m:
        return f"https://gist.githubusercontent.com/{m.group(1)}/{m.group(2)}/raw"
    return url


def fetch(url: str, urlopen=None) -> bytes:
    """Download a shared profile (https only, size-capped)."""
    if not url.lower().startswith("https://"):
        raise ShareError("only https:// links can be imported")
    import urllib.error
    import urllib.request
    from . import __version__
    req = urllib.request.Request(raw_url(url), headers={"User-Agent": f"MouseForge/{__version__}"})
    try:
        with (urlopen or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise ShareError(f"the link answered {e.code} {e.reason}") from None
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise ShareError(f"couldn't download it: {reason}") from None
    if len(data) > MAX_BYTES:
        raise ShareError("that file is too large to be a profile")
    return data


def parse_bytes(data: bytes) -> dict:
    text = data.decode("utf-8", "replace")
    if CODE_PREFIX in text:
        return decode(text)
    try:
        return _as_profile(json.loads(text))
    except json.JSONDecodeError:
        raise ShareError("that isn't a MouseForge profile or share code") from None


def load_source(source: str, urlopen=None) -> dict:
    """A share code, an https link, or a file path -> profile data (not yet reviewed)."""
    s = (source or "").strip()
    if not s:
        raise ShareError("paste a share code or a link")
    if CODE_PREFIX in s:
        return decode(s)
    if re.match(r"(?i)https?://", s):
        return parse_bytes(fetch(s, urlopen))
    p = Path(s).expanduser()
    if p.is_file():
        if p.stat().st_size > MAX_BYTES:
            raise ShareError("that file is too large to be a profile")
        return parse_bytes(p.read_bytes())
    raise ShareError("not a share code, an https link or a file")


# -- review --------------------------------------------------------------------------------------

def _walk(action, where, out):
    """Every action nested in `action` (gesture directions, tap/hold halves), with a label."""
    if not isinstance(action, dict):
        return
    out.append((where, action))
    for k, v in action.items():
        if isinstance(v, dict) and v.get("type"):
            _walk(v, f"{where} ({k})", out)


def actions_in(data: dict) -> list[tuple[str, dict]]:
    out: list = []
    for key, label in (("buttons", ""), ("buttons_shift", " with shift")):
        for src, a in (data.get(key) or {}).items():
            _walk(a, f"{src}{label}", out)
    for rule in data.get("app_buttons") or []:
        for src, a in (rule.get("buttons") or {}).items() if isinstance(rule, dict) else ():
            _walk(a, f"{src} in {rule.get('name') or rule.get('pattern')}", out)
    for c in data.get("chords") or []:
        if isinstance(c, dict):
            _walk(c.get("action"), " + ".join(map(str, c.get("buttons") or [])), out)
    return out


def commands(data: dict) -> list[tuple[str, str]]:
    return [(where, a.get("command", "")) for where, a in actions_in(data) if a.get("type") == "command"]


def strip_commands(data: dict) -> dict:
    """A copy with every command action removed (buttons then behave normally)."""
    def clean(a):
        if not isinstance(a, dict):
            return a
        if a.get("type") == "command":
            return None
        return {k: (clean(v) if isinstance(v, dict) and v.get("type") else v) for k, v in a.items()
                if not (isinstance(v, dict) and v.get("type") == "command")}

    out = json.loads(json.dumps(data))
    for key in ("buttons", "buttons_shift"):
        out[key] = {k: c for k, v in (out.get(key) or {}).items() if (c := clean(v)) is not None}
    for rule in out.get("app_buttons") or []:
        if isinstance(rule, dict):
            rule["buttons"] = {k: c for k, v in (rule.get("buttons") or {}).items() if (c := clean(v)) is not None}
    out["chords"] = [c for c in out.get("chords") or [] if isinstance(c, dict) and clean(c.get("action"))]
    return out


def summary(data: dict, device_id: str) -> list[str]:
    """What the profile contains, in a few short lines, for the preview."""
    lines = []
    src = data.get("device")
    if src and src not in (device_id, ANY_DEVICE):
        lines.append(f"Made for {data.get('device_name') or src}. Button mappings carry over; hardware settings "
                     "this mouse doesn't have are skipped.")
    from .remap import actions as A
    parts = []
    n = len(data.get("buttons") or {})
    if n:
        parts.append(f"{n} button mapping{'s' * (n != 1)}")
    if data.get("buttons_shift"):
        parts.append("a shift layer")
    if data.get("chords"):
        parts.append(f"{len(data['chords'])} chord{'s' * (len(data['chords']) != 1)}")
    if data.get("app_buttons"):
        parts.append(f"overrides for {len(data['app_buttons'])} app{'s' * (len(data['app_buttons']) != 1)}")
    if data.get("hardware"):
        parts.append("hardware settings (" + ", ".join(sorted(data["hardware"])) + ")")
    if data.get("pointer"):
        parts.append("pointer settings")
    if data.get("motion"):
        parts.append("sensitivity multipliers")
    if parts:
        lines.append("Contains " + ", ".join(parts) + ".")
    for src_name, a in list((data.get("buttons") or {}).items())[:8]:
        lines.append(f"  {src_name}: {A.describe(a)}")
    for c in (data.get("chords") or [])[:4]:
        if isinstance(c, dict):
            lines.append(f"  {' + '.join(c.get('buttons') or [])}: {A.describe(c.get('action'))}")
    return lines


# -- library -------------------------------------------------------------------------------------

def _bundled_index() -> dict:
    try:
        return json.loads((LIBRARY_DIR / "index.json").read_text())
    except (OSError, ValueError):
        return {"profiles": []}


def library_index(online: bool = True, urlopen=None) -> tuple[list[dict], bool]:
    """(entries, came from the internet). Falls back to the copy shipped with MouseForge."""
    if online:
        try:
            idx = json.loads(fetch(LIBRARY_URL + "index.json", urlopen))
            if isinstance(idx.get("profiles"), list):
                return [e for e in idx["profiles"] if isinstance(e, dict) and e.get("file")], True
        except (ShareError, ValueError, AttributeError):
            pass
    return [e for e in _bundled_index().get("profiles", []) if isinstance(e, dict) and e.get("file")], False


def for_device(entries: list[dict], device_id: str) -> list[dict]:
    """Library entries that fit this mouse: made for it, or for any mouse."""
    return [e for e in entries if ANY_DEVICE in (e.get("devices") or [ANY_DEVICE]) or device_id in e.get("devices", [])]


def library_profile(entry: dict, online: bool = True, urlopen=None) -> dict:
    name = Path(str(entry["file"])).name   # never a path outside the library
    if online:
        try:
            return parse_bytes(fetch(LIBRARY_URL + name, urlopen))
        except ShareError:
            pass
    p = LIBRARY_DIR / name
    if not p.is_file():
        raise ShareError(f"'{entry.get('name', name)}' isn't available offline")
    return parse_bytes(p.read_bytes())
