# Visual macro editor Implementation Plan

> Executed natively in one session (the user said "Yes, part 8"), tests first.

**Goal:** Build a macro as a list of steps that can be dragged into order; text stays one click away.

**Architecture:** `keyboard.py` finds the keyboard layout and which keys type a character. `gui/macro_editor.py`
shows steps as rows and reads them back; both it and the text box edit the same steps.

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 8

## Calls made while planning

- **Type text is turned into key presses for the user's keyboard layout** (libxkbcommon, US if it's missing).
  Remaps send physical keys, so a US assumption would type " for @ on a UK keyboard.
- **Runs of two or more character keys are shown as Type text.** Same steps, stored as before.
- **Switching view never drops anything**: an unfinished step or a mistake in the text keeps you where you are.
- The view last used is remembered (`ui.macro_view`).
- The drag handle also works from the keyboard (arrow up/down).

## Review Focus

- Every step kind survives list -> steps -> text -> steps, including mouse buttons held down and the Sleep key
- Characters that need AltGr, and ones the layout can't type
- The 200-step limit counts typed characters
- Scrolling over the list must not change values

### Task 1: `keyboard.py`: `layout() -> (layout, variant)`, `char_keys(layout, variant) -> {char: [KEY_..]}`
### Task 2: `gui/macro_editor.py`: `rows_from(steps, chars)`, `MacroSteps(changed)` with `set_steps`, `steps`, `add`, `move`, `remove`
### Task 3: Action dialog: list/text switch, presets, Record
### Task 4: README, ROADMAP, spec, screenshots, suite lists
