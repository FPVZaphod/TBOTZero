"""Direct access to the CardputerZero, the same way the other launcher apps (and APTool) do it:

* LCD:      write /dev/fb0 (panel-mipi-dbi, 320x170, RGB565) via mmap
* keyboard: read the evdev device "tca8418"; no grab(), the launcher may read along

pygame runs with SDL_VIDEODRIVER=dummy and is only used for drawing.
"""
import glob
import mmap
import os
import queue
import struct
import threading
from typing import Optional, Tuple

FB_NAMES = ('st7789v_m5st', 'panel-mipi-dbi')


def _read(path: str) -> str:
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ''


def find_fb() -> str:
    if os.environ.get('TBOTZERO_FB'):
        return os.environ['TBOTZERO_FB']
    for p in sorted(glob.glob('/sys/class/graphics/fb[0-9]*/name')):
        if any(n in _read(p) for n in FB_NAMES):
            return '/dev/' + p.split('/')[-2]
    return '/dev/fb0'


class FbDisplay:
    def __init__(self, size: Tuple[int, int], path: Optional[str] = None, stride: Optional[int] = None) -> None:
        import pygame
        self.size = size
        self.path = path or find_fb()
        sysdir = '/sys/class/graphics/' + os.path.basename(self.path)
        bpp = _read(sysdir + '/bits_per_pixel')
        if bpp and bpp != '16':
            raise RuntimeError('%s: %s bpp, expected 16 (RGB565)' % (self.path, bpp))
        self.stride = stride or int(_read(sysdir + '/stride') or size[0] * 2)
        self.fd = os.open(self.path, os.O_RDWR)
        self.mm = mmap.mmap(self.fd, self.stride * size[1], mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
        self.surf = pygame.Surface(size, 0, 16, (0xF800, 0x07E0, 0x001F, 0))
        self._last = b''
        try:                                          # unblank, like the other apps
            with open(sysdir + '/blank', 'w') as f: f.write('0')
        except OSError:
            pass

    def show(self, canvas) -> None:
        self.surf.blit(canvas, (0, 0))
        raw = bytes(self.surf.get_buffer().raw)
        if raw == self._last:                         # unchanged: no SPI transfer
            return
        self._last = raw
        pitch, row = self.surf.get_pitch(), self.size[0] * 2
        if pitch == self.stride == row:
            self.mm[0:len(raw)] = raw
        else:
            for y in range(self.size[1]):
                self.mm[y * self.stride:y * self.stride + row] = raw[y * pitch:y * pitch + row]

    def close(self) -> None:
        try:
            self.mm.close()
            os.close(self.fd)
        except OSError:
            pass


# ---- keyboard ------------------------------------------------------------------------------------------------------------
_ROWS = [(2, '1234567890-=', '!@#$%^&*()_+'), (16, 'qwertyuiop[]', 'QWERTYUIOP{}'), (30, "asdfghjkl;'", 'ASDFGHJKL:"'),
         (44, 'zxcvbnm,./', 'ZXCVBNM<>?')]
CHARS = {start + i: (lo, hi) for start, los, his in _ROWS for i, (lo, hi) in enumerate(zip(los, his))}
CHARS[41], CHARS[43] = ('`', '~'), ('\\', '|')
SPECIAL = {1: 'esc', 14: 'backspace', 15: 'tab', 28: 'enter', 96: 'enter', 57: 'space', 103: 'up', 108: 'down', 105: 'left', 106: 'right'}
SHIFT, CAPS = (42, 54), 58


class KeyDecoder:
    """Linux key codes -> (name, character, pressed). Names as used by keys.translate; value: 0 release, 1 press, 2 repeat."""

    def __init__(self) -> None:
        self.shift = self.caps = False

    def decode(self, code: int, value: int):
        if code in SHIFT:
            self.shift = value > 0
            return None
        if code == CAPS:
            if value == 1: self.caps = not self.caps
            return None
        if code in SPECIAL:
            name = SPECIAL[code]
            if name == 'esc' and value == 2: return None      # never repeat Esc (hold-to-exit)
            return name, '', value > 0
        if code in CHARS:
            if value == 0: return None
            lo, hi = CHARS[code]
            upper = self.shift ^ (self.caps and lo.isalpha())
            ch = (hi if upper else lo) if lo.isalpha() else (hi if self.shift else lo)
            return '', ch, True
        return None


def find_keyboard() -> Optional[str]:
    if os.environ.get('TBOTZERO_KEYBOARD'):
        return os.environ['TBOTZERO_KEYBOARD']
    for p in sorted(glob.glob('/sys/class/input/event*/device/name')):
        if 'tca8418' in _read(p).lower():
            return '/dev/input/' + p.split('/')[-3]
    return None


# struct input_event: timeval (two longs), type, code, value. Read directly, so python3-evdev is not needed.
INPUT_EVENT = struct.Struct('llHHi')
EV_KEY = 1


def key_events(path: str):
    """Yields (code, value) of the key events of an input device until it closes."""
    with open(path, 'rb', buffering=0) as f:
        while True:
            data = f.read(INPUT_EVENT.size)
            if len(data) < INPUT_EVENT.size: return
            _, _, kind, code, value = INPUT_EVENT.unpack(data)
            if kind == EV_KEY: yield code, value


class EvdevKeys(threading.Thread):
    def __init__(self, events: 'queue.Queue', path: Optional[str] = None) -> None:
        super().__init__(daemon=True)
        self.events = events
        self.path = path or find_keyboard()
        self.error = '' if self.path else 'keyboard (tca8418) not found'

    def run(self) -> None:
        if not self.path:
            return
        decoder = KeyDecoder()
        try:
            for code, value in key_events(self.path):
                out = decoder.decode(code, value)
                if out: self.events.put(out)
        except OSError as e:
            self.error = 'keyboard: %s' % e
