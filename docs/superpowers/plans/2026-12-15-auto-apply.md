# Auto-apply with Undo Implementation Plan

> Executed natively in one session (the user said "Yes, part 2"), tests first.

**Goal:** Every change applies to the mouse and saves in the profile in use by itself, and can be undone.

**Architecture:** The window remembers the values it last showed (`_base`). 400 ms after the last change it
compares the controls with them, stores only the differences in the profile, and sends only those to the
mouse. Each batch is one undo step. Values that couldn't be sent are kept and retried.

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 2

## Global Constraints

- 400 ms after the last change; sliders on release; 20 undo steps per session.
- Profile file format, CLI and remap service don't change.

## Calls made while planning

- **Only changed settings are stored and sent.** Storing everything would pin today's DPI into a
  buttons-only profile the first time a button is changed. Exception: changing the onboard slot sends all
  hardware settings, because they are written to that slot (as before).
- **⋯ → Send all settings again** for mice that can't report their settings: the app may show a value the
  mouse doesn't have, and "change nothing, press Apply" is gone.
- **The wheel only changes a control that has focus.** Scrolling a page over a drop-down must not change
  the mouse now that changes apply by themselves.
- Undo is also Ctrl+Z and ⋯ → Undo last change, since the toast goes away.

## Review Focus

- The service switches profile while a change is waiting → it belongs to the profile that was shown
- Undo after switching profile → restores the other profile's file, leaves the mouse alone
- No active profile but a profile called "Default" exists → must not be overwritten
- Mouse back, but its driver isn't ready → the unsent change must not be counted as sent
- Profile renamed or deleted after a change → Undo follows the rename, and never brings a deleted one back

### Task 1: `profiles.merge_changes(data, old, new) -> dict`
Puts the differences between two sets of values onto `data`: per key for hardware, pointer, buttons,
buttons_shift and motion; whole lists for app_buttons and chords. `old`/`new` swapped = undo.

### Task 2: Window (`gui/app.py`; `tests/test_autoapply.py`)
- `_mark_dirty()` starts `_apply_timer` (400 ms); `apply() -> bool` does the pending change now; `undo()`
- `_send(ctx, values) -> str`: "" or the error; keeps failed values in `_unsent[mouse id]`
- `apply()` runs before anything that changes the shown profile or mouse, and on close/quit
- Retry after 5 s, doubling up to 60 s, and when the mouse is connected again

### Task 3: Controls (`gui/widgets.py`): slider on release, wheel guard, typed decimals only when finished

### Task 4: Remove Save/Apply/Revert, update existing tests, README, ROADMAP, screenshots, suite lists
