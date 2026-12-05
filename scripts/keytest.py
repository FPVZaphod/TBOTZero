"""Run ON the device (./deploy.sh keys): prints the key codes of the keyboard and what the app makes of them. Ctrl+C ends.

While it runs, it grabs the keyboard, so that the key presses do not also operate the launcher.
"""
import fcntl
import sys
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else '.')
from tbotzero.device import INPUT_EVENT, EV_KEY, KeyDecoder, find_keyboard

EVIOCGRAB = 0x40044590

path = find_keyboard()
if not path: sys.exit('keyboard (tca8418) not found')
print('keyboard:', path, '- press F, Z, X, C, then FN+arrows, Esc, Enter, Space, Tab, digits, shift+letters', flush=True)
d = KeyDecoder()
try:
    with open(path, 'rb', buffering=0) as f:
        fcntl.ioctl(f, EVIOCGRAB, 1)                      # released again when the file is closed
        while True:
            _, _, kind, code, value = INPUT_EVENT.unpack(f.read(INPUT_EVENT.size))
            if kind == EV_KEY and value != 2:
                print('code %3d value %d -> %s' % (code, value, d.decode(code, value)), flush=True)
except KeyboardInterrupt:
    pass
