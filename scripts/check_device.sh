#!/usr/bin/env bash
# Read-only hardware check, run ON the device (./deploy.sh check). Changes nothing.
echo "== system";      uname -a; . /etc/os-release 2>/dev/null && echo "$PRETTY_NAME"
echo "== cpu / memory"; nproc; free -m
echo "== disk";        df -h / /usr/share 2>/dev/null
echo "== audio";       command -v aplay >/dev/null && aplay -l || echo "aplay missing"; amixer scontrols 2>/dev/null | head
echo "== framebuffer"; for f in /sys/class/graphics/fb*; do echo "$f $(cat $f/name 2>/dev/null) $(cat $f/virtual_size 2>/dev/null) $(cat $f/bits_per_pixel 2>/dev/null)bpp stride $(cat $f/stride 2>/dev/null)"; done
echo "== input";       for d in /sys/class/input/event*; do echo "$(basename $d) $(cat $d/device/name 2>/dev/null)"; done
echo "== python";      python3 --version
for m in numpy pygame; do PYGAME_HIDE_SUPPORT_PROMPT=1 python3 -c "import $m; print('$m', $m.__version__)" 2>/dev/null || echo "$m missing"; done
for t in pacat rsync; do command -v $t >/dev/null && echo "$t ok" || echo "$t missing"; done
echo "== sound server (as pi)"; runuser -u pi -- env XDG_RUNTIME_DIR=/run/user/$(id -u pi) wpctl inspect @DEFAULT_AUDIO_SINK@ 2>/dev/null | grep -E "alsa.card_name" || echo "no default sink"
echo "== font";        ls /usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf 2>/dev/null || echo "DejaVuSansMono missing"
echo "== launcher";    ls /usr/share/APPLaunch/applications/ 2>/dev/null; id pi 2>/dev/null
