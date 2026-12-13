"""mouseforge command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
import time

from . import APP_NAME, __version__, devices, profiles, settings
from .backends import BackendError, context_for
from .remap import actions

ALIASES = {
    "dpi": "dpi_stages", "stages": "dpi_stages", "stage": "active_stage",
    "poll": "polling_rate", "polling": "polling_rate", "rate": "polling_rate", "hz": "polling_rate",
    "sensitivity": "speed", "sens": "speed", "accel": "accel_profile", "acceleration": "accel_profile",
    "scroll": "scroll_factor", "natural": "natural_scroll", "lefthanded": "left_handed",
    "slot": "onboard_slot", "motionsync": "motion_sync",
}


def _pick(args):
    mice = devices.detect()
    if not mice:
        sys.exit("No mouse detected.")
    m = devices.find(args.device, mice)
    if m is None:
        sys.exit(f"No mouse matches {args.device!r}. Try `mouseforge list`.")
    return m


def _fmt_value(v):
    if isinstance(v, list) and v and isinstance(v[0], dict) and "dpi" in v[0]:
        return ", ".join(f"{s['dpi']}" + (f" {s['color']}" if s.get("color") else "") for s in v)
    return str(v)


def cmd_list(args):
    mice = devices.detect(include_keyboards=args.all)
    if not mice:
        print("No mouse detected.")
        return 0
    for i, m in enumerate(mice):
        ctx = context_for(m)
        hw = ctx.hardware.name if ctx.hardware else "none"
        active = profiles.get_active(m.id) or "-"
        real = f"  ({m.name})" if m.label != m.name else ""
        print(f"[{i}] {m.label}{real}\n    id {m.id}  bus {m.bus_name}  hardware: {hw}  "
              f"pointer: {ctx.pointer.name if ctx.pointer else 'none'}  profile: {active}")
    return 0


def cmd_info(args):
    m = _pick(args)
    ctx = context_for(m)
    print(f"{m.name}  ({m.id}, {m.bus_name})")
    print(f"  event nodes: {', '.join(e.sysname for e in m.events)}")
    print(f"  hidraw nodes: {', '.join(h['sysname'] for h in m.hidraws) or '-'}")
    print(f"  active profile: {profiles.get_active(m.id) or '-'}")
    for role, b in (("Hardware", ctx.hardware), ("Pointer", ctx.pointer)):
        print(f"\n{role} backend: {b.name + ' - ' + b.description if b else 'none'}")
        if not b:
            continue
        for p in b.problems():
            print(f"  ! {p}")
        if role == "Hardware" and not args.no_probe:
            for k, v in b.info().items():
                print(f"  {k}: {v}")
        cur = b.read()
        if b.write_only:
            print("  (this mouse can't report its settings; showing the last values MouseForge wrote)")
        for c in b.capabilities():
            extra = ""
            if c.kind == "choice":
                extra = "  [" + ", ".join(str(o[0]) for o in c.params["options"]) + "]"
            elif c.kind in ("int", "float"):
                extra = f"  [{c.params.get('min')}..{c.params.get('max')} step {c.params.get('step')}]"
            elif c.kind == "dpi_stages":
                p = c.params
                extra = f"  [{p['min']}..{p['max']} step {p['step']}, up to {p['max_stages']} stages]"
            exp = " (experimental)" if c.experimental else ""
            print(f"  {c.key:<16} = {_fmt_value(cur.get(c.key, '?')):<30}{extra}{exp}")
    access = (ctx.advice or {}).get("access") if not ctx.hardware else None
    if access:
        print(f"\n! {access['message']}\n  fix: {access['fix']}")
    print("\nRemappable inputs: " + ", ".join(code for code, _ in m.buttons))
    for n in ctx.notes:
        print(f"\nnote: {n}")
    return 0


def _parse_value(key, raw):
    if key == "dpi_stages":
        stages = []
        for part in raw.split(","):
            dpi, _, color = part.strip().partition(":")
            s = {"dpi": int(dpi)}
            if color:
                s["color"] = color
            stages.append(s)
        return stages
    return raw


MOTION_KEYS = {"sensitivity_multiplier": "sensitivity", "multiplier": "sensitivity", "mult": "sensitivity",
               "scroll_multiplier": "scroll", "click_lock": "click_lock", "clicklock": "click_lock",
               "dwell": "dwell", "dwell_click": "dwell"}


def _profile_for_edit(m) -> str:
    """The active profile's name, creating "Default" from current settings if there's none."""
    name = profiles.get_active(m.id)
    if not name or profiles.load(m.id, name) is None:   # none yet, or the active one was deleted
        name = "Default"
        cur = context_for(m).read()
        profiles.save(m.id, name, device_name=m.name, hardware=cur["hardware"], pointer=cur["pointer"])
        profiles.set_active(m.id, name)
        print(f"created profile '{name}' from current settings")
    return name


def cmd_set(args):
    m = _pick(args)
    ctx = context_for(m)
    caps = ctx.capabilities()
    hw_keys = {c.key for c in caps["hardware"]}
    ptr_keys = {c.key for c in caps["pointer"]}
    out = {"hardware": {}, "pointer": {}}
    motion_vals = {}
    for item in args.settings:
        if "=" not in item:
            sys.exit(f"expected key=value, got {item!r}")
        k, v = item.split("=", 1)
        k = k.strip().lower().replace("-", "_")
        if k in MOTION_KEYS:
            try:
                motion_vals[MOTION_KEYS[k]] = float(v)
            except ValueError:
                sys.exit(f"error: {k}={v!r} isn't a number")
            continue
        k = ALIASES.get(k, k)
        if k not in hw_keys | ptr_keys:
            avail = sorted(hw_keys | ptr_keys | {"sensitivity_multiplier", "scroll_multiplier"})
            sys.exit(f"{m.name} has no setting {k!r}. Available: {', '.join(avail)}")
        try:
            out["hardware" if k in hw_keys else "pointer"][k] = _parse_value(k, v)
        except ValueError:
            sys.exit(f"error: {k}={v!r} isn't valid (DPI stages look like dpi=800,1600 or dpi=800:#ff0000,1600)")
    if "dpi_stages" in out["hardware"] and stage_old_colors(ctx):
        # keep existing stage colours when only DPI numbers were given
        old = ctx.hardware.read().get("dpi_stages", [])
        for i, s in enumerate(out["hardware"]["dpi_stages"]):
            if "color" not in s and i < len(old) and old[i].get("color"):
                s["color"] = old[i]["color"]
    try:
        for line in ctx.apply(out):
            print(line)
    except (BackendError, ValueError) as e:
        sys.exit(f"error: {e}")
    if motion_vals:   # done by the remap service, so it always lives in the active profile
        from . import motion
        name = _profile_for_edit(m)
        data = profiles.load(m.id, name) or {}
        new = motion.full({**motion.full(data.get("motion")), **motion_vals})
        profiles.save(m.id, name, device_name=m.name, hardware=data.get("hardware"), pointer=data.get("pointer"),
                      buttons=data.get("buttons"), motion=new)
        print(f"sensitivity x{new['sensitivity']}, scroll x{new['scroll']} (profile '{name}', via the remap service)")
    if args.save:
        name = profiles.get_active(m.id)
        if not name:
            sys.exit("No active profile to save into; use `mouseforge profile save NAME`.")
        data = profiles.load(m.id, name) or {}
        for role in ("hardware", "pointer"):
            data.setdefault(role, {}).update(getattr(ctx, role).clean(out[role]) if getattr(ctx, role) else {})
        profiles.save(m.id, name, device_name=m.name, hardware=data["hardware"], pointer=data["pointer"],
                      buttons=data.get("buttons"))
        print(f"saved into profile '{name}'")
    return 0


def stage_old_colors(ctx):
    return ctx.hardware and ctx.hardware.cap_map().get("dpi_stages", None) and \
        ctx.hardware.cap_map()["dpi_stages"].params.get("colors")


def cmd_get(args):
    m = _pick(args)
    print(json.dumps(context_for(m).read(), indent=2))
    return 0


BUTTON_WORDS = {"LEFT": "BTN_LEFT", "RIGHT": "BTN_RIGHT", "MIDDLE": "BTN_MIDDLE", "BACK": "BTN_SIDE",
                "SIDE": "BTN_SIDE", "FORWARD": "BTN_EXTRA", "EXTRA": "BTN_EXTRA"}


def _button_name(text: str) -> str:
    src = text.strip()
    src = BUTTON_WORDS.get(src.upper(), src)
    return src if src.startswith("BTN_0x") else src.upper()


def cmd_map(args):
    m = _pick(args)
    valid = {code for code, _ in m.buttons}
    src = _button_name(args.button)
    code = devices.code_of(src)
    sends = any(code in e.keys for e in m.events) if code is not None else False
    if src not in valid and not sends:   # keys from the mouse's own keyboard interface count too
        sys.exit(f"{m.name} has no input {src}. Available: {', '.join(sorted(valid))} "
                 f"(find others with: mouseforge debug buttons)")
    app = (args.app or args.title or getattr(args, "steam", None) or "").strip()
    if app and args.shift:
        sys.exit("--app/--title overrides apply to the normal layer only")
    if app and args.action.strip().lower() == "inherit":
        action = {"type": "inherit"}
    else:
        try:
            action = actions.parse_cli_action(args.action)
        except ValueError as e:
            sys.exit(f"error: {e}")
    if action["type"] in actions.HOLD_ONLY and src.startswith("WHEEL_"):
        sys.exit(f"{action['type']} needs a button you can hold, not a wheel direction")
    name = _profile_for_edit(m)
    if app:
        field = "title" if args.title else "steam" if getattr(args, "steam", None) else "class"
        return _map_for_app(m, name, src, action, app, field)
    data = profiles.load(m.id, name)
    buttons, shift = data.get("buttons", {}), data.get("buttons_shift", {})
    target = shift if args.shift else buttons
    if args.shift and actions.is_layer(action):
        sys.exit("the shift button itself can't be mapped inside the shift layer")
    if args.shift and not any(actions.is_layer(a) for a in buttons.values()):
        print("note: no button is set to 'layer' yet, so this mapping won't be reachable until one is "
              "(e.g. mouseforge map back layer)")
    if action["type"] == "default":
        target.pop(src, None)
    else:
        target[src] = action
    profiles.save(m.id, name, device_name=m.name, hardware=data.get("hardware"), pointer=data.get("pointer"),
                  buttons=buttons, buttons_shift=shift)
    print(f"{src}{' (shift layer)' if args.shift else ''} -> {actions.describe(action)}  (profile '{name}')")
    print("The remap daemon applies this; make sure it's running: systemctl --user status mouseforge-remap")
    return 0


def cmd_chord(args):
    """Two buttons pressed together run an action: list | add A B ACTION [--ms N] | remove A B."""
    from . import chords
    m = _pick(args)
    name = _profile_for_edit(m)
    data = profiles.load(m.id, name)
    current = chords.clean(data.get("chords"))
    if args.op == "list":
        if not current:
            print(f"No chords in profile '{name}'. Add one: mouseforge chord add back forward keys:playpause")
        for c in current:
            extra = f"  (window {c['ms']} ms)" if c.get("ms") else ""
            print(f"  {chords.label(c):<46} -> {actions.describe(c['action'])}{extra}")
        return 0
    if len(args.buttons) < 2:
        sys.exit(f"usage: mouseforge chord {args.op} BUTTON BUTTON" + (" ACTION" if args.op == "add" else ""))
    a, b = (_button_name(x) for x in args.buttons[:2])
    valid = {code for code, _ in m.buttons}
    for x in (a, b):
        if x not in valid and devices.code_of(x) is None:
            sys.exit(f"{m.name} has no button {x}. Available: {', '.join(sorted(c for c in valid if 'WHEEL' not in c))}")
    if a == b or "WHEEL" in a + b:
        sys.exit("a chord needs two different buttons (not wheel directions)")
    k = chords.key([a, b])
    rest = [c for c in current if chords.key(c["buttons"]) != k]
    if args.op == "remove":
        if len(rest) == len(current):
            sys.exit(f"no chord {a} + {b} in profile '{name}'")
        print(f"removed chord {chords.label({'buttons': list(k)})}")
    else:
        if len(args.buttons) != 3:
            sys.exit("usage: mouseforge chord add BUTTON BUTTON ACTION   e.g. chord add back forward keys:playpause")
        try:
            action = actions.parse_cli_action(args.buttons[2])
        except ValueError as e:
            sys.exit(f"error: {e}")
        if action["type"] in chords.NOT_FOR_CHORDS:
            sys.exit(f"'{action['type']}' can't be a chord's action")
        entry = {"buttons": list(k), "action": action}
        if args.ms:
            entry["ms"] = args.ms
        rest.append(entry)
        print(f"{chords.label(entry)} -> {actions.describe(action)}  (profile '{name}')")
    profiles.save(m.id, name, device_name=m.name, hardware=data.get("hardware"), pointer=data.get("pointer"),
                  buttons=data.get("buttons", {}), chords=rest)
    return 0


def _map_for_app(m, name, src, action, pattern, field):
    from . import appbuttons
    if actions.is_layer(action):
        sys.exit("the shift button can't be set per app")
    gname = ""
    if field == "steam":
        from . import steam
        try:
            pattern, gname = steam.find(pattern)
        except ValueError as e:
            sys.exit(f"error: {e}")
    data = profiles.load(m.id, name)
    rules = list(data.get("app_buttons") or [])
    rule = next((r for r in rules if r["pattern"].lower() == pattern.lower() and r.get("field", "class") == field),
                None)
    if rule is None:
        rule = {"pattern": pattern, "field": field, "buttons": {}}
        if gname:
            rule["name"] = gname
        rules.append(rule)
    if action["type"] == "inherit":
        rule["buttons"].pop(src, None)
        what = "follows the profile"
    else:
        rule["buttons"][src] = action
        what = "normal (not remapped)" if action["type"] == appbuttons.PASS else actions.describe(action)
    profiles.save(m.id, name, device_name=m.name, hardware=data.get("hardware"), pointer=data.get("pointer"),
                  buttons=data.get("buttons", {}), app_buttons=rules)
    where = f"windows titled '{pattern}'" if field == "title" else gname if field == "steam" else f"'{pattern}'"
    print(f"{src} in {where} -> {what}  (profile '{name}')")
    return 0


def cmd_profile(args):
    m = _pick(args)
    dev = m.id
    op = args.op
    if op == "list":
        active = (profiles.get_active(dev) or "").lower()
        names = profiles.list_profiles(dev)
        if not names:
            print("No profiles yet. Save one with `mouseforge profile save NAME`.")
        for n in names:
            print(("* " if n.lower() == active else "  ") + n)
        return 0
    if op in ("next", "prev"):
        name = profiles.neighbour(dev, 1 if op == "next" else -1)
        if not name:
            sys.exit("No profiles saved.")
        args.name = name
        op = "apply"
    if not args.name and op not in ("library", "import", "share"):
        sys.exit(f"`profile {op}` needs a NAME")
    if op == "save":
        ctx = context_for(m)
        cur = ctx.read()
        existing = profiles.load(dev, args.name) or {}
        active = profiles.get_active(dev)
        buttons = existing.get("buttons")
        if buttons is None and active:
            buttons = (profiles.load(dev, active) or {}).get("buttons", {})
        p = profiles.save(dev, args.name, device_name=m.name, hardware=cur["hardware"], pointer=cur["pointer"],
                          buttons=buttons or {})
        profiles.set_active(dev, args.name)
        print(f"saved '{args.name}' -> {p}")
    elif op == "apply":
        ctx = context_for(m)
        try:
            for line in profiles.apply(ctx, args.name, notify=args.notify):
                print(line)
        except (KeyError, BackendError, ValueError) as e:
            if args.notify:
                profiles.notify_user("Profile switch failed", str(e))
            sys.exit(f"error: {e}")
    elif op == "delete":
        print("deleted" if profiles.delete(dev, args.name) else "no such profile")
    elif op == "show":
        data = profiles.load(dev, args.name)
        if data is None:
            sys.exit("no such profile")
        print(json.dumps(data, indent=2))
    elif op == "export":
        if not args.new_name:
            sys.exit("usage: mouseforge profile export NAME FILE")
        try:
            print(f"exported to {profiles.export_profile(dev, args.name, args.new_name)}")
        except KeyError as e:
            sys.exit(f"error: {e}")
    elif op == "share":
        from . import sharing
        data = profiles.load(dev, args.name) if args.name else None
        if data is None:
            sys.exit(f"usage: mouseforge profile share NAME   (profiles: {', '.join(profiles.list_profiles(dev))})")
        print(sharing.encode(data))
        print(f"\nSend that line to share '{data['name']}'. Import it with: mouseforge profile import 'CODE'",
              file=sys.stderr)
    elif op in ("import", "library"):
        from . import sharing
        try:
            if op == "library":
                entries, online = sharing.library_index()
                if not args.all:
                    entries = sharing.for_device(entries, dev)
                if not args.name:
                    print(f"Profile library ({'online' if online else 'offline copy'}):")
                    for i, e in enumerate(entries, 1):
                        print(f"  {i}. {e['name']:<24} {e.get('description', '')}")
                    print("\nInstall one: mouseforge profile library NUMBER-or-NAME [NEW_NAME]")
                    return 0
                pick = [e for i, e in enumerate(entries, 1) if args.name == str(i)
                        or e["name"].lower() == args.name.lower()]
                if not pick:
                    sys.exit(f"no library profile {args.name!r}; see `mouseforge profile library`")
                data = sharing.library_profile(pick[0], online)
            else:
                if not args.name:
                    sys.exit("usage: mouseforge profile import FILE|LINK|CODE [NEW_NAME] [--allow-commands]")
                data = sharing.load_source(args.name)
            for line in sharing.summary(data, dev):
                print(line)
            cmds = sharing.commands(data)
            if cmds:
                print("\nThis profile runs programs when buttons are pressed:")
                for where, cmd in cmds:
                    print(f"  {where}: {cmd}")
                print("They're left out" + ("" if args.allow_commands else
                                            "; add --allow-commands to keep them (only if you trust the source)")
                      if not args.allow_commands else "Keeping them (--allow-commands).")
            name, notes = profiles.import_data(dev, data, args.new_name or data.get("name"), device_name=m.name,
                                               keep_commands=args.allow_commands)
        except (ValueError, OSError) as e:
            sys.exit(f"error: {e}")
        print(f"imported as '{name}'  (switch to it: mouseforge profile apply '{name}')")
        for n in notes:
            print(f"note: {n}")
    elif op == "duplicate":
        try:
            print(f"created '{profiles.duplicate(dev, args.name, args.new_name)}'")
        except KeyError as e:
            sys.exit(f"error: {e}")
    elif op == "rename":
        if not args.new_name:
            sys.exit("usage: profile rename OLD NEW")
        try:
            profiles.rename(dev, args.name, args.new_name)
        except (KeyError, ValueError) as e:
            sys.exit(f"error: {e}")
        print(f"renamed to '{args.new_name}'")
    return 0


def cmd_battery(args):
    from . import battery_history as bh
    mice = devices.detect() if not args.device else [_pick(args)]
    found = False
    for m in mice:
        b = context_for(m).battery()
        if b is None:
            continue
        found = True
        bh.record(m.id, b)
        hist = bh.load(m.id, args.days)
        est = bh.describe_estimate(bh.estimate(hist))
        if b.get("percent") is None:
            print(f"{m.name}: {b.get('status')}")
        else:
            print(f"{m.name}: {b['percent']}%" + (" (charging)" if b.get("charging") else "") +
                  (f", {est}" if est else ""))
        if args.history:
            if len(hist) < 2:
                print("  no history yet: MouseForge's service records the level every 5 minutes")
            for day, lo, hi, last in (_battery_days(hist) if len(hist) >= 2 else []):
                bar = "█" * round(last / 5)
                print(f"  {day}  {bar:<20} {last:3d}%  (range {lo}-{hi}%)")
    if not found:
        print("No mouse with a readable battery.")
    return 0


def _battery_days(hist):
    """Per calendar day: (label, lowest, highest, last reading)."""
    days = {}
    for s in hist:
        key = time.strftime("%a %d %b", time.localtime(s["t"]))
        lo, hi, _ = days.get(key, (101, -1, 0))
        days[key] = (min(lo, s["p"]), max(hi, s["p"]), s["p"])
    return [(k, lo, hi, last) for k, (lo, hi, last) in days.items()]


def cmd_rules(args):
    from . import autoswitch
    m = _pick(args)
    cfg = autoswitch.load(m.id)
    op = args.op
    if op == "list":
        print(f"Per-app switching for {m.name}: {'ON' if cfg['enabled'] else 'off'}")
        d = cfg.get("default")
        print("  when no rule matches: " + ("go back to the previous profile" if not d else
                                           "keep the current profile" if d == autoswitch.KEEP else f"use '{d}'"))
        oc = cfg.get("on_connect")
        print("  when connected: " + (f"load '{oc}'" if oc else "keep the profile it had"))
        from . import steam
        for i, r in enumerate(cfg.get("rules", []), 1):
            if r.get("field") == "steam":
                what = f"steam ~ {steam.rule_label(r)}"
            else:
                what = f"{r.get('field', 'class')} ~ {r.get('pattern')!r}"
            print(f"  {i}. {what:<36} -> {r.get('profile')}")
        if not cfg.get("rules"):
            print("  (no rules) add one: mouseforge rules add --steam any Gaming")
        recent = autoswitch.recent_windows()[:8]
        if recent:
            print("\nRecently focused apps: " + ", ".join(w["class"] for w in recent))
        return 0
    if op == "games":
        from . import steam
        games = steam.installed_games()
        if not games:
            print("No installed Steam games found.")
            return 1
        for g in games:
            print(f"  {g['appid']:>8}  {g['name']}")
        print("\nUse one: mouseforge rules add --steam 'NAME or ID' PROFILE   (or --steam any)")
        return 0
    if op in ("on", "off"):
        cfg["enabled"] = op == "on"
    elif op == "add":
        if not args.pattern or not args.profile:
            sys.exit("usage: mouseforge rules add PATTERN PROFILE [--title | --steam]")
        if args.profile.lower() not in (n.lower() for n in profiles.list_profiles(m.id)):
            sys.exit(f"no profile {args.profile!r}; see `mouseforge profile list`")
        if args.steam:
            from . import steam
            try:
                appid, gname = steam.find(args.pattern)
            except ValueError as e:
                sys.exit(f"error: {e}")
            rule = {"field": "steam", "pattern": appid, "name": gname, "profile": args.profile}
            print(f"{gname} -> {args.profile}")
        else:
            rule = {"field": "title" if args.title else "class", "pattern": args.pattern, "profile": args.profile}
        cfg.setdefault("rules", []).append(rule)
        cfg["enabled"] = True
    elif op == "remove":
        try:
            cfg["rules"].pop(int(args.pattern) - 1)
        except (TypeError, ValueError, IndexError):
            sys.exit("usage: mouseforge rules remove N   (N from `rules list`)")
    elif op == "default":
        val = (args.pattern or "previous").strip()
        if val.lower() in ("previous", "back", "restore"):
            cfg["default"] = None
        elif val.lower() == "keep":
            cfg["default"] = autoswitch.KEEP
        elif val.lower() in (n.lower() for n in profiles.list_profiles(m.id)):
            cfg["default"] = val
        else:
            sys.exit("default must be 'previous', 'keep' or a profile name")
    elif op == "connect":
        val = (args.pattern or "").strip()
        names = {n.lower(): n for n in profiles.list_profiles(m.id)}
        if val.lower() in ("", "keep", "none", "off"):
            cfg["on_connect"] = None
        elif val.lower() in names:
            cfg["on_connect"] = names[val.lower()]
        else:
            sys.exit("usage: mouseforge rules connect PROFILE|keep   (profile loaded when the mouse is plugged in)")
    autoswitch.save(m.id, cfg)
    print("saved; the MouseForge service picks this up within a few seconds")
    return 0


def cmd_doctor(_args):
    from . import doctor
    marks = {"ok": "\033[32m✓\033[0m", "warn": "\033[33m!\033[0m", "fail": "\033[31m✗\033[0m", "info": "·"}
    if not sys.stdout.isatty():
        marks = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL", "info": "--  "}
    worst = 0
    for section, checks in doctor.run_all():
        print(f"\n{section}")
        for c in checks:
            worst = max(worst, {"fail": 2, "warn": 1}.get(c.status, 0))
            print(f"  {marks[c.status]} {c.title}")
            if c.detail:
                print(f"      {c.detail}")
            if c.fix:
                for line in c.fix.splitlines():
                    print(f"      fix: {line}")
    return 1 if worst == 2 else 0


def cmd_osd(args):
    from . import osd
    cfg = settings.load()
    o = cfg.setdefault("osd", {})
    words = list(args.what)
    if not words:
        print(f"on-screen display: {'on' if o.get('enabled', True) else 'off'}  style: {o.get('style', 'auto')}")
        for k, (label, default) in osd.KINDS.items():
            print(f"  {k:8} {'on' if o.get(k, default) else 'off':4} {label}")
        return
    head = words[0]
    if head == "test":
        print("shown as:", osd.show("dpi", "1600 DPI", "Stage 2 of 4", force=True))
        return
    if head in ("on", "off"):
        o["enabled"] = head == "on"
    elif head == "style" and len(words) == 2 and words[1] in dict(osd.STYLES):
        o["style"] = words[1]
    elif head in osd.KINDS and len(words) == 2 and words[1] in ("on", "off"):
        o[head] = words[1] == "on"
    else:
        sys.exit("usage: mouseforge osd [test | on | off | style auto|osd|notification | "
                 f"{'|'.join(osd.KINDS)} on|off]")
    settings.save(cfg)
    print("saved")


def cmd_clicks(args):
    """Switch health: saved click tests (default), or run one in the terminal."""
    from . import switch_health
    m = _pick(args)
    if args.op == "test":
        import select
        import threading
        from .hzmeter import HzMonitor
        meter, lock = switch_health.ClickMeter(args.ms), threading.Lock()

        def on_key(code, value, ts):
            if devices.is_mouse_button(code):
                with lock:
                    meter.key(code, value, ts)
        mon = HzMonitor(m, on_key=on_key)
        if not mon.start():
            sys.exit("error: can't read the mouse: " + ("; ".join(mon.errors) or "no input nodes"))
        print(f"Click each button normally, {switch_health.MIN_CLICKS}+ times (left and right especially). "
              f"Press Enter when done{f' or wait {args.seconds:g} s' if args.seconds else ''}.")
        try:
            select.select([sys.stdin], [], [], args.seconds or None)
        except KeyboardInterrupt:
            pass
        finally:
            mon.stop()
        with lock:
            stats = {k: dict(v) for k, v in meter.stats.items()}
        for code, st in sorted(stats.items()):
            print(f"  {devices.code_label(devices.code_name(code)):<14} {st['clicks']:>4} clicks, "
                  f"{st['chatter']} suspicious")
        if switch_health.record(m.id, stats, args.ms) is None:
            print(f"not saved: no button was clicked {switch_health.MIN_CLICKS} times")
            return 1
        print("saved")
    hist = switch_health.load(m.id)
    if not hist:
        print(f"{m.name}: no click tests saved yet. Run `mouseforge clicks test` or Test mouse → Click test.")
        return 0
    print(f"{m.name}: {len(hist)} click test(s)")
    for h in hist[-args.last:]:
        parts = [f"{devices.code_label(n)} {ch}/{c}" for n, (c, ch, _g) in sorted(h["b"].items())]
        print(f"  {switch_health.when(h['t'])}  " + ", ".join(parts) + "  (suspicious/clicks)")
    warn = switch_health.warnings(m.id)
    for w in warn:
        print("warning: " + w)
    if not warn:
        print("switches healthy in the latest test")
    return 2 if warn else 0


def cmd_nickname(args):
    """Show, set or clear a mouse's nickname."""
    from . import nicknames
    m = _pick(args)
    if args.clear:
        nicknames.set_nickname(m.id, "")
        print(f"{m.name}: nickname cleared")
    elif args.name:
        print(f"{m.name}: now called '{nicknames.set_nickname(m.id, ' '.join(args.name))}'")
    else:
        nick = nicknames.get(m.id)
        print(f"{m.name}: {repr(nick) if nick else 'no nickname'}")
    return 0


