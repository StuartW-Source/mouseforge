# A friendlier MouseForge — design

## Why

MouseForge is ready to be pushed as *the* Linux mouse utility, and the people it will now reach (Ubuntu
and Fedora users installing a `.deb`/`.rpm`) are not the people who built it. Today the app works but
asks you to think like its author: tables of identical "Change" buttons, two speed controls, a Save
button with unclear rules, a macro mini-language, device internals on show, and no guidance on first
launch. The goal is an app a newcomer can set up and change without reading the README.

**Success looks like:** someone who has never used MouseForge plugs in a mouse, opens the app, is walked
to a working setup, remaps a side button by clicking it on a picture, and sets "switch to Gaming in any
Steam game" without typing a pattern.

## Goals

1. **Automation is pick, don't type.** The pattern box offers ready-made choices: presets with plain
   explanations (Any Steam game, Any Windows game, …), apps open right now, apps used recently, and
   installed apps — each with its name and icon.
2. **Changes just apply.** No Save button. Each change is applied and stored in the current profile,
   with an "Applied ✓ · Undo" toast.
3. **A clear profile switcher** labelled "Profile:", showing the profile in use.
4. **A cleaner device card**: nickname or short name, battery, profile. The mouse dropdown only when
   there's more than one mouse; technical ids move to the Device page.
5. **The mouse is the Buttons page**: a drawing of a mouse with each button labelled by what it does.
6. **Simple first, details on demand**: each page shows the settings most people want; the rest sit
   behind a remembered "More settings" section.
7. **One pointer speed control** on the Pointer page.
8. **A plain-words Device page** with technical details collapsed.
9. **A visual macro editor**: a list of steps, reorderable, alongside Record; the text form stays.
10. **A first-run walkthrough**: mouse → driver → remapping → starter profile.

## Non-goals

- No change to what the app can do: every setting that exists today stays reachable.
- No new toolkit. Not QML/Kirigami, not a web UI.
- No per-model mouse art in this pass (generic shapes only; per-model art can come later).
- Translations, tray popup and panel widgets stay on the roadmap, not here.

## Anti-goals (would be a failure even if it works)

- Power users lose speed: every setting must stay one click away ("More settings" is remembered open),
  and the text macro form and CLI are untouched.
- Auto-apply makes the mouse unusable mid-edit (e.g. a DPI slider sending 40 writes while dragging, or
  a bad remap with no way back). Undo must always work.
- A pretty picture that's wrong: a diagram that puts "Side button (back)" where the user's mouse has a
  DPI button is worse than the table.
- The automation picker suggests patterns that never match, so rules silently do nothing.

## Constraints

- PyQt6 widgets, the existing theme, sidebar and page structure (`mouseforge/gui/`).
- Must work on every supported desktop (KDE, GNOME, Cinnamon, Budgie, Hyprland, Sway, X11).
- The CLI, profile file format and remap service behaviour don't change, except for one optional
  display field on rules (below). Old profiles and `app_rules.json` load unchanged.
- The test suite (29 suites, plus the 15 run against the `.deb`/`.rpm`) keeps passing; new behaviour
  gets tests in the existing style (`tests/_common.py`, offscreen Qt).

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Reshape the existing PyQt6 widget app** page by page | Keeps everything working and tested; each part ships on its own. Limited to what Qt widgets look like (fine with the current theme). |
| B. Rewrite the UI in QML/Kirigami | Most "native modern" look on KDE, smooth animation. A rewrite of ~4,500 lines of GUI and its tests; looks foreign on GNOME; months, not weeks. |
| C. Theme-only refresh (colours, spacing, icons) | Cheapest, but fixes none of the friction listed above. |

**Picked: A** (my recommendation; the user approved the design built on it). It fixes the real friction,
ships in parts, and doesn't throw away working, tested code.

## Design

Built in the order below; each part is a releasable step.

### 1. Automation picker (`gui/automation.py`, `autoswitch.py`, new `apps.py`)

The pattern cell becomes an editable combo box. Typing still works (same `*`/`?` wildcards as today);
opening it shows a list in sections, each entry with icon, name and a grey one-line explanation:

