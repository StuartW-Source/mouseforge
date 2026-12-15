# One pointer speed Implementation Plan

> Executed natively in one session (the user said "Yes, part 6"), tests first.

**Goal:** One Pointer speed and one Scroll speed control that read the same on every desktop, with a
"How is this applied?" link.

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 6

## Calls made while planning

- **The control in use isn't repeated under More settings**: two sliders for one value would confuse. The
  other one (MouseForge's multiplier, where the desktop has its own speed) is there.
- **A multiplier that isn't 1 is mentioned next to the main sliders**, because it changes the speed from a
  closed section.
- **The ranges stay as they are** (desktop -1 to 1, multiplier 0.1 to 4): the desktop's scale isn't a percentage.
- **Where the sliders need the remap service, the page says so when it isn't running.**

## Review Focus

- The slider must store under the right section (`pointer` or `motion`) on each kind of desktop
- The multiplier note follows edits, profile switches and Undo
- CLI names and labels don't change

### Task 1: `gui/pointer_page.py`: `main_caps(ptr_caps)`, `explain(pointer, main_motion)`, `note(values, main_motion)`
### Task 2: Pointer page: labels, link, note, service banner
### Task 3: README, spec, screenshots