def cmd_hand(args):
    """Left/right-handed: status | left | right | toggle (applies now and saves it in the active profile)."""
    from . import handedness, osd
    m = _pick(args)
    ctx = context_for(m)
    if not handedness.supported(ctx):
        sys.exit(f"left-handed mode can't be set for {m.name} on this desktop")
    try:
        now = bool(ctx.read().get("pointer", {}).get(handedness.KEY, handedness.current(m)))
    except Exception:
        now = handedness.current(m)
    if args.op == "status":
        print(f"{m.name}: {handedness.label(now).lower()}")
        return 0
    want = {"left": True, "right": False, "toggle": not now}[args.op]
    try:
        for line in handedness.set_left_handed(ctx, want):
            print(line)
    except (BackendError, OSError) as e:
        sys.exit(f"error: {e}")
    print(f"{m.name}: {handedness.label(want).lower()}")
    if args.notify:
        osd.show("handed", handedness.label(want), m.label)
    return 0


def cmd_sens(args):
    """eDPI, cm/360, and converting sensitivity between games."""
    from . import sens
    if args.game == "games":
        for k, name, yaw in sens.GAMES:
            print(f"  {k:<10} {name:<42} yaw {yaw:g}")
        print("\nOr give any yaw value (degrees per count at sensitivity 1) instead of a game.")
        return 0
    try:
        yaw = sens.game_yaw(args.game)
        to_yaw = sens.game_yaw(args.to) if args.to else None
    except ValueError as e:
        sys.exit(f"error: {e}")
    dpi, note = args.dpi, ""
    if not dpi:
        try:
            mice = devices.detect()
            m = devices.find(args.device, mice) if mice else None
        except Exception:
            m = None
        if m and profiles.get_active(m.id):
            raw, mult = sens.effective_dpi(profiles.load(m.id, profiles.get_active(m.id)))
            if raw:
                dpi = round(raw * mult)
                note = f"  ({raw} DPI from profile '{profiles.get_active(m.id)}'" + \
                       (f" × {mult:g} MouseForge multiplier" if abs(mult - 1) > 1e-6 else "") + ")"
    if not dpi:
        sys.exit("error: couldn't tell your DPI; add --dpi N")
    gname = sens.NAMES.get(args.game.lower(), args.game)
    print(f"DPI {dpi}{note}")
    if args.cm:
        print(f"{gname}: sensitivity {sens.nice(sens.sens_for_cm(args.cm, dpi, yaw))} for {args.cm:g} cm per 360°")
        return 0
    if args.sens is None:
        sys.exit("usage: mouseforge sens GAME SENS [--to GAME] [--dpi N] [--to-dpi N]   or   sens GAME --cm 35")
    cm = sens.cm_per_360(dpi, args.sens, yaw)
    print(f"{gname} {sens.nice(args.sens)}: eDPI {sens.edpi_text(dpi, args.sens)}, {cm:.1f} cm per 360° "
          f"({cm / sens.CM_PER_INCH:.1f} in)")
    if to_yaw:
        to_dpi = args.to_dpi or dpi
        conv = sens.convert(args.sens, yaw, to_yaw, dpi, to_dpi)
        print(f"{sens.NAMES.get(args.to.lower(), args.to)}: sensitivity {sens.nice(conv)}"
              + (f" at {to_dpi} DPI" if to_dpi != dpi else ""))
    return 0


