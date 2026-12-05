"""The device layer, exercised on the Mac: key codes, framebuffer writes, the aplay fallback and the whole main loop."""
import os
import queue
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import numpy as np

from tbotzero.audio import AudioOut
from tbotzero.device import EvdevKeys, FbDisplay, INPUT_EVENT, KeyDecoder
from tbotzero.engine import Engine
from tbotzero.keys import translate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class KeyCodeTests(unittest.TestCase):
    def test_letters_arrows_shift_and_esc(self):
        d = KeyDecoder()
        # Linux codes: F=33, Z=44, X=45, C=46, FN arrows 103/108/105/106
        self.assertEqual([d.decode(c, 1) for c in (33, 44, 45, 46)], [('', 'f', True), ('', 'z', True), ('', 'x', True), ('', 'c', True)])
        self.assertEqual([translate(*d.decode(c, 1)[:2], False)[0] for c in (33, 45, 44, 46)], ['up', 'down', 'left', 'right'])
        self.assertEqual([d.decode(c, 1)[0] for c in (103, 108, 105, 106, 28, 57, 15, 14)],
                         ['up', 'down', 'left', 'right', 'enter', 'space', 'tab', 'backspace'])
        d.decode(42, 1)                                                      # shift held: upper case and '_'
        self.assertEqual((d.decode(20, 1)[1], d.decode(12, 1)[1], d.decode(2, 1)[1]), ('T', '_', '!'))
        d.decode(42, 0)
        self.assertEqual(d.decode(20, 1)[1], 't')
        self.assertEqual(d.decode(1, 1), ('esc', '', True))
        self.assertIsNone(d.decode(1, 2))                                     # Esc never repeats
        self.assertEqual(d.decode(1, 0), ('esc', '', False))


class KeyReaderTests(unittest.TestCase):
    def test_input_events_are_read(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            for kind, code, value in ((1, 33, 1), (0, 0, 0), (1, 33, 0), (1, 57, 1)):     # F down, sync, F up, space
                f.write(INPUT_EVENT.pack(0, 0, kind, code, value))
        events = queue.Queue()
        keys = EvdevKeys(events, f.name)
        keys.run()
        self.assertEqual([events.get_nowait() for _ in range(events.qsize())], [('', 'f', True), ('space', '', True)])
        self.assertEqual(keys.error, '')
        os.unlink(f.name)


class FramebufferTests(unittest.TestCase):
    def test_rgb565_is_written(self):
        import pygame
        pygame.display.init()
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.truncate(320 * 170 * 2)
        canvas = pygame.Surface((320, 170))
        canvas.fill((62, 49, 162))
        fb = FbDisplay((320, 170), path=f.name)
        fb.show(canvas)
        fb.close()
        pixel = int(np.fromfile(f.name, dtype='<u2')[0])
        r, g, b = (pixel >> 11) << 3, ((pixel >> 5) & 63) << 2, (pixel & 31) << 3
        self.assertTrue(abs(r - 62) <= 8 and abs(g - 49) <= 4 and abs(b - 162) <= 8, (r, g, b))
        os.unlink(f.name)


class AplayTests(unittest.TestCase):
    def test_pipe_runs_in_real_time(self):
        os.environ['TBOTZERO_AUDIO'], os.environ['TBOTZERO_APLAY'] = 'aplay', 'cat'
        try:
            e = Engine(os.path.join(ROOT, 'assets'))
            e.play()
            a = AudioOut(e)
            a.start()
            time.sleep(1.0)
            a.stop()
            self.assertEqual((a.backend, a.error), ('aplay', ''))
            self.assertTrue(20000 < e.pos < 34000, e.pos)                    # about 1 s of audio, not a burst
        finally:
            del os.environ['TBOTZERO_AUDIO'], os.environ['TBOTZERO_APLAY']


class MainLoopTests(unittest.TestCase):
    def test_start_draw_and_stop_with_sigterm(self):
        tmp = tempfile.mkdtemp()
        fb = os.path.join(tmp, 'fb0')
        with open(fb, 'wb') as f:
            f.truncate(320 * 170 * 2)
        env = dict(os.environ, TBOTZERO_FB=fb, TBOTZERO_KEYBOARD=os.path.join(tmp, 'nokeyboard'), TBOTZERO_AUDIO='aplay',
                   TBOTZERO_APLAY='cat', TBOTZERO_HOME=os.path.join(tmp, 'home'))
        env.pop('SDL_VIDEODRIVER', None)
        p = subprocess.Popen([sys.executable, '-m', 'tbotzero'], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        time.sleep(2.5)
        p.send_signal(signal.SIGTERM)
        out = p.communicate(timeout=10)[0].decode()
        self.assertEqual(p.returncode, 0, out)
        self.assertIn('audio: aplay', out)
        self.assertGreater(len(set(np.fromfile(fb, dtype='<u2').tolist())), 3)       # something was drawn
        self.assertTrue(os.path.exists(os.path.join(tmp, 'home', 'state.json')))     # state saved on exit


if __name__ == '__main__':
    unittest.main()
