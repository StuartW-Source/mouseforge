# Plain-words Device page Implementation Plan

> Executed natively in one session (the user said "Yes, part 7"), tests first.

**Goal:** The Device page says in sentences how the mouse is connected, its battery, what controls it and
whether remapping works; ids and paths are under a collapsed "Technical details".

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 7

## Calls made while planning

- **One short line per fact with ✓ or !**, instead of one long sentence: easier to scan and to add a fix to.
- **"Connected by USB" when we can't tell cable from receiver**: no guessing from names like "Wireless".
- Problems link to **Setup check**, on the page and in the "Hardware settings unavailable" banner.
- Technical details uses the same remembered section as More settings.

## Review Focus

- Asleep, charging and unknown battery levels; no battery at all (no line)
- A driver that's present but can't open the mouse must not get a ✓
- The battery line follows updates without rebuilding the page
- Device names and driver messages are escaped

### Task 1: `gui/device_page.py`: `connection(mouse, hw)`, `lines(ctx, battery, estimate, service, problems)`, `to_html(lines)`
### Task 2: Device page, banner link, `MoreSection(title=)`
### Task 3: README, ROADMAP, spec, screenshots, suite lists