def cmd_record(args):
    """Record a macro from the keyboard and mouse, print it, and optionally map it to a button."""
    import argparse as _ap
    import termios
    from .remap import recorder
    try:
        stop = actions.parse_shortcut(args.stop_key)
    except ValueError as e:
        sys.exit(f"error: --stop-key: {e}")
    if len(stop) != 1:
        sys.exit("error: --stop-key must be a single key")
    timing = args.timing.strip().lower().removesuffix("ms")
    if timing not in ("recorded", "none") and not timing.isdigit():
        sys.exit("error: --timing is recorded, none, or a gap in ms (e.g. 50)")
    if args.map:
        m = _pick(args)   # fail before recording, not after
    try:
        rec = recorder.Recorder(stop_keys=stop)
    except ImportError:
        sys.exit("python-evdev isn't installed.")
    if not rec.devices:
        sys.exit("No keyboard or mouse could be read." +
                 (" Add yourself to the input group and log in again." if rec.denied else ""))
    stop_label = actions.format_keys(stop)
    print(f"Recording keys{'' if args.no_mouse else ' and clicks'}… press {stop_label} to stop"
          + (f" (or wait {args.seconds:g} s)" if args.seconds else "") + ".", flush=True)
    tty = sys.stdin.isatty()
    saved = None
    if tty:   # don't echo what's typed, and don't let it run in the shell afterwards
        saved = termios.tcgetattr(sys.stdin)
        quiet = termios.tcgetattr(sys.stdin)
        quiet[3] &= ~(termios.ECHO | termios.ICANON)
        termios.tcsetattr(sys.stdin, termios.TCSANOW, quiet)
    try:
        rec.start()
        rec.join(args.seconds or None)
    except KeyboardInterrupt:
        pass
    finally:
        rec.stop()
        rec.join(1)
        if tty:
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
            termios.tcsetattr(sys.stdin, termios.TCSANOW, saved)
    cleaned = recorder.clean_events(rec.snapshot(), include_mouse=not args.no_mouse)
    steps, truncated = recorder.events_to_steps(cleaned, delays=timing == "recorded",
                                                fixed_ms=int(timing) if timing.isdigit() else 0)
    if not steps:
        print("Nothing was recorded.")
        return 1
    text = actions.format_macro(steps)
    if truncated:
        print(f"note: kept the first {actions.MAX_MACRO_STEPS} steps")
    total = sum(st["ms"] for st in steps if st["op"] == "wait")
    print(f"{len(steps)} step(s), {total} ms of waits:\n  {text}")
    kind = {"once": "macro", "repeat": "macro-repeat", "toggle": "macro-toggle"}[args.mode]
    if not args.map:
        quoted = "'" + text.replace("'", "'\\''") + "'"
        print(f"Map it with:  mouseforge map BUTTON {kind}:{quoted}")
        return 0
    ns = _ap.Namespace(**vars(args))
    ns.button, ns.action, ns.shift, ns.title = args.map, f"{kind}:{text}", False, None
    return cmd_map(ns)


