import os
import shutil
import tempfile
import unittest

import numpy as np

from tbotzero import screen as S
from tbotzero.app import App, quantize
from tbotzero.arrangement import BLOCK, SAMPLES_PER_FRAME
from tbotzero.engine import Engine, sample_position
from tbotzero.keys import translate
from tbotzero.songfile import Song

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets')


def press(app, *keys):
    for k in keys:
        if k in ('up', 'down', 'left', 'right', 'enter', 'esc', 'space', 'tab', 'backspace'):
            ev = translate(k, '', app.text_mode)
        else:
            ev = translate('', k, app.text_mode)
        if ev: app.handle(*ev)


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.engine = Engine(ASSETS)
        self.app = App(self.engine, home=self.home)

    def tearDown(self):
        shutil.rmtree(self.home)


class KeyTests(unittest.TestCase):
    def test_fzxc_are_arrows_only_in_navigation(self):
        self.assertEqual(translate('', 'f', False), ('up', ''))
        self.assertEqual(translate('', 'x', False), ('down', ''))
        self.assertEqual(translate('', 'z', False), ('left', ''))
        self.assertEqual(translate('', 'c', False), ('right', ''))
        self.assertEqual(translate('', 'f', True), ('char', 'f'))
        self.assertEqual(translate('space', '', True), ('char', ' '))
        self.assertEqual(translate('up', '', True), ('up', ''))          # real arrow keys always work


STATUS_BAR_COL = 28           # the launcher overlays Wi-Fi/clock/battery from about this column on


class ComposerTests(Base):
    def test_cursor_edit_and_immediate_change(self):
        app, e = self.app, self.engine
        press(app, 'x', 'x')                                            # BASS -> MELO
        self.assertEqual((app.row, app.field), (2, 'part'))
        before = e.selection[2]
        stem = e.active['melody']
        press(app, 'enter', 'c', 'c')
        self.assertTrue(app.editing)
        self.assertEqual(e.selection[2], before + 2)
        self.assertIsNot(e.active['melody'], stem)                       # audible immediately
        press(app, 'f')                                                  # ignored while editing
        self.assertEqual(app.row, 2)
        press(app, 'esc', 'c', 'c')                                      # leave, move to the level field
        self.assertEqual(app.field, 'lvl')
        press(app, 'enter', 'z', 'enter')
        self.assertAlmostEqual(e.gains[2], 0.95)

    def test_values_are_clamped_and_fields_follow_rows(self):
        app, e = self.app, self.engine
        press(app, 'c')                                                  # sound field of BASS
        press(app, 'enter', *['z'] * 9)
        self.assertEqual(e.sounds[0], 0)
        press(app, *['c'] * 9)
        self.assertEqual(e.sounds[0], 3)
        press(app, 'esc', 'x', 'x', 'x')                                  # SEQ has no sound field
        self.assertEqual((app.row, app.field), (3, 'part'))
        press(app, 'x', 'x', 'x')
        self.assertEqual((app.row, app.field), (5, 'lvl'))

    def test_timeline_row_scrolls_and_returns_to_start(self):
        app, e = self.app, self.engine
        press(app, 'f')
        self.assertEqual(app.row, -1)                                     # one above BASS
        press(app, 'f')
        self.assertEqual(app.row, -1)
        press(app, 'c', 'c', 'c')
        self.assertEqual(e.block, 3)
        press(app, 'z')
        self.assertEqual(e.block, 2)
        press(app, *['z'] * 9)
        self.assertEqual(e.block, 0)
        press(app, *['c'] * 40)
        self.assertEqual(e.block, 15)
        press(app, 'enter')
        self.assertEqual((e.pos, app.editing), (0, False))
        press(app, 'c', 'c', 'x')                                         # back down to BASS, part field
        self.assertEqual((app.row, app.field), (0, 'part'))
        e.seek_block(9)
        press(app, '2', '0')                                              # key 0 works on every page
        self.assertEqual(e.pos, 0)

    def test_seek_while_playing_keeps_recorded_hits_in_place(self):
        app, e = self.app, self.engine
        e.gains = [0, 0, 0, 0]
        e._cur = [0.0] * 4                                                # no fade-out of the muted tracks
        e.set_hits([(400, 3)])
        e.play()
        e.seek_block(1)                                                   # block 1 starts at frame 384
        y = e.render(30000)
        s = sample_position(400) - BLOCK
        self.assertFalse(np.any(y[:s]))
        self.assertTrue(np.any(y[s:s + 20]))

    def test_level_meters_show_which_track_plays(self):
        app, e = self.app, self.engine
        e.seek_block(4)                                                   # chorus: bass, accompaniment, melody and drums
        e.muted[1] = True
        e._cur = e.target_gains()
        e.play()
        e.render(24000)
        scr = S.Screen()
        app.draw(scr)
        lit = [scr.line(row)[36:42].count('|') for row in (3, 4, 5, 6, 7, 8)]    # BASS ACMP MELO SEQ DRUM MSTR
        self.assertGreater(lit[0], 0)
        self.assertEqual(lit[1], 0)                                       # muted
        self.assertGreater(lit[2], 0)
        self.assertEqual(lit[3], 0)                                       # SEQ has no track of its own
        self.assertGreater(lit[4], 0)
        self.assertGreater(lit[5], 0)
        e.stop()
        for _ in range(30): app.draw(S.Screen())                          # the meters fall back to zero
        self.assertEqual(app.levels, [0.0] * 5)

    def test_mute_solo_and_screen_rows_fit(self):
        app = self.app
        press(app, 'm')
        self.assertTrue(self.engine.muted[0])
        self.assertEqual(self.engine.target_gains()[0], 0.0)
        press(app, 's')
        self.assertTrue(self.engine.solo[0])
        for page in '1234':
            press(app, page)
            scr = S.Screen()
            app.draw(scr)
            self.assertTrue(all(len(scr.line(r)) <= S.COLS for r in range(S.ROWS)))
            self.assertLessEqual(len(scr.line(0)), STATUS_BAR_COL, 'row 0 of page %s is hidden by the launcher status bar' % page)


