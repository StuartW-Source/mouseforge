# Buttons page as a mouse Implementation Plan

> Executed natively in one session (the user said "Yes, part 4"), tests first.

**Goal:** Set up a button by clicking it on a drawing of a mouse, or by pressing it on the real one.

**Architecture:** `gui/buttons_view.py` draws the mouse and its labels from a list of `Entry` rows that
`gui/app.py` also uses for the table. `gui/press_watch.py` reports presses on the real mouse while the page
is open, on top of `buttonprobe.Listener`.

**Spec:** `docs/superpowers/specs/2026-12-14-friendlier-app-design.md`, part 4

## Calls made while planning

- **The thumb grid is drawn for known MMO mice by name, or once six keyboard-type buttons were found.**
  Counting reported buttons doesn't work: many ordinary mice claim 16 buttons they don't have.
- **On grid mice, back/forward go to "Other buttons"**: we can't know where they are.
- **A press opens the dialog, except left, right and the wheel**, which are used to operate the page: those
  only flash.
- **Remapped buttons can't be recognised by pressing them.** The service holds the mouse, so only what the
  button was changed *to* can be seen. Such input is ignored rather than shown as the wrong button.
- The kernel is told to leave out movement (EVIOCSMASK), so an 8 kHz mouse doesn't keep the app busy.

## Review Focus

- A button remapped to middle click must not flash or open the middle button
- A keyboard on the same receiver must not open dialogs while typing
- Unplugging while listening must not spin on a dead device
- Nothing listens when another page, window or dialog is in front
- Mice sending BTN_BACK/BTN_FORWARD instead of BTN_SIDE/BTN_EXTRA get them on the drawing; with both, only
  SIDE/EXTRA are placed

### Task 1: `buttonprobe`: `Listener.read() -> [(name, from_twin)]` incl. wheel, `.lost`, motion mask; `poll()` as before
### Task 2: `gui/buttons_view.py`: `Entry`, `has_grid(name, codes)`, `place(codes, grid) -> (placed, others)`, `ButtonsView(clicked(str))` with `set_entries`, `flash(code)`
### Task 3: `gui/press_watch.py`: `outputs(actions) -> set`, `PressWatch(pressed(str))` with `start(mouse)`, `stop()`
### Task 4: Buttons page: Mouse/List switch (remembered in settings `ui.buttons_view`), presses, hint
### Task 5: README, ROADMAP, spec, screenshots, suite lists
