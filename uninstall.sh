#!/usr/bin/env bash
# Removes what install.sh added. Profiles in ~/.config/mouseforge are kept unless you pass --purge.
set -uo pipefail
systemctl --user disable --now mouseforge-remap.service 2>/dev/null
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/mouseforge-remap.service"
systemctl --user daemon-reload
rm -f "$HOME/.local/bin/mouseforge" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/applications/mouseforge.desktop" \
      "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/mouseforge-tray.desktop" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/mouseforge.svg"
if [ -f /etc/udev/rules.d/70-mouseforge.rules ]; then
  sudo rm -f /etc/udev/rules.d/70-mouseforge.rules && sudo udevadm control --reload-rules
fi
if [ "${1:-}" = "--purge" ]; then
  rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/mouseforge" "${XDG_STATE_HOME:-$HOME/.local/state}/mouseforge" \
         "${XDG_CACHE_HOME:-$HOME/.cache}/mouseforge"
fi
echo "MouseForge removed."
