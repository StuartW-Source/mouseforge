# MouseForge

One app for every mouse setting on Linux, whatever mouse you have: DPI stages, polling rate,
lighting, debounce, pointer sensitivity and acceleration, scrolling, button remapping, battery,
and profiles that switch automatically per app. It identifies the mouse that's plugged in and
shows only the settings that mouse and your desktop support. When something isn't supported, it
tells you why and what to install.

Use it as a GUI (Qt), from the system tray, or as a CLI. Run `mouseforge doctor` (or **Setup check**
in the app) to see exactly what works on your machine.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/performance-dark.png">
    <img src="docs/screenshots/performance.png" alt="MouseForge: DPI stages with indicator colours and polling rate for a Glorious Model D 2 PRO" width="720">
  </picture>
</p>

## Screenshots

<p align="center"><img src="docs/demo.gif" alt="A tour of MouseForge: performance, pointer, buttons, per-app overrides, automation and lighting" width="760"></p>

| | |
|---|---|
| <img src="docs/screenshots/buttons.png" alt="A drawing of the mouse with what each button does" width="420"><br>**Buttons:** click a button on the drawing, or press it on your mouse, to remap it | <img src="docs/screenshots/automation.png" alt="Per-app profile rules" width="420"><br>**Automation:** switch profiles per app, window title or Steam game |
| <img src="docs/screenshots/automation-picker.png" alt="List of presets, open apps and installed apps to pick from" width="320"><br>**Pick an app:** presets for games, what's open now, or anything installed | |
| <img src="docs/screenshots/pointer.png" alt="Pointer speed, acceleration and scrolling" width="420"><br>**Pointer:** pointer and scroll speed; acceleration and more one click away | <img src="docs/screenshots/lighting.png" alt="Razer lighting controls" width="420"><br>**Lighting:** per-zone effects, colours and brightness (Razer via OpenRazer) |
| <img src="docs/screenshots/buttons-shift.png" alt="Shift layer mappings" width="420"><br>**Shift layer:** a second set of mappings while a button is held | <img src="docs/screenshots/remap-dialog.png" alt="Macro editor with a list of steps" width="420"><br>**Macros:** sequences, rapid-fire and toggles |
| <img src="docs/screenshots/tester.png" alt="Mouse tester measuring 4000 Hz" width="420"><br>**Mouse tester:** the real polling rate, DPI accuracy… | <img src="docs/screenshots/tester-clicks.png" alt="Click test flagging a double click" width="420"><br>**…and worn switches that double-click** |
| <img src="docs/screenshots/buttons-app.png" alt="Per-app button overrides for Firefox" width="420"><br>**In an app:** a few buttons do something else in one app | <img src="docs/screenshots/gesture-dialog.png" alt="Gesture editor with desktop shortcuts" width="420"><br>**Gestures:** hold a button and swipe |
| <img src="docs/screenshots/taphold-dialog.png" alt="Tap and hold actions on one button" width="420"><br>**Tap vs hold:** two actions on one button | <img src="docs/screenshots/chord-dialog.png" alt="Back and forward together set to play/pause" width="420"><br>**Chords:** two buttons together do something else |
| <img src="docs/screenshots/record-macro.png" alt="Macro recorder with recorded steps" width="420"><br>**Macro recorder:** do it once, get the steps | <img src="docs/screenshots/device.png" alt="How the mouse is connected, what works, and a seven-day battery graph" width="420"><br>**Device:** how your mouse is doing, with a week of battery history |
| <img src="docs/screenshots/setup-check.png" alt="Setup check listing what works" width="420"><br>**Setup check:** what works, and how to fix what doesn't | <img src="docs/screenshots/sens-calc.png" alt="Sensitivity calculator converting CS2 to Valorant" width="420"><br>**Sensitivity calculator:** eDPI, cm/360 and the same feel in another game |
| <img src="docs/screenshots/switch-health.png" alt="Click tests over time with the left switch wearing out" width="420"><br>**Switch health:** spot a switch starting to double-click | <img src="docs/screenshots/welcome.png" alt="Walkthrough step with starter profiles to pick from" width="420"><br>**First start:** a short walkthrough finds your mouse and sets things up |

