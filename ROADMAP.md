# MouseForge roadmap

Planned work, grouped by theme. Ticked items have shipped. Suggestions and reports are welcome in the
[issue tracker](https://github.com/StuartW-Source/mouseforge/issues).

## Next up

- [x] **On-screen display** for DPI stage, profile, sniper and shift-layer changes made from a mouse button
- [x] **Per-app button overrides**: remap a few buttons per app without switching the whole profile
- [x] **Gestures**: hold a button and swipe up/down/left/right to trigger actions
- [x] **Tap vs hold** on the same button (e.g. tap = back, hold = shift layer)
- [x] **Fresh screenshots and a short demo GIF** for the README and AUR page

## Use case

- [x] Battery history graph and estimated time remaining (low-battery alerts already exist)
- [x] Game-aware profiles: pick Steam/Proton games by name instead of typing a window class
- [x] Shareable profile library: one-click import from a link or file, filtered by mouse
- [x] eDPI calculator and sensitivity conversion between games
- [x] Left/right-handed quick toggle in the tray
- [x] Accessibility: click lock, dwell click, and a toggle (not only hold) precision mode
- [x] Click-test history and switch-health tracking, warning when a switch starts to double-click

## Functionality

- [x] Chorded buttons (e.g. left + right together = a separate action)
- [x] Macro recorder that captures keystrokes, clicks and timing
- [ ] Lighting sync across all supported devices, optionally following the desktop accent colour
- [ ] Onboard profile slots shown and named in the GUI where the driver supports it
- [ ] Firmware version check against known latest versions, linking to the maker's update tool
- [ ] Corsair hardware settings through the ckb-next daemon (needs a tester with a Corsair mouse)
- [ ] D-Bus API so other tools (shortcuts, Stream Deck, scripts) can switch profiles and DPI

## Looks

- [x] Automation rules picked from a list: game presets, open, recent and installed apps
- [x] Changes apply and save by themselves, with Undo
- [x] Clearer profile switcher and a tidier mouse card with short names
- [x] Interactive mouse diagram on the Buttons page (generic shapes)
- [x] Simple first: less-used settings under a remembered "More settings" on each page
- [x] One pointer speed and one scroll speed on every desktop; a Device page in plain words
- [x] Visual macro editor: steps in a list, dragged into order, with the text form one click away
- [x] First-run walkthrough: finds the mouse, shows how to install its driver, starts the service, starter profile
- [ ] Per-model mouse art for the diagram
- [ ] Live DPI stage colours shown as the mouse's actual LED colours
- [ ] Plasma widget / GNOME extension for battery and active profile in the panel
- [ ] Translations (Qt translation files)
- [ ] Compact mode for small screens and a tray popup

## Performance

- [ ] Probe hardware drivers in the background so the window opens instantly (Solaar is slow to query)
- [ ] Cache D-Bus capabilities per device between window opens
- [ ] Lazy-load the tester and dialogs to cut GUI start-up time
- [ ] Native fast path for the remap service (C helper or io_uring batching), if 8 kHz CPU use needs it
- [ ] Rust/C rewrite of only the remap service, if the native fast path isn't enough

## Shipped

- [x] 1.4.0: share codes, link import and the profile library; sensitivity calculator; left/right-handed toggle;
      click lock, dwell click and precision toggle; switch-health history; mouse nicknames; a profile on connect
- [x] 1.3.0: battery history and time left, macro recorder, game-aware profiles, chorded buttons
- [x] 1.2.0: on-screen display (incl. the mouse's own DPI button), per-app button overrides, gestures, tap vs hold
- [x] 1.1.0: any button on any mouse (buttons 9+, MMO keyboard-interface buttons, Detect a button),
      sensitivity/scroll multipliers on any desktop, scroll by holding a button, Solaar backend, Corsair
      and unknown-maker advice, current SteelSeries DPI, Bluetooth LE mice, remap twin on Hyprland/Sway/X11
- [x] 1.0.2: Logitech wireless receivers, libratbag DPI writes
- [x] 1.0.1: OpenRazer group-membership warning
- [x] 1.0.0: first release