```
 Suggestions
   🎮 Any Steam game          Every game started from Steam (windows named steam_app_<number>)
   🎮 Any Proton game         steam_app_* – also from Heroic or Lutris
   🍷 Any Windows program     *.exe – programs run with Wine
   🔤 Window title contains…  Matches words in the window title, e.g. a YouTube tab
 Open now
   🦊 Firefox                 firefox
   📁 Dolphin                 org.kde.dolphin
 Used recently
   🎮 Path of Exile 2         Steam game
 Installed apps
   🎨 Blender  …
```

- **Suggestions** set the rule's field as well as its pattern: "Any Steam game" sets field *Steam game*,
  pattern `*` (the existing app-id matcher, which also catches Proton games whose window class isn't
  `steam_app_…`); "Any Proton game" sets field *App*, pattern `steam_app_*` (also covers Proton games started
  outside Steam); "Any Windows program" sets field *App*, pattern `*.exe`; "Window title contains…" sets
  field *Window title*, pattern `**` with the cursor between the stars.
- **Open now**: installed apps whose program is currently running (read from `/proc`, matched against
  `.desktop` files' `Exec`), so it works on every desktop without new focus code.
- **Used recently**: the existing `recent_windows()` list (exact window classes; most reliable).
- **Installed apps**: `.desktop` files from the XDG data dirs (skipping `NoDisplay`/`Hidden`), pattern =
  `StartupWMClass` if set, else the desktop file id (e.g. `org.kde.dolphin`), lowercased.
- The rule row shows the app's **name and icon** rather than the raw pattern once chosen; the raw
  pattern shows on hover and when editing. Stored as an optional `"name"` on the rule (Steam rules
  already do this); `autoswitch.match_rule` ignores it.
- A one-line hint under the rules table: "`*` matches anything, `?` one character. Rules are checked top
  to bottom; the first match wins."
- **Mismatch guard:** a rule made from *Installed apps* that hasn't matched any window after the app was
  seen focused gets a warning under the rules: "Firefox was used, but its window is called `org.mozilla.firefox`
  — use that instead?" with a one-click fix. (Uses the recent-windows record.)
- The existing "Add from recent app…" and Steam menus are folded into this picker; "Add rule" adds a row
  with the picker open.

### 2. Changes apply by themselves (`gui/app.py`)

- Every change applies to the mouse and saves into the profile in use, **400 ms after the last change**
  (so dragging a slider sends one write, not dozens). Slider changes apply on release.
- A toast: "Applied ✓ — Undo". Undo restores the profile as it was before that change (one snapshot per
  applied batch, a stack of the last 20 kept for the session) and applies it.
- The Save button and "Unapplied changes" bar go. The `⋯` menu keeps: Save as new profile…, Rename,
  Duplicate, Delete, Import/Export, Library.
- Only the settings that changed are stored and sent, so a buttons-only profile stays that way. Undo is also
  Ctrl+Z and in the `⋯` menu, which gains "Send all settings again" for mice that can't report their settings.
- The mouse wheel only changes a control that has focus, so scrolling a page can't change the mouse.
- If applying fails (device unplugged, driver error), the toast turns red with the reason and the
  change stays in the profile, marked "not applied — will retry when the mouse is back".

### 3. Profile switcher and device card (`gui/app.py` sidebar)

- Top of each page: **Profile: [Gaming ▾]**. Choosing applies at once (as today). No ★.
- Sidebar card: nickname, else a short name (the model name with connection/edition suffixes trimmed,
  e.g. "Model D 2 PRO"), in large text on at most two lines; then the battery pill and profile pill.
  The pencil (rename) stays. The mouse dropdown shows only with two or more mice.
- With no profile in use the switcher says "Choose a profile". Two mice with the same short name show their
  full names in the dropdown.
- `258a:2036 · USB · Glorious driver` moves to the Device page's Technical details.

### 4. Buttons page as a mouse (`gui/buttons_view.py` new)

- A drawn mouse (generic shapes: a standard right-handed mouse; one with a thumb grid for MMO mice
  with 6+ side buttons; a trackball shape later). Each button the mouse reports gets a callout with
  its current action ("Default" in grey, remaps in bold).
- Click a callout, or press the button on the real mouse while the page is open, to open the existing
  action dialog. The pressed button flashes on the drawing.
- Buttons the drawing doesn't place (unknown or extra codes) are listed under "Other buttons" beside
  it, so nothing is hidden. A **List** toggle shows today's table for anyone who prefers it.
- Normal / While shift is held / In an app stay as tabs above the drawing. Chords stay as a list below.
- Left, right and the wheel only flash when pressed (they're used to operate the page); other buttons open
  their dialog. Buttons already remapped can't be recognised by pressing them while the service holds the
  mouse, so those are clicked instead. The thumb grid is drawn for known MMO mice, not by counting buttons.
- **Placement rule:** a callout appears on the drawing only for standard codes we're sure of (left,
  right, middle, wheel up/down/tilt, back, forward); everything else goes to "Other buttons".

### 5. Simple first, More settings (all pages)

- Each page shows its essentials; the rest go in a "More settings" section whose open/closed state is
  remembered per page. Essentials:
  - Performance: DPI stages, polling rate. (More: lift-off, debounce, angle snapping, …)
  - Pointer: Pointer speed, scroll speed. (More: acceleration profile, the multipliers, accessibility)
  - Device: battery, connection, driver status. (More/Technical: ids, event nodes, firmware)

- As built: the Advanced page is gone (its settings are Performance → More settings); a driver's own
  "performance" settings stay in view; Device keeps its Technical details box until part 7, with on-screen
  display and debug under More settings; Lighting, Buttons and Automation are unchanged.

### 6. One pointer speed (Pointer page)

- **Pointer speed** slider: on desktops MouseForge can configure, it sets the desktop's own speed; on
  others it sets MouseForge's sensitivity multiplier. A "How is this applied?" link explains which.
- Both underlying controls stay under More settings for people who want them separately.
- As built: the one in use isn't repeated there; a multiplier other than 1 is mentioned next to the slider.

### 7. Plain-words Device page

- "Connected by USB receiver · Battery 82% · Using the Glorious driver ✓" in sentences; problems as
  banners with a fix button (linking to Setup check).
- A collapsed **Technical details** section holds the ids, nodes and paths shown today.
- As built: one line per fact with ✓ or !, rather than one sentence; problems link to Setup check.

### 8. Visual macro editor (`gui/action_dialog.py`)

- Steps as a list: each row picks a kind (Click, Press keys, Hold/Release, Type text, Wait) and its
  value; drag to reorder; + / ✕ buttons. Record fills the list.
- "Edit as text" switches to today's text box; both edit the same macro (parsed/printed with the
  existing `remap/actions.py` syntax, so the stored format doesn't change).

- As built: Type text is stored as key presses for the user's keyboard layout (found with libxkbcommon).

### 9. First-run walkthrough (`gui/welcome.py` new)

- Shown on first launch (no settings yet) and from Setup check. Skippable; never shown again once
  finished or skipped.
- Steps: (1) your mouse — detected name, or "plug it in" with live detection; (2) driver — the
  `doctor` check for this mouse, with the install command for the user's distro and a Copy button
  (MouseForge never runs sudo); (3) remapping — turns on the user service (`systemctl --user enable
  --now`), with a plain explanation of what it does; (4) starter profile — pick from the library or
  "Start blank"; (5) done.
- As built: "no settings yet" also means no profiles, so nobody who already uses MouseForge sees it after
  updating. The starter profiles are the copies shipped with MouseForge, so nothing goes online.

## Decided by the user

- Approach A and the design in the chat message of 2026-12-14 (mouse-as-main-screen, auto-apply with
  Undo, simple-first pages, one speed control, walkthrough, cleaner device card, visual macro editor).
- Automation patterns chosen from a dropdown listing running apps, likely apps, and predefined ones
  for all games, with explanations (e.g. `steam_app_*`).

## Calls made by me (check these)

- Build order: automation picker first (asked for specifically, self-contained), then auto-apply, which
  the other parts build on.
- 400 ms debounce and a 20-step Undo stack.
- "Open now" from `/proc` + `.desktop` files rather than asking each desktop for its window list, so it
  works everywhere; recent windows remain the exact source.
- Generic mouse drawings only, and only standard buttons placed on them.
- Editing always targets the profile in use (no editing a profile other than the active one).

## Left to the builder

- Drawing technique for the mouse (QPainter paths vs bundled SVG); callout layout.
- Exact short-name trimming rules; icon lookup for `.desktop` entries (`QIcon.fromTheme` + paths).
- Which existing tests change (`test_gui` references the Save button and dirty state) and the new
  tests' shape.
- Updating README screenshots (`tools/screenshots.py`) at the end of each part.
