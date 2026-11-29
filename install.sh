#!/usr/bin/env bash
# MouseForge installer from a source checkout (per-user, plus one udev rule that needs sudo).
# On Arch-based systems prefer the AUR package instead: yay -S mouseforge
#   ./install.sh                 install everything
#   ./install.sh --no-autostart  don't start the tray icon at login
#   ./install.sh --no-udev       skip the udev rule (no sudo)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
autostart=1 udev=1
for a in "$@"; do
  case "$a" in
    --no-autostart) autostart=0 ;;
    --no-udev) udev=0 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "unknown option $a"; exit 1 ;;
  esac
done

echo "==> Checking dependencies"
missing=()
python3 -c 'import PyQt6.QtWidgets' 2>/dev/null || missing+=(python-pyqt6)
python3 -c 'import evdev' 2>/dev/null || missing+=(python-evdev)
python3 -c 'import gi; from gi.repository import Gio' 2>/dev/null || missing+=(python-gobject)
if ((${#missing[@]})); then
  echo "Missing: ${missing[*]}"
  echo "Install them (Arch/CachyOS):  sudo pacman -S ${missing[*]}"
  exit 1
fi

echo "==> Installing launcher to $BIN/mouseforge"
mkdir -p "$BIN"
cat > "$BIN/mouseforge" <<EOF
#!/bin/sh
export PYTHONPATH="$HERE\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m mouseforge "\$@"
EOF
chmod +x "$BIN/mouseforge"

echo "==> Desktop entry and icon"
mkdir -p "$APPS" "$ICONS"
sed "s|^Exec=mouseforge|Exec=$BIN/mouseforge|" "$HERE/data/mouseforge.desktop" > "$APPS/mouseforge.desktop"
install -m 0644 "$HERE/mouseforge/gui/mouseforge.svg" "$ICONS/mouseforge.svg"

if ((autostart)); then
  echo "==> Tray icon at login"
  "$BIN/mouseforge" autostart on
fi

echo "==> Remap daemon (systemd user service)"
mkdir -p "$UNITS"
sed "s|^ExecStart=/usr/bin/mouseforge|ExecStart=$BIN/mouseforge|" "$HERE/data/mouseforge-remap.service" \
  > "$UNITS/mouseforge-remap.service"
systemctl --user daemon-reload
systemctl --user enable --now mouseforge-remap.service || echo "   (could not start it now; it will start at next login)"

if ((udev)); then
  echo "==> udev rule (needs sudo): /etc/udev/rules.d/70-mouseforge.rules"
  sudo install -m 0644 "$HERE/data/70-mouseforge.rules" /etc/udev/rules.d/70-mouseforge.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger --subsystem-match=hidraw
  sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput
fi

if ! id -nG | grep -qw input; then
  echo
  echo "NOTE: you're not in the 'input' group, so button remapping can't read the mouse."
  echo "      Run:  sudo usermod -aG input $USER   and log out/in."
fi

case ":$PATH:" in *":$BIN:"*) ;; *) echo "NOTE: add $BIN to your PATH to use 'mouseforge' from a terminal." ;; esac
echo
echo "==> Setup check"
"$BIN/mouseforge" doctor || true
echo
echo "Done. Launch 'MouseForge' from the app menu or run: mouseforge"
