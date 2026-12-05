#!/usr/bin/env bash
# Mac -> CardputerZero. Target: TBOT_HOST (default root@cardputerzero.local), launcher user TBOT_USER (default pi).
#   ./deploy.sh check       read-only hardware check (audio, memory, disk, input, python packages)
#   ./deploy.sh keys        show the key codes of the device keyboard (Ctrl+C ends)
#   ./deploy.sh push        copy code and music (assets/, about 160 MB) to the device
#   ./deploy.sh install     push, install packages and the launcher entry (changes the device)
#   ./deploy.sh run         start the app on the LCD as the launcher user, without the launcher
#   ./deploy.sh package     build the store package dist/tbotzero_<version>_arm64.deb
#   ./deploy.sh deb         build it and install it on the device with apt (replaces a development install)
#   ./deploy.sh stop | logs | shot (screenshot -> screens/) | lcd (real framebuffer -> screens/) | uninstall | ssh <cmd>
set -euo pipefail
cd "$(dirname "$0")"
HOST="${TBOT_HOST:-root@cardputerzero.local}"
APP_USER="${TBOT_USER:-pi}"
DIR=/usr/share/APPLaunch/apps/tbotzero
SSH=(ssh -o ConnectTimeout=6 "$HOST")

push() {
  [ -f assets/stems/dr_00.wav ] || { echo "assets/ missing: .venv/bin/python scripts/make_assets.py"; exit 1; }
  need=$(du -sm assets | cut -f1)
  free=$("${SSH[@]}" "df -Pm /usr/share | awk 'NR==2 {print \$4}'")
  have=$("${SSH[@]}" "du -sm $DIR 2>/dev/null | cut -f1" || true)
  if [ $((free + ${have:-0})) -lt $((need + 100)) ]; then echo "Not enough space on the device: ${free} MB free, ${need} MB needed"; exit 1; fi
  "${SSH[@]}" "mkdir -p $DIR"
  rsync -rltz --delete --exclude '.venv' --exclude '.git' --exclude '__pycache__' --exclude 'screens' --exclude '.DS_Store' \
    --exclude 'tests' ./ "$HOST:$DIR/"
  "${SSH[@]}" "chown -R root:root $DIR && chmod -R a+rX $DIR"
}
stop_app() { "${SSH[@]}" "pkill -f '[p]ython3 -m tbotzero' || true"; }

case "${1:-help}" in
  check)   "${SSH[@]}" 'bash -s' < scripts/check_device.sh ;;
  keys)    "${SSH[@]}" "mkdir -p /tmp/tbot-keys/tbotzero"
           scp -q tbotzero/__init__.py tbotzero/device.py "$HOST:/tmp/tbot-keys/tbotzero/"; scp -q scripts/keytest.py "$HOST:/tmp/tbot-keys/"
           ssh -t "$HOST" "python3 /tmp/tbot-keys/keytest.py /tmp/tbot-keys" ;;
  push)    push ;;
  package) python3 scripts/build_deb.py ;;
  deb)     out=$(python3 scripts/build_deb.py | awk '{print $1}')
           scp -q "$out" "$HOST:/var/tmp/tbotzero.deb"          # not /tmp: that is a tmpfs in the small RAM
           "${SSH[@]}" 'apt-get install -y --reinstall --allow-downgrades /var/tmp/tbotzero.deb; rm -f /var/tmp/tbotzero.deb' ;;
  install) push; "${SSH[@]}" "TBOT_USER=$APP_USER bash $DIR/scripts/install.sh" ;;
  run)     stop_app; sleep 1
           "${SSH[@]}" "runuser -u $APP_USER -- env HOME=/home/$APP_USER setsid nohup $DIR/launcher/run-tbotzero.sh >/dev/null 2>&1 < /dev/null &"
           sleep 3; "${SSH[@]}" 'tail -n 20 /tmp/tbotzero.log' ;;
  stop)    stop_app ;;
  logs)    "${SSH[@]}" 'tail -n 80 /tmp/tbotzero.log' ;;
  shot)    mkdir -p screens; "${SSH[@]}" "pkill -USR1 -f '[p]ython3 -m tbotzero'"; sleep 1; scp -q "$HOST:/tmp/tbotzero-screen.png" screens/latest.png; echo screens/latest.png ;;
  lcd)     mkdir -p screens; "${SSH[@]}" 'cat /dev/fb0' | .venv/bin/python -c '
import sys, numpy as np, pygame
raw = np.frombuffer(sys.stdin.buffer.read()[:320*170*2], dtype="<u2").reshape(170, 320)
rgb = np.dstack([(raw >> 11) * 255 // 31, ((raw >> 5) & 63) * 255 // 63, (raw & 31) * 255 // 31]).astype(np.uint8)
pygame.image.save(pygame.surfarray.make_surface(rgb.swapaxes(0, 1)), "screens/lcd.png")'; echo screens/lcd.png ;;
  uninstall) stop_app
           "${SSH[@]}" "rm -rf $DIR /usr/share/APPLaunch/bin/tbotzero /usr/share/APPLaunch/share/images/tbotzero.png /usr/share/APPLaunch/applications/tbotzero.desktop"
           echo "removed (saved songs stay in ~/.config/tbotzero; restart the launcher to drop the menu entry)" ;;
  ssh)     shift; "${SSH[@]}" "$@" ;;
  *)       sed -n '2,10p' "$0" ;;
esac
