# Automation picker Implementation Plan

> Executed natively in one session (the user said "Approve, start"), tests first.

**Goal:** Choose what an automation rule matches from a list of apps and presets instead of typing a pattern.

**Architecture:** `mouseforge/apps.py` (no Qt) knows installed and running apps, the presets, and whether a
rule's app turned out to have another window name. `mouseforge/gui/app_picker.py` is an editable combo box
showing them in sections. `gui/automation.py` uses it for rule rows. The service notes which app each
recently focused window belongs to.

**Tech Stack:** Python ≥ 3.10, PyQt6, plain-script tests (`tests/_common.py`).

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 1

## Global Constraints

- Works on every supported desktop; no new dependencies; old `app_rules.json` files load unchanged.
- The only new rule key is the optional `"name"`. Typing patterns with `*` and `?` keeps working.

## Correction to the spec

Proton games started outside Steam (Heroic, Lutris) have windows named `steam_app_…`, not `….exe`. So there
are three game presets: Any Steam game (field steam, `*`), Any Proton game (class, `steam_app_*`) and
Any Windows program (class, `*.exe`).

## Review Focus

- "Window title contains…" left unfilled (`**`) must not match every window → saved as an empty pattern (Task 2)
- Typing over a picked app must drop its name, or the row would claim to match something else (Task 2)
- Opening and closing the list without choosing must not change the rule (Task 2)
- Apps that share a program (web apps, `python3 …`) must not all show as open (Task 1)
- Broken, hidden and user-overridden `.desktop` files must not break or pollute the list (Task 1)

### Task 1: Apps (`mouseforge/apps.py`, `autoswitch.record_recent`, `remap/daemon.py`; `tests/test_apps.py`)

Produces:
- `installed(dirs=None) -> list[App]`; `App(id, name, icon, wmclass, program, args)`, sorted by name
- `running(apps, proc=Path("/proc")) -> list[App]`: by systemd app scope (`app-…<id>…`), else program name
- `app_id_of(pid, proc) -> str`: desktop id from the process's systemd scope
- `pattern_for(app, recent) -> str`: the window name actually seen, else `StartupWMClass`, else the id
- `PRESETS`: label, explanation and rule for each preset
- `correction(rule, recent, apps) -> str`: the real window class when the rule's app was seen under another name
- `autoswitch.record_recent(..., app="")` stores the app's desktop id as `"app"`

### Task 2: Picker and rule rows (`gui/app_picker.py`, `gui/automation.py`; `tests/test_apps.py`, `tests/test_steam.py`)

Produces: `AppPicker(rule)` with `picked(dict)` and `edited()` signals, `rule_part() -> {pattern, name?}`.
Choosing an entry may change the row's field. "Add rule" opens the list. The two "Add from…" buttons go.
Steam rows keep their game list.

### Task 3: Wrong-window-name warning (`gui/automation.py`)

A ⚠ button in the row, explaining the mismatch; clicking it offers the window name that was seen.

### Task 4: Full suite, README, ROADMAP, screenshots, `SUITES` in `packages.yml`, `run_all.sh`
