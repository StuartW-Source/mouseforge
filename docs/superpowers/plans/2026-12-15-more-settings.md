# More settings Implementation Plan

> Executed natively in one session (the user said "go on to part 5"), tests first.

**Goal:** Each page shows the settings most people want; the rest sit in a "More settings" section that
remembers whether it was left open.

**Architecture:** `gui/widgets.py` gets `MoreSection`; `gui/app.py` sorts each page's settings into the page or
its section. Open sections are stored by page name in settings `ui.more_open`.

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 5

## Calls made while planning

- **The Advanced page goes away**: debounce, motion sync, onboard slot etc. are Performance → More settings.
- **The heading names what's inside**, so nothing has to be hunted for.
- **Where the desktop has no speed or scroll setting of its own, MouseForge's multiplier takes its place**
  among the essentials; otherwise both multipliers are under More settings.
- **A driver's own "performance" settings stay in view** (e.g. SmartShift on Logitech mice).
- **Device:** on-screen display and debug go under More settings. Technical details is part 7.
- **Lighting, Buttons and Automation don't change**: hiding chords would hide what a button does.

## Review Focus

- A hidden setting keeps its value and is still saved
- A mouse with only advanced settings must not get an empty-looking page
- Opening a section at the bottom of a page must bring its contents into view
- Following a light/dark switch must keep the page, an edit not yet applied, and an open dialog

### Task 1: `MoreSection(names, opened)`: `lay`, `toggled(bool)`, `is_open()`
### Task 2: Performance, Pointer and Device use it; remembered in `ui.more_open`
### Task 3: Follow the desktop's light/dark switch (`ApplicationPaletteChange` only reaches `event()`)
### Task 4: README, ROADMAP, spec, screenshots, suite lists
