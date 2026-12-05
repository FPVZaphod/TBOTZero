#!/usr/bin/env bash
# APPLaunch entry point; runs as the launcher user (pi). Log: /tmp/tbotzero.log
APP_DIR="${TBOTZERO_APP:-/usr/share/APPLaunch/apps/tbotzero}"
cd "$APP_DIR" || exit 1
export SDL_VIDEODRIVER=dummy PYTHONUNBUFFERED=1
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"   # PipeWire (the speaker)
exec python3 -m tbotzero >>/tmp/tbotzero.log 2>&1