def cmd_debug(args):
    """Live polling rate vs the configured rate (`mouseforge debug hz`)."""
    import signal
    import time
    from . import hzmeter
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)   # quit quietly when piped into `head` etc.
    if args.what == "buttons":
        from . import buttonprobe
        m = _pick(args)
        print(f"Press buttons on {m.name} (Ctrl+C to stop). Each line is the name to use with `mouseforge map`.")
        try:
            buttonprobe.watch(m, args.seconds,
                              lambda n: print(f"  {n:<22} {devices.code_label(n)}", flush=True))
        except OSError as e:
            sys.exit(f"error: {e}")
        except KeyboardInterrupt:
            pass
        return 0
    m = _pick(args)
    ctx = context_for(m)
    expected, note = hzmeter.expected_rate(ctx)
    mon = hzmeter.HzMonitor(m)
    if not mon.start():
        sys.exit("can't read the mouse: " + ("; ".join(mon.errors) or "no input nodes") +
                 " (you need to be in the 'input' group)")
    tty = sys.stdout.isatty()
    log = open(args.log, "a", encoding="utf-8") if args.log else None
    print(f"{m.name}: expected {f'{expected} Hz ({note})' if expected else 'unknown (' + note + ')'}")
    if mon.via != "direct":
        print("note: " + mon.note)
    print("Move the mouse quickly in circles. Ctrl+C to stop.\n")
    marks = {"ok": "OK  ", "low": "LOW ", "high": "HIGH", "unknown": "    "}
    end = time.monotonic() + args.seconds if args.seconds else None
    samples = []
    try:
        while end is None or time.monotonic() < end:
            time.sleep(0.5)
            snap = mon.snapshot()
            if snap["hz"] is None or snap["last"] is None:
                line = "waiting for movement…"
                kind = "unknown"
            else:
                samples.append(snap["hz"])
                kind, msg = hzmeter.verdict(snap["hz"], expected)
                line = (f"{snap['hz']:7,.0f} Hz   peak {snap['peak']:7,.0f} Hz" +
                        (f"   expected {expected} Hz   {marks[kind]} {msg}" if expected else
                         f"   looks like {hzmeter.nearest_rate(snap['peak'])} Hz"))
            if snap["dropped"]:
                line += f"   ({snap['dropped']} drop(s): system busy)"
            if tty:
                print("\r\033[K" + line, end="", flush=True)
            elif snap["hz"] is not None or not samples and not getattr(cmd_debug, "_waited", False):
                cmd_debug._waited = True
                print(line, flush=True)
            if log and snap["hz"] is not None:
                log.write(f"{time.strftime('%H:%M:%S')} {line.strip()}\n")
    except KeyboardInterrupt:
        pass
    finally:
        mon.stop()
        if log:
            log.close()
    if tty:
        print()
    if samples:
        import statistics
        peak = max(samples)
        kind, msg = hzmeter.verdict(peak, expected)
        print(f"\nsummary: median {statistics.median(samples):,.0f} Hz, peak {peak:,.0f} Hz"
              + (f", expected {expected} Hz: {msg}" if expected else ""))
        return 0 if kind in ("ok", "unknown") else 2
    print("\nno movement measured")
    return 1