## What works with which mouse

Every mouse gets **pointer settings**, **button remapping**, **profiles** and **per-app switching**,
whatever its brand, and whether it's wired, on a wireless receiver or Bluetooth (including Bluetooth LE),
a trackball, a vertical mouse or a laptop TrackPoint. That covers:
- **Every button the mouse sends to the computer**, including buttons 9-16 and up, which have no standard
  names, and MMO side-panel buttons that arrive as keyboard keys. **Detect a button…** (or
  `mouseforge debug buttons`) names whatever you press and says what it does; from there you can change
  it, which also adds it to the page.
- **Sensitivity and scroll multipliers** applied by MouseForge itself. They work on every desktop, even
  ones with no pointer settings of their own, and give per-mouse control where the desktop only has one
  global setting (GNOME).
- **Scroll by holding a button** (for trackballs and mice without a wheel) on KDE, Sway, Hyprland and X11.

On top of that, hardware settings stored on the mouse itself come from whichever driver claims it:

| Mouse | Hardware settings | Driver |
|---|---|---|
| Glorious Model D 2 PRO / O 2 PRO 4K/8K | DPI stages + colours, polling up to 8 kHz, debounce, motion sync, onboard slots, battery | built in (verified on a D 2 PRO) |
| Razer | DPI / DPI stages, polling rate (incl. HyperPolling where reported), logo / scroll wheel / backlight / side lighting and brightness, sleep timer, battery | [OpenRazer](https://openrazer.github.io/) (your user must be in the `openrazer` group) |
| Logitech (wired, Lightspeed/Unifying receivers and Bluetooth), ASUS ROG, Roccat, many SteelSeries, older Glorious (Model O/D/I), G.Skill, openinput | DPI stages, polling rate, debounce, angle snapping, LEDs, onboard profiles | libratbag (`ratbagd`, the engine behind Piper) |
| SteelSeries (Rival, Sensei, Aerox, Prime…) | DPI presets, polling rate, LED colours, light effects, battery | [rivalcfg](https://github.com/flozz/rivalcfg) |
| Logitech MX, M-series, Lift and other mice libratbag doesn't cover | DPI, report rate, SmartShift, wheel and thumb-wheel options | [Solaar](https://github.com/pwr-Solaar/Solaar) |
| Corsair | – (set in [ckb-next](https://github.com/ckb-next/ckb-next), which MouseForge points you to) | – |
| Anything else | – (tells you if the maker has a web/Windows configurator, or if it's set with buttons on the mouse) | – |

Battery also comes from the kernel for mice it reports on (Logitech, many Bluetooth mice). Mice behind a
wireless receiver and Bluetooth LE mice are detected as themselves, not as the receiver.

The controls are generated from what each driver reports, so a mouse only shows settings it has.
OpenRazer, libratbag and rivalcfg are optional: install the one for your mouse and MouseForge picks
it up. The app and `mouseforge doctor` tell you which one and give the install command for your distro.

**Testing status:** the Glorious driver, KDE Plasma and the remapper have been verified on real
hardware. The OpenRazer, rivalcfg, libratbag LED, Hyprland, Sway, X11 and Cinnamon/GNOME code paths are
tested against simulated devices and command output, checked against those projects' own sources
(libratbag 0.18, OpenRazer 3.12, rivalcfg), but not yet on real hardware. Reports are welcome.

MouseForge is Linux-only: it talks to the kernel's input, hidraw and D-Bus interfaces, which Windows
doesn't have. On Windows, use the mouse maker's own app.

## What works on which desktop

| Desktop | Pointer settings | Kept after logout | Per-app switching |
|---|---|---|---|
| KDE Plasma (Wayland/X11) | per mouse | yes | yes (KWin script) |
| GNOME, Budgie, Pantheon | all mice together (desktop limitation) | yes | X11 only (GNOME Wayland has no API for it) |
| Cinnamon | all mice together | yes | X11 only |
| Hyprland | per mouse | re-applied at login | yes |
| Sway / i3-compatible | per mouse | re-applied at login | yes |
| Any other X11 desktop (XFCE, MATE, i3, Openbox…) | per mouse (xinput) | re-applied at login | yes (needs `xprop`) |
| Anything else (niri, COSMIC, Wayfire, river, labwc, gamescope…) | sensitivity and scroll multipliers only | yes (in the profile) | no |

The sensitivity and scroll multipliers on the Pointer page work on every desktop in the table.

## How it works

| Layer | What it changes | How |
|---|---|---|
| **Hardware** | settings stored in the mouse | built-in Glorious driver, OpenRazer, libratbag or rivalcfg (first that claims the mouse) |
| **Pointer** | sensitivity, acceleration profile, natural scroll, left-handed, scroll speed, middle-click emulation | KWin D-Bus, gsettings, hyprctl, swaymsg or xinput |
| **Buttons** | remap any button or wheel direction to another button, a key or shortcut, scrolling, a command, a profile switch, a DPI stage change, a **macro**, **sniper** (slow pointer while held) or the **shift layer**, or disable it | `mouseforge-remap` service (evdev grab → uinput). Works with **any** mouse |

On top of that:
- **Sniper button:** hold it to slow the pointer (5–95%) for precise aiming. It works instantly on every
  desktop because the remap service scales the movement itself; the mouse's DPI isn't touched.
- **Macros and rapid-fire:** a list of steps (click, press keys, hold, type text, wait) you drag into order,
  or plain text, e.g.
  `ctrl+c, wait 50, click left, hold shift, a, release shift`. Each macro runs once per press, repeats while held (rapid-fire), or
  toggles on and off. Presets are included, and stopping a macro always releases any keys it holds.
  Or **record** one: press Record, do the keys and clicks once, and press Esc. Timing is kept
  (or dropped, or set to a fixed gap), shortcuts like Ctrl+C become one step, and the steps stay
  editable. `mouseforge record --map back` does the same from a terminal.
- **Game-aware profiles:** pick Steam games by name (or "any Steam game") for profile rules and
  per-app button overrides, instead of typing window classes. Native and Proton games are both
  recognised: Proton windows by their `steam_app_<id>` class, native ones by the app id Steam gives the
  game's process. The installed library is read from every Steam library drive (Flatpak Steam too).
- **Sharing and the profile library:** **Share…** gives a short code to paste anywhere; **Import** takes a
  code, an https link (GitHub and Gist pages work) or a file and shows what's inside first. Profiles that
  run programs are flagged, and those actions are left out unless you choose to keep them. The
  **Profile library** has ready-made setups (browser tabs, media control, FPS, KDE gestures, copy and
  paste); it updates from GitHub and works offline. Want yours in it? Open a pull request adding it to
  `mouseforge/library/`.
- **Nicknames:** call a mouse "Desk mouse" instead of its long device name (pencil next to the name in
  the sidebar, or `mouseforge nickname Desk mouse`). Shown in the app, tray and pop-ups.
- **Profile on connect:** pick a profile to load whenever a mouse is plugged in (and at login), on the
  Automation page or with `mouseforge rules connect Desktop`. A rule for the focused app still wins.
- **Switch health:** every click test (Test mouse → Click test, or `mouseforge clicks test`) is kept, and
  the **Switch health** tab, Setup check and `mouseforge clicks` warn when a switch that used to be fine
  starts to double-click, before it gets annoying.
- **Accessibility** (Pointer page, any desktop): **click lock** (hold the left button a moment and it stays
  held, so you can drag without holding; click again to let go), **dwell click** (clicks by itself when
  the pointer stops), and a **toggle precision mode** (set a button to Sniper with Toggle, or
  `mouseforge map BTN_SIDE precision:30`). Done by the remap service, so they work on every desktop.
- **Left/right-handed in one click:** a **Left-handed** toggle per mouse in the tray menu, or
  `mouseforge set click_lock=1000 dwell=800          # accessibility: click lock and dwell click (0 = off)
mouseforge clicks test                           # click test in the terminal, saved to the switch-health history
mouseforge hand toggle --notify` for a hotkey. It swaps the buttons right away, shows the on-screen
  display, and is saved in the active profile so it survives a reboot and works with remapped buttons.
- **Sensitivity calculator** (**Sensitivity calc** in the sidebar, or `mouseforge sens`): eDPI and cm per
  360° for your current DPI (including MouseForge's own multiplier), the same feel in another game, and
  the sensitivity for a turn distance you choose. Covers CS2, Apex, Valorant, Overwatch 2, Call of Duty
  and more, plus a custom yaw for anything else.
- **Chords:** press two buttons together for a separate action (e.g. back + forward = play/pause).
  Each button still does its own job when pressed alone; chord buttons wait a short window (60 ms by
  default, adjustable) for their partner, and buttons in no chord are never delayed.
- **Shift layer:** set one button to "Shift layer (hold)" and every other button and wheel direction
  gets a second mapping while it's held (e.g. wheel = volume normally, track skip with shift).
- **Mouse tester** (**Test mouse** in the app): measures the real polling rate from kernel timestamps and
  compares it with the setting, checks DPI against a distance you move, and flags worn switches that
  double-click.
- **Polling-rate debug readout:** turn on **Device → Debug** to see the live Hz at the bottom of the
  window, next to the rate the mouse is set to (✓ / ✗), with a line in the activity log whenever it
  changes. From a terminal, `mouseforge debug hz` does the same. The comparison knows the wireless limit:
  a receiver set to 8000 Hz should deliver 4000 Hz.
- **Share profiles:** export a profile to a file, import a friend's, or duplicate one as a starting point.
- **Battery indicator:** wireless mice show their level on the tray icon (green/amber/red gauge, ⚡ when
  charging), in the tray tooltip and menu, and next to the device name. You get a notification at the
  low (20%) and critical (10%) levels; thresholds and polling interval are on the Device page.
- **Automatic profile per app:** rules on the **Automation** tab (or `mouseforge rules`) pick a profile
  by app (window class) or window title, with `*` wildcards. Title rules also react when the focused
  window's title changes (e.g. switching browser tabs). When you leave a matched app, including closing
  it to an empty desktop, it goes back to the profile you had before, unless you changed profile by hand
  in the meantime; or choose a fixed fallback profile. A window must keep focus for 0.3 s before a
  switch, and only settings that differ between the two profiles are sent to the mouse.

A **profile** stores all three layers. Profiles are kept per mouse model in
`~/.config/mouseforge/profiles/<vid>-<pid>/`.

## Install

### Arch Linux and derivatives (AUR)

```bash
yay -S mouseforge        # latest release
yay -S mouseforge-git    # or: latest development version
```

Then, as your normal user:

```bash
systemctl --user enable --now mouseforge-remap.service   # button remaps and per-app profiles
mouseforge autostart on                                  # optional: tray icon at login
```

Unplug and replug your mouse (or its receiver) once so the new device permissions apply. If
`id -nG` doesn't list `input`, add yourself with `sudo usermod -aG input $USER` and log out and back in.

### Ubuntu, Debian, Linux Mint, Pop!_OS (.deb)
For Ubuntu 24.04 or newer, Debian 13 or newer, and distributions based on them. Download
`mouseforge_<version>_all.deb` from the [latest release](https://github.com/StuartW-Source/mouseforge/releases/latest), then:
```bash
sudo apt install ./mouseforge_*_all.deb
```
### Fedora (.rpm)
Download `mouseforge-<version>.noarch.rpm` from the [latest release](https://github.com/StuartW-Source/mouseforge/releases/latest), then:
```bash
sudo dnf install ./mouseforge-*.noarch.rpm
```
### After installing a .deb or .rpm
As your normal user:
```bash
systemctl --user enable --now mouseforge-remap.service   # button remaps and per-app profiles
mouseforge autostart on                                  # optional: tray icon at login
```
Unplug and replug your mouse (or its receiver) once so the new device permissions apply, and run
**Setup check** (or `mouseforge doctor`) to see what works on your machine. The first time you open MouseForge, a
short walkthrough does this with you: your mouse, its driver, button remapping and a starter profile. It shows
commands that need `sudo` for you to copy and never runs them; open it again any time from **Setup check**.

### From source (any distribution)

Needs Python 3.10+, PyQt6 (with Qt's SVG module), python-evdev and PyGObject.

```bash
git clone https://github.com/StuartW-Source/mouseforge.git
cd mouseforge
./install.sh               # add --no-autostart to skip the tray icon at login
```

`install.sh`:
- puts a `mouseforge` launcher in `~/.local/bin`
- adds the menu entry and icon, and optionally the tray icon at login
- enables the `mouseforge-remap` systemd user service
- installs a udev rule with **sudo**, so your user can talk to supported mice and `/dev/uinput`

Remove it with `./uninstall.sh` (add `--purge` to delete profiles and settings too).

### Optional drivers

Install the one for your mouse; MouseForge picks it up automatically, and **Setup check** tells you
which one you need:
- **libratbag** (`ratbagd`): Logitech, ASUS ROG, Roccat, many SteelSeries, older Glorious mice
- **OpenRazer**: Razer mice. OpenRazer only talks to users in its group (`openrazer` on Arch and most
  distributions, `plugdev` on older Debian/Ubuntu packages), so after installing it:

  ```bash
  sudo gpasswd -a $USER openrazer
  systemctl --user enable --now openrazer-daemon
  ```

  then **log out and back in**: group changes only apply to new login sessions. Until then MouseForge
  shows a warning on Razer mice, and **Setup check** says whether you still need to join the group or
  just log in again.
- **rivalcfg**: SteelSeries mice
- **Solaar**: Logitech mice libratbag doesn't support (MX Master/Anywhere/Vertical, M-series, Lift…)
- **ckb-next**: Corsair mice. It's a separate app: configure the hardware there; pointer settings,
  remapping and profiles work in MouseForge as usual.

## GUI

Run `mouseforge` (or open **MouseForge** from the menu). The window follows your desktop's light or dark
theme and accent colour.

- **Sidebar:** the connected mouse (with its battery and active profile; the pencil gives it a nickname), the pages, and **Test mouse**,
  **Setup check** and **Activity** (the log) at the bottom.
- **Pages:** only the ones your mouse supports appear. Each shows the settings most people want; **More settings** holds
  the rest, and stays open on the pages where you leave it open.
  - **Performance**: DPI stages (add or remove stages, pick the active one, set colours) and polling rate. More settings: debounce,
    motion sync, onboard slot
  - **Lighting**: effects, colours and brightness
  - **Pointer**: pointer and scroll speed, set in the desktop where it can be and by MouseForge elsewhere (**How is this
    applied?** says which). More settings: acceleration profile, multipliers that work on any desktop,
    click lock and dwell click
  - **Buttons**: a drawing of your mouse: click a button, or press it on the real mouse, to change what it does (**List** shows a table instead). Any input can be changed (keys, macros, sniper, gestures, tap vs hold…); **Normal** / **While shift is held** for the shift layer; **In an app**
    to make a few buttons do something else in one app (e.g. back = close tab in Firefox) without
    switching profile
  - **Automation**: per-app profile rules; pick presets (any Steam game), open or installed apps, and games from a list
  - **Device**: how the mouse is connected, its battery and what works, in plain words; a 7-day battery graph with
    the estimated time left and battery alerts. More settings: on-screen display (a popup when a mouse button changes
    DPI, profile, sniper or shift layer) and debug readout. **Technical details** holds ids, device paths and firmware
- **Profile:** the **Profile:** dropdown at the top right shows the one in use and applies a profile when you pick it, and **⋯** holds
  Save as new, Duplicate, Rename, Export, Import and Delete.
- **Changes apply by themselves** and are saved in the profile in use. **Undo** on the message that appears,
  or **Ctrl+Z**, takes back the last change (up to 20). If the mouse is asleep or unplugged, the change is
  kept and sent when it's back.

**Tray icon**:
- left-click shows or hides the window
- middle-click switches to the next profile
- right-click lists every profile

Closing the window leaves the app in the tray.

## CLI

```bash
mouseforge list                                  # detected mice and their backends
mouseforge info                                  # every setting, its range and current value
mouseforge set dpi=800,1600,3200 stage=2 poll=1000
mouseforge set dpi=800:#ff0000,1600:#00ff00      # stage colours
mouseforge set sensitivity=-0.2 accel=flat       # pointer speed is -1..1
mouseforge set debounce=6 motion_sync=on --save  # --save also stores it in the active profile
mouseforge map back keys:ctrl+c                  # side button -> Ctrl+C
mouseforge map forward dpi:next                  # side button cycles hardware DPI
mouseforge map wheel_left profile:next
mouseforge map BTN_EXTRA command:'spectacle -r'
mouseforge map back sniper:30                    # slow the pointer to 30% while held
mouseforge map forward layer                     # forward = shift button...
mouseforge map wheel_up keys:next --shift        # ...so wheel up skips tracks while it's held
mouseforge map left 'macro-repeat:click left, wait 40' --shift   # rapid-fire while shift is held
mouseforge map middle "macro:ctrl+c, wait 80, ctrl+v"
mouseforge chord add back forward keys:playpause   # both together = play/pause
mouseforge chord list
mouseforge record                       # do it once, press Esc: prints the macro
mouseforge record --map back --mode repeat --timing 40   # record straight onto a button
mouseforge map back default                      # undo a remap
mouseforge map back "taphold:tap=keys:alt+left; hold=layer"   # tap = back, hold = shift layer
mouseforge map forward gesture:kde                # hold + swipe: overview, desktop, switch desktops
mouseforge map back "gesture:up=keys:volumeup; down=keys:volumedown; tap=default"
mouseforge map back keys:ctrl+w --app firefox     # only in Firefox (default = not remapped there, inherit = undo)
mouseforge map forward keys:space --title '*YouTube*'
mouseforge map BTN_0x118 keys:f13                # button 9 (find names with: mouseforge debug buttons)
mouseforge map KEY_1 keys:ctrl+1                 # an MMO side button that sends "1"
mouseforge set multiplier=1.5 scroll_multiplier=2   # applied by MouseForge, works on any desktop
mouseforge profile save Gaming
mouseforge profile apply Desktop
mouseforge profile next --notify                 # bind this to a global shortcut
mouseforge profile list | show | rename | delete
mouseforge profile export Gaming ~/gaming.mouseforge.json
mouseforge profile import ~/friends.mouseforge.json "Friend's setup"
mouseforge profile share Gaming                  # prints a share code to paste in a chat
mouseforge profile import 'mouseforge:1:…'       # a share code, an https link or a file
mouseforge profile library                       # ready-made profiles; `profile library 2` installs one
mouseforge hand toggle --notify                  # swap left/right buttons (bind it to a hotkey)
mouseforge sens cs2 1.2 --to valorant            # same feel in Valorant, at your current DPI
mouseforge sens apex --cm 35                     # sensitivity for 35 cm per full turn
mouseforge profile duplicate Gaming "Gaming (low DPI)"
mouseforge -d razer info                         # choose a mouse by index, vid:pid or part of its name
mouseforge battery                               # battery level of wireless mice
mouseforge rules add --steam any Gaming          # every Steam game -> Gaming (also turns rules on)
mouseforge rules add --steam 'rocket league' RL  # one game, by name or app id (`rules games` lists them)
mouseforge map back disabled --steam silksong    # a button override in just that game
mouseforge rules add '*Blender*' Precision --title
mouseforge rules default previous                # leaving a matched app restores the profile you had (default)
mouseforge rules default Desktop                 # ...or always use one fallback profile (or: keep)
mouseforge rules list | on | off | remove N
mouseforge restore                               # re-send each mouse's active profile (e.g. after using it on another PC)
mouseforge doctor                                # check permissions, services and drivers, with fixes
mouseforge debug hz                              # live polling rate vs the setting (Ctrl+C to stop)
mouseforge debug hz --seconds 10 --log hz.txt    # timed run, readings appended to a file
mouseforge battery --history                     # level, time left, and the last week day by day
mouseforge debug buttons                         # press buttons to see what each one sends
mouseforge osd test                              # show the on-screen display (osd off, osd sniper on…)
```

Finding an app's class: switch to it, then open **Automation → Add rule → Used recently**, or run
`mouseforge rules list`, which prints recently focused apps.

**Quick switching from the keyboard:** in KDE, open System Settings → Shortcuts → Add Command,
and enter `mouseforge profile next --notify`. You can also map a spare mouse button to `profile:next`.

## Glorious Model D 2 PRO 4K/8K notes

- libratbag/Piper has no support for this model. The `.device` file that was already in
  `/usr/share/libratbag/` matches USB ID `258a:201c`, while your receiver is `258a:2036`, and the
  protocol isn't the Sinowealth one anyway. MouseForge has its own driver for it.
- The protocol comes from the community's reverse engineering
  ([OpenMouse-Project/mouse-protocol](https://github.com/OpenMouse-Project/mouse-protocol) PRs #181 and #198).
  It was derived from captures of the Model O 2 PRO and from Glorious CORE's source. It has been
  **confirmed on a D 2 PRO 4K/8K through the receiver** (firmware 1.0.15.0): firmware and battery
  reads, DPI stages, stage colours and active stage all work. Motion Sync is still unconfirmed and
  marked experimental. If something doesn't take effect, `mouseforge info` shows the firmware query
  reply, which helps with debugging.
- The mouse **can't report its current settings**; Glorious CORE can't either. MouseForge shows the
  last values it wrote, stored in `~/.local/state/mouseforge/hardware/`. Until you apply something
  once, the values shown are the factory defaults (400/800/1600/3200, 1000 Hz).
- Over the 2.4 GHz receiver, polling tops out at 4000 Hz. Selecting 8000 Hz sets 8 kHz wired and 4 kHz wireless.
- Settings are saved on the mouse (3 onboard slots), so they persist on other PCs too.
- The DPI button is handled inside the mouse, so it can't be remapped in software.

## Resource use

- **Idle:** the service sleeps until something happens (input, a config change, a mouse plugged in or out,
  a focus change). It uses no CPU while idle, and a mouse whose active profile has no button remaps isn't
  touched at all.
- **With button remaps active**, every movement report passes through the service: about 1.7% of one CPU
  core while an 8 kHz mouse moves continuously (about 0.2% at 1 kHz), and nothing when it's still. Nearly all
  of that is the kernel waking the service once per report, which any remapper pays. Reports aren't batched,
  because batching would add input lag.
- **Profile changes** take effect in under 0.1 s.

## Notes and limits

- When a profile remaps buttons, the daemon grabs the mouse and re-emits its events through a
  virtual device called `MouseForge: <name>`. Pointer settings are copied onto that device
  automatically. If no button is remapped, the mouse isn't touched at all. At 8 kHz the
  daemon uses a little CPU; at 1 kHz it's negligible.
- Remapping needs your user in the `input` group (you already are) and write access to `/dev/uinput`
  (handled by the udev rule).
- On GNOME, pointer settings apply to all mice; this is a GNOME limitation.
- Daemon logs: `journalctl --user -u mouseforge-remap -f`.

## Layout

```
mouseforge/
  cli.py                command-line interface
  devices.py            auto-detection (groups evdev + hidraw nodes per physical mouse)
  profiles.py           profile storage, sharing, active profile, cycling
  autoswitch.py         per-app rules and the KWin focus script
  focus.py              focused-window watchers (KDE, Hyprland, Sway, X11)
  conflicts.py          detecting other remappers that hold the mouse
  hzmeter.py            live polling-rate measurement
  buttonprobe.py        "detect a button": what a physical button sends
  motion.py             sensitivity / scroll multipliers applied by the remap service
  appbuttons.py         per-app button overrides inside a profile
  steam.py              Steam library reader and which-game-is-this-window
  chords.py             two-button chords stored in a profile
  sharing.py            share codes, link import, command review, the profile library
  library/              ready-made profiles (index.json lists them)
  sens.py               eDPI, cm/360 and sensitivity conversion between games
  handedness.py         the left/right-handed toggle
  switch_health.py      click-test history and double-click warnings
  nicknames.py          short names for mice
  battery_history.py    battery samples (recorded every 5 min by the service) and the time-left estimate
  osd.py                on-screen display (Plasma OSD, or a replacing notification elsewhere)
  doctor.py             setup check
  vendors.py            which driver each brand needs
  watch.py              inotify, so the service sleeps until something changes
  autostart.py, paths.py, settings.py
  backends/             hardware: glorious_core2, openrazer, ratbag, rivalcfg, solaar (+ hidraw ioctls)
                        pointer: desktop.py (KDE, GNOME family, Hyprland, Sway, X11)
  remap/                actions.py (action types, macro syntax), recorder.py (macro recorder), daemon.py (evdev → uinput service)
  gui/                  window, theme, sidebar, dialogs, tester, tray, battery
data/                   systemd user unit, udev rule, desktop entry, AppStream metadata
packaging/aur/          PKGBUILDs for mouseforge and mouseforge-git
packaging/debian/       Debian/Ubuntu packaging (copied to debian/ when building)
packaging/fedora/       Fedora RPM spec; .copr/Makefile builds it on Fedora COPR
.github/workflows/packages.yml   builds, install-tests and attaches the .deb and .rpm to releases
tests/                  test suites (run_all.sh) and fakes
tools/                  screenshot generator, fake OpenRazer daemon
```

## Development

Screenshots are generated from demo data (simulated mice, demo profiles), so they never contain
anyone's real setup:

```bash
python3 tools/screenshots.py      # writes docs/screenshots/*.png
```

`tools/fake_openrazer.py` is a minimal stand-in for the OpenRazer daemon, for working on the Razer
backend without Razer hardware.

Tests are plain Python scripts that use throwaway config folders and virtual input devices, so they
never touch your setup:

```bash
tests/run_all.sh            # every suite
tests/run_all.sh --bench    # plus the remap service's CPU use at 8 kHz
```

They need your user in the `input` group, a writable `/dev/uinput` (both set up by `install.sh`) and a
desktop session (D-Bus).

## Roadmap

See [ROADMAP.md](ROADMAP.md) for what's planned next.

## Licence

MouseForge is free software under the GNU General Public License v3.0 or later; see [LICENSE](LICENSE).
The Glorious CORE 2 protocol details come from the community reverse-engineering work in
[OpenMouse-Project/mouse-protocol](https://github.com/OpenMouse-Project/mouse-protocol).