class RecordingTests(Base):
    def test_snap_and_wrap(self):
        self.assertEqual(quantize(100.4, 12), 97)
        self.assertEqual(quantize(100.4, 6), 103)
        self.assertEqual(quantize(100.4, 0), 100)
        self.assertEqual(quantize(-3, 0), 6141)

    def test_record_and_play_back(self):
        app, e = self.app, self.engine
        press(app, '2', 'r')
        self.assertTrue(app.recording and e.playing)
        e.render(30000)
        press(app, 'space', 'up')
        self.assertEqual(len(e.hit_pos), 2)
        self.assertEqual([(int(round(p / SAMPLES_PER_FRAME)) - 1) % 12 for p in e.hit_pos], [0, 0])          # snapped to 1/8
        press(app, 'k')
        self.assertEqual(len(e.hit_pos), 2)                              # needs a second press
        press(app, 'k')
        self.assertEqual(len(e.hit_pos), 0)

    def test_recorded_hit_starts_at_the_exact_sample(self):
        e = self.engine
        e.gains = [0, 0, 0, 0]
        e.set_hits([(100, 0), (400, 3)])
        y = e.render_song()
        for frame in (100, 400):
            s = sample_position(frame)
            self.assertFalse(np.any(y[s - 200:s]))
            self.assertTrue(np.any(y[s:s + 20]))

    def test_take_off(self):
        e = self.engine
        e.gains = [0, 0, 0, 0]
        e.set_hits([(100, 0)])
        e.take_on = False
        self.assertFalse(np.any(e.render_song()))


class SongTests(Base):
    def test_save_load_delete_and_code(self):
        app, e = self.app, self.engine
        press(app, '4', 's', *'Funky', 'space', *'xf', 'enter')
        self.assertEqual([s['name'] for s in app.songs], ['Funky xf'])
        first = app.song()
        press(app, '1', 'enter', 'c', 'c', 'enter')
        self.assertNotEqual(app.song(), first)
        press(app, '4', 'enter')
        self.assertEqual(app.song(), first)
        press(app, 't')
        self.assertEqual(app.text.value, 'TBOT-')
        app.text.value = ''
        press(app, *Song(selection=[1, 2, 3, 4, 5]).code, 'enter')
        self.assertEqual(e.selection, [1, 2, 3, 4, 5])
        press(app, 'd', 'd')
        self.assertEqual(app.songs, [])

    def test_state_survives_a_restart(self):
        app = self.app
        press(app, 'enter', 'c', 'c', 'esc')
        selection = list(self.engine.selection)
        app.save_state()
        again = App(Engine(ASSETS), home=self.home)
        self.assertEqual(again.engine.selection, selection)

    def test_matches_the_macos_app(self):
        s = Song([3, 5, 7, 4, 2], [1, 2, 3], [1, 0.8, 1.5, 0.6], 0.9, [False, True, False, False], [False, False, True, False])
        self.assertEqual(s.encode().hex(), '5442010305070402396450963c5a42')
        self.assertEqual(s.code, 'TBOT-VEIBAwUHBAI5ZFCWPFpC')
        self.assertIsNone(Song.decode(b'TB\x09' + bytes(12)))


class JukeboxTests(Base):
    def test_play_stop_and_next(self):
        app, e = self.app, self.engine
        press(app, '3', 'x', 'enter')
        self.assertTrue(e.jb_playing and e.jb_index == 1)
        self.assertGreater(np.abs(e.render(24000)).max(), 0.01)
        e.jb_pos = len(e.jb_tune) - 100
        e.render(1000)
        self.assertEqual(e.jb_index, 2)                                   # auto advance
        press(app, 'x', 'enter')                                          # enter on the playing song stops it
        self.assertEqual((app.jb_row, e.jb_index), (2, 2))
        self.assertFalse(e.jb_playing)


if __name__ == '__main__':
    unittest.main()