def cmd_autostart(args):
    from . import autostart
    if args.state == "on":
        print(f"the tray icon will start at login ({autostart.enable()})")
    elif args.state == "off":
        autostart.disable()
        print("the tray icon won't start at login")
    else:
        print("on" if autostart.is_enabled() else "off")
    return 0


def cmd_restore(args):
    """Re-apply each connected mouse's active profile (used at login)."""
    rc = 0
    for m in devices.detect():
        name = profiles.get_active(m.id)
        if not name:
            continue
        try:
            for line in profiles.apply(context_for(m), name):
                print(line)
        except Exception as e:
            print(f"{m.name}: {e}", file=sys.stderr)
            rc = 1
    return rc


def cmd_gui(args):
    from .gui.app import run
    return run(start_hidden=args.tray)


def cmd_daemon(_args):
    from .remap.daemon import main as dmain
    return dmain()


def build_parser():
    p = argparse.ArgumentParser(prog="mouseforge", description=f"{APP_NAME} - configure any mouse on Linux")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-d", "--device", help="mouse to use: index, vid:pid or part of the name (default: first)")
    sub = p.add_subparsers(dest="cmd")
    # let -d also be given after the subcommand ("mouseforge set -d glorious dpi=800")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-d", "--device", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    _add = sub.add_parser
    sub.add_parser = lambda *a, **k: _add(*a, parents=[common], **k)

    s = sub.add_parser("list", help="list detected mice")
    s.add_argument("--all", action="store_true", help="include keyboards that expose a pointer")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("info", help="show what can be configured on a mouse and current values")
    s.add_argument("--no-probe", action="store_true", help="don't query the device (firmware/battery)")
    s.set_defaults(fn=cmd_info)

    s = sub.add_parser("get", help="print current settings as JSON")
    s.set_defaults(fn=cmd_get)

    s = sub.add_parser("set", help="change settings, e.g. dpi=800,1600,3200 polling_rate=1000 speed=0",
                       description="Keys: dpi_stages (dpi), active_stage (stage), polling_rate (poll), debounce, "
                                   "motion_sync, onboard_slot (slot), speed (sensitivity), accel_profile "
                                   "(flat|adaptive), natural_scroll, left_handed, scroll_factor, middle_emulation. "
                                   "DPI stages take colours too: dpi=800:#ff0000,1600:#00ff00")
    s.add_argument("settings", nargs="+", metavar="KEY=VALUE")
    s.add_argument("--save", action="store_true", help="also store the change in the active profile")
    s.set_defaults(fn=cmd_set)

    s = sub.add_parser("map", help="remap a button in the active profile",
                       description="ACTION: default | disabled | button:middle | keys:ctrl+c | scroll:up | "
                                   "command:'konsole' | profile:next | profile:NAME | dpi:next | dpi:prev | dpi:2 | "
                                   "sniper:30 | precision:30 (toggle) | layer | macro:'ctrl+c, wait 50, click left' | "
                                   "macro-repeat:'click left, wait 40' (rapid-fire) | macro-toggle:'hold w, wait 1000' | "
                                   "gesture:kde | gesture:media | gesture:'up=keys:meta+w; down=keys:meta+d; tap=default'")
    s.add_argument("button", help="BTN_SIDE, BTN_EXTRA, BTN_MIDDLE, WHEEL_LEFT... (or back/forward/middle)")
    s.add_argument("action")
    s.add_argument("--shift", action="store_true", help="map it in the shift layer (used while a 'layer' button is held)")
    s.add_argument("--app", metavar="PATTERN", help="only in this app (window class, wildcards allowed, e.g. firefox); "
                                                    "ACTION 'default' = not remapped there, 'inherit' = drop the override")
    s.add_argument("--title", metavar="PATTERN", help="only in windows whose title matches (e.g. '*YouTube*')")
    s.add_argument("--steam", metavar="GAME", help="only in this Steam game (name, app id, or 'any')")
    s.set_defaults(fn=cmd_map)

    s = sub.add_parser("chord", help="two buttons pressed together run an action: `chord list`, "
                                     "`chord add back forward keys:playpause`, `chord remove back forward`")
    s.add_argument("op", choices=["list", "add", "remove"])
    s.add_argument("buttons", nargs="*", metavar="BUTTON BUTTON [ACTION]",
                   help="two buttons (back, forward, middle, BTN_TASK…) and, for add, an ACTION as in `map`")
    s.add_argument("--ms", type=int, metavar="N", help="how long to wait for the second button (20-250, default 60)")
    s.set_defaults(fn=cmd_chord)

    s = sub.add_parser("nickname", help="give a mouse a short name shown in the app, tray and pop-ups "
                                        "(`nickname Desk mouse`, `nickname --clear`)")
    s.add_argument("name", nargs="*", help="the new nickname")
    s.add_argument("--clear", action="store_true", help="go back to the device's own name")
    s.set_defaults(fn=cmd_nickname)

    s = sub.add_parser("clicks", help="switch health: saved click tests and double-click warnings; "
                                      "`clicks test` runs one in the terminal")
    s.add_argument("op", nargs="?", default="history", choices=["history", "test"])
    s.add_argument("--ms", type=int, default=60, help="a press sooner than this after a release is suspicious")
    s.add_argument("--seconds", type=float, default=0, help="`test`: stop after this long instead of on Enter")
    s.add_argument("--last", type=int, default=10, help="how many tests to list (default 10)")
    s.set_defaults(fn=cmd_clicks)

    s = sub.add_parser("hand", help="left/right-handed: `hand left`, `hand right`, `hand toggle` (good for a "
                                    "hotkey, with --notify), `hand status`")
    s.add_argument("op", nargs="?", default="status", choices=["status", "left", "right", "toggle"])
    s.add_argument("--notify", action="store_true", help="show the on-screen display")
    s.set_defaults(fn=cmd_hand)

    s = sub.add_parser("sens", help="eDPI and cm/360 for a game, and the same feel in another game "
                                    "(`sens cs2 1.2 --to valorant`, `sens valorant --cm 35`, `sens games`)")
    s.add_argument("game", help="cs2, apex, valorant, overwatch, cod… (`sens games` lists them) or a yaw value")
    s.add_argument("sens", nargs="?", type=float, help="your sensitivity in that game")
    s.add_argument("--to", metavar="GAME", help="convert to this game")
    s.add_argument("--dpi", type=int, help="your DPI (default: the active profile's stage × MouseForge multiplier)")
    s.add_argument("--to-dpi", type=int, metavar="N", help="DPI you'll use in the other game (default: same)")
    s.add_argument("--cm", type=float, help="the sensitivity for this many cm per 360° instead")
    s.set_defaults(fn=cmd_sens)

    s = sub.add_parser("record", help="record a macro by doing it: keys and clicks until Esc",
                       description="Records every keyboard and mouse (nothing is blocked), prints the macro, "
                                   "and with --map puts it on a button.")
    s.add_argument("--map", metavar="BUTTON", help="map the recording to this button (back, forward, BTN_EXTRA…)")
    s.add_argument("--mode", choices=["once", "repeat", "toggle"], default="once",
                   help="with --map: run once per press (default), repeat while held, or toggle")
    s.add_argument("--app", metavar="PATTERN", help="with --map: only in this app")
    s.add_argument("--timing", default="recorded", metavar="recorded|none|MS",
                   help="keep the recorded pauses (default), drop them, or use a fixed gap in ms")
    s.add_argument("--no-mouse", action="store_true", help="record only the keyboard")
    s.add_argument("--stop-key", default="esc", metavar="KEY", help="key that ends the recording (default esc)")
    s.add_argument("--seconds", type=float, default=0, help="stop after this long")
    s.set_defaults(fn=cmd_record)

    s = sub.add_parser("profile", help="manage profiles")
    s.add_argument("op", choices=["list", "save", "apply", "delete", "show", "rename", "duplicate", "export",
                                  "import", "share", "library", "next", "prev"],
                   help="export NAME FILE | import FILE|LINK|CODE [NEW_NAME] | share NAME (prints a share code) | "
                        "library [NUMBER|NAME [NEW_NAME]] | duplicate NAME [NEW_NAME] | rename OLD NEW")
    s.add_argument("name", nargs="?")
    s.add_argument("new_name", nargs="?")
    s.add_argument("--notify", action="store_true", help="show a desktop notification (good for hotkeys)")
    s.add_argument("--allow-commands", action="store_true",
                   help="import/library: keep actions that run programs (left out by default)")
    s.add_argument("--all", action="store_true", help="library: also list profiles made for other mice")
    s.set_defaults(fn=cmd_profile)

    s = sub.add_parser("battery", help="show the battery level of wireless mice, and the time left")
    s.add_argument("--history", action="store_true", help="also show the level day by day")
    s.add_argument("--days", type=float, default=7, help="how much history to use (default 7)")
    s.set_defaults(fn=cmd_battery)

    s = sub.add_parser("rules", help="per-app automatic profile switching (KDE Plasma)",
                       description="list | on | off | add PATTERN PROFILE [--title|--steam] | remove N | "
                                   "default previous|keep|PROFILE | connect PROFILE|keep (profile loaded when the "
                                   "mouse is plugged in or at login) | games (installed Steam games)")
    s.add_argument("op", choices=["list", "on", "off", "add", "remove", "default", "connect", "games"])
    s.add_argument("pattern", nargs="?", help="glob on the window class, e.g. 'firefox' (or title with --title, "
                                              "or a Steam game's name / app id / 'any' with --steam)")
    s.add_argument("profile", nargs="?")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--title", action="store_true", help="match the window title instead of the app class")
    g.add_argument("--steam", action="store_true", help="match a Steam game by name or app id ('any' = every game); "
                                                        "`rules games` lists installed games")
    s.set_defaults(fn=cmd_rules)

    s = sub.add_parser("doctor", help="check your setup and show how to fix anything missing")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("osd", help="on-screen display for DPI/profile changes: `osd`, `osd test`, `osd off`, "
                                   "`osd sniper on`, `osd style notification`")
    s.add_argument("what", nargs="*")
    s.set_defaults(fn=cmd_osd)
    s = sub.add_parser("debug", help="live diagnostics: `debug hz` (real polling rate), `debug buttons` (what each button sends)")
    s.add_argument("what", choices=["hz", "buttons"],
                   help="hz: measure the polling rate live; buttons: show what each button sends")
    s.add_argument("--seconds", type=float, default=0, help="stop after this many seconds (default: until Ctrl+C)")
    s.add_argument("--log", metavar="FILE", help="also append each reading to FILE")
    s.set_defaults(fn=cmd_debug)

    s = sub.add_parser("autostart", help="start the tray icon at login: on | off | status")
    s.add_argument("state", choices=["on", "off", "status"], nargs="?", default="status")
    s.set_defaults(fn=cmd_autostart)

    s = sub.add_parser("restore", help="re-apply the active profile of every connected mouse")
    s.set_defaults(fn=cmd_restore)

    s = sub.add_parser("gui", help="open the graphical app")
    s.add_argument("--tray", action="store_true", help="start minimised to the system tray")
    s.set_defaults(fn=cmd_gui)

    s = sub.add_parser("daemon", help="run the button-remapping daemon (normally a systemd user service)")
    s.set_defaults(fn=cmd_daemon)
    return p


