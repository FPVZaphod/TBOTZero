#!/usr/bin/env bash
# Development install ON THE DEVICE, as root (./deploy.sh install). Expects the code in /usr/share/APPLaunch/apps/tbotzero.
# Installs missing packages and group memberships (a stock CardputerZero lacks none), creates the launcher entry and
# restarts the launcher so that it shows up. Remove again with:  ./deploy.sh uninstall
set -euo pipefail
APP_DIR=/usr/share/APPLaunch/apps/tbotzero
APP_USER="${TBOT_USER:-pi}"
[ -d "$APP_DIR" ] || { echo "$APP_DIR is missing - run ./deploy.sh push first"; exit 1; }
need=()
for p in python3-pygame python3-numpy pulseaudio-utils; do dpkg -s "$p" >/dev/null 2>&1 || need+=("$p"); done
if [ ${#need[@]} -gt 0 ]; then apt-get update -qq; apt-get install -y "${need[@]}"; fi
for g in audio video input; do                       # framebuffer, keyboard, sound
  id -nG "$APP_USER" | grep -qw "$g" || usermod -aG "$g" "$APP_USER"
done
install -D -m 0755 "$APP_DIR/launcher/run-tbotzero.sh" /usr/share/APPLaunch/bin/tbotzero
install -D -m 0644 "$APP_DIR/launcher/tbotzero.png" /usr/share/APPLaunch/share/images/tbotzero.png
install -D -m 0644 "$APP_DIR/launcher/tbotzero.desktop" /usr/share/APPLaunch/applications/tbotzero.desktop
runuser -u "$APP_USER" -- env XDG_RUNTIME_DIR="/run/user/$(id -u "$APP_USER")" systemctl --user restart APPLaunch.service \
  || echo "restart the launcher by hand (or reboot)"
echo "Done: TBOT Zero is in the launcher menu."