def main(argv=None):
    import os
    try:
        rc = _main(argv)
        sys.stdout.flush()   # surface a closed pipe here rather than as noise at interpreter exit
        return rc
    except BrokenPipeError:   # e.g. `mouseforge debug hz | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


def _fill_positionals(p, args, extras: list[str]) -> list[str]:
    """Python 3.12 and older leave a command's optional positionals empty when an option comes before
    them (`rules add --steam silksong RL`) and call their values unrecognized. Put them back in order;
    returns what's really left over."""
    import argparse
    sub = next((a for a in p._actions if isinstance(a, argparse._SubParsersAction)), None)
    sp = sub.choices.get(getattr(args, "cmd", None)) if sub else None
    rest = list(extras)
    if sp is None:
        return rest
    for a in sp._actions:
        if a.option_strings or not rest or rest[0].startswith("-") or a.dest == argparse.SUPPRESS:
            continue
        cur = getattr(args, a.dest, None)
        conv = a.type or (lambda v: v)
        if a.nargs == "?" and cur == a.default:
            vals = [rest.pop(0)]
        elif a.nargs == "*" and not cur:
            vals, rest = list(rest), []
        else:
            continue
        try:
            vals = [conv(v) for v in vals]
        except (TypeError, ValueError):
            sp.error(f"argument {a.dest}: invalid value: {vals[0]!r}")
        for v in vals:
            if a.choices is not None and v not in a.choices:
                sp.error(f"argument {a.dest}: invalid choice: {v!r} (choose from {', '.join(map(str, a.choices))})")
        setattr(args, a.dest, vals[0] if a.nargs == "?" else vals)
    return rest


def _main(argv=None):
    p = build_parser()
    args, extras = p.parse_known_args(argv)
    if extras:
        extras = _fill_positionals(p, args, extras)
        if extras:
            p.error("unrecognized arguments: " + " ".join(extras))
    if not getattr(args, "fn", None):
        import os
        graphical = os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")
        args = p.parse_args((["-d", args.device] if args.device else []) + (["gui"] if graphical else ["info"]))
    return args.fn(args) or 0
