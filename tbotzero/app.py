"""The application: state, key handling and the four pages drawn on a 45 x 10 character screen.

Pages: 1 composer, 2 live pads, 3 jukebox, 4 songs. Switch with Tab or the keys 1-4.
Row 0 may only use the columns 0-27: on the device the launcher draws its status bar over the top right.
"""
import json
import math
import os
import time
from datetime import datetime
from typing import Callable, List, Optional

from . import screen as S
from .arrangement import ARRANGEMENT, BLOCKS, FRAMES_IN_SONG, PADS, SAMPLE_RATE, SAMPLES_PER_FRAME, TOTAL
from .engine import Engine, sample_position
from .songfile import MAX_HITS, Song

PAGES = ('COMPOSER', 'LIVE', 'JUKEBOX', 'SONGS')
ROW_NAMES = ('BASS', 'ACMP', 'MELO', 'SEQ', 'DRUM', 'MSTR')
TIMELINE = -1                                            # composer row above BASS: the progress bar
FIELDS = {TIMELINE: ('pos',), 0: ('part', 'snd', 'lvl'), 1: ('part', 'snd', 'lvl'), 2: ('part', 'snd', 'lvl'), 3: ('part',), 4: ('part', 'lvl'), 5: ('lvl',)}
GAIN_INDEX = {0: 0, 1: 1, 2: 2, 4: 3}                      # composer row -> engine gain (voice 0, 1, 2, drums)
HEX = '0123456789ABCDEF'
GRIDS = (0, 24, 12, 6)                                    # frames: off, 1/4 (beat), 1/8, 1/16
GRID_NAMES = {0: 'OFF', 24: '1/4', 12: '1/8', 6: '1/16'}
LATENCY_FRAMES = 0.05 * 50.1243                           # audio output delay assumed when recording pad hits
MAX_NAME = 24
METER_DB = (-36, -28, -20, -14, -8, -3)                  # the six segments of a level meter
METER_COLOR = (S.GREEN, S.GREEN, S.GREEN, S.GREEN, S.CUR, S.RED)


def quantize(position: float, grid: int) -> int:
    """Song position in frames -> recorded frame, snapped to the beat grid (offset by one frame, like in the game)."""
    f = position
    if grid:
        f = round((f - 1) / grid) * grid + 1
    return int(round(f)) % FRAMES_IN_SONG


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class TextInput:
    def __init__(self, prompt: str, on_done: Callable[[str], None], limit: int, value: str = ''):
        self.prompt, self.on_done, self.limit, self.value = prompt, on_done, limit, value


class App:
    def __init__(self, engine: Engine, home: Optional[str] = None):
        self.engine = engine
        self.home = home or os.environ.get('TBOTZERO_HOME') or os.path.expanduser('~/.config/tbotzero')
        self.page = 0
        self.row, self.field, self.editing = 0, 'part', False
        self.text: Optional[TextInput] = None
        self.message, self.message_until = '', 0.0
        self.recording = False
        self.grid = 12
        self.jb_row = 0
        self.song_row = 0
        self.show_code = False
        self.confirm = None                              # (key, deadline) for "press again to delete"
        self.pad_flash = (-1, 0.0)
        self.songs: List[dict] = []
        self.dirty_since = 0.0
        self.levels = [0.0] * 5                          # meter values with decay
        self.quit_requested = False
        self._load()

    # ---- persistence ---------------------------------------------------------------------------------------------------
    def _path(self, name: str) -> str:
        return os.path.join(self.home, name)

    def _load(self) -> None:
        try:
            with open(self._path('songs.json'), encoding='utf-8') as f: self.songs = json.load(f)
        except (OSError, ValueError):
            self.songs = []
        try:
            with open(self._path('state.json'), encoding='utf-8') as f: state = json.load(f)
            song = Song.from_code(state.get('code', ''))
            if song: self.apply(song)
            self.engine.pad_level = float(state.get('pad_level', 0.6))
            self.engine.loop = bool(state.get('loop', True))
            self.engine.take_on = bool(state.get('take_on', True))
            if state.get('grid') in GRIDS: self.grid = state['grid']
        except (OSError, ValueError):
            pass
        self.dirty_since = 0.0

    def _write(self, name: str, data) -> None:
        os.makedirs(self.home, exist_ok=True)
        tmp = self._path(name + '.tmp')
        with open(tmp, 'w', encoding='utf-8') as f: json.dump(data, f)
        os.replace(tmp, self._path(name))

    def save_state(self) -> None:
        e = self.engine
        self._write('state.json', {'code': self.song().code, 'pad_level': e.pad_level, 'loop': e.loop,
                                   'take_on': e.take_on, 'grid': self.grid})
        self.dirty_since = 0.0

    def changed(self) -> None:
        self.dirty_since = self.dirty_since or time.monotonic()

    # ---- songs ---------------------------------------------------------------------------------------------------------
    def song(self) -> Song:
        e = self.engine
        return Song(list(e.selection), list(e.sounds), list(e.gains), e.master, list(e.muted), list(e.solo),
                    list(zip([int(round(p / SAMPLES_PER_FRAME)) for p in e.hit_pos], [int(x) for x in e.hit_pad])))

    def apply(self, song: Song) -> None:
        e = self.engine
        e.selection, e.sounds = list(song.selection), list(song.sounds)
        e.gains, e.master = list(song.gains), song.master
        e.muted, e.solo = list(song.muted), list(song.solo)
        e.set_hits(song.hits)
        e.refresh()
        self.recording = False
        self.changed()

    def say(self, text: str, seconds: float = 2.5) -> None:
        self.message, self.message_until = text, time.monotonic() + seconds

    # ---- input ---------------------------------------------------------------------------------------------------------
    @property
    def text_mode(self) -> bool:
        return self.text is not None

    def handle(self, event: str, char: str = '') -> None:
        if self.text is not None:
            self._handle_text(event, char)
            return
        if event == 'tab':
            self._goto((self.page + 1) % len(PAGES))
        elif event == 'char' and char in ('1', '2', '3', '4'):
            self._goto(int(char) - 1)
        elif event == 'char' and char == 'p':
            self._play_stop()
        elif event == 'char' and char == '0':
            self._to_start()
        elif self.page == 0:
            self._handle_composer(event, char)
        elif self.page == 1:
            self._handle_live(event, char)
        elif self.page == 2:
            self._handle_jukebox(event, char)
        else:
            self._handle_songs(event, char)

    def _goto(self, page: int) -> None:
        self.page, self.editing, self.confirm = page, False, None

    def _to_start(self) -> None:
        if self.page == 2 and self.engine.jb_tune is not None:
            self.engine.jb_pos = 0
        else:
            self.engine.rewind()

    def _play_stop(self) -> None:
        e = self.engine
        if e.playing:
            e.stop()
            self.recording = False
        else:
            e.play()

    def _handle_text(self, event: str, char: str) -> None:
        t = self.text
        if event == 'enter':
            self.text = None
            t.on_done(t.value)
        elif event == 'esc':
            self.text = None
        elif event == 'backspace':
            t.value = t.value[:-1]
        elif event == 'char' and len(t.value) < t.limit:
            t.value += char

    # composer page ------------------------------------------------------------------------------------------------------
    def _move_row(self, d: int) -> None:
        self.row = clamp(self.row + d, TIMELINE, 5)
        if self.field not in FIELDS[self.row]:
            self.field = 'lvl' if self.field == 'snd' and 'lvl' in FIELDS[self.row] else FIELDS[self.row][0]

    def _move_field(self, d: int) -> None:
        f = FIELDS[self.row]
        self.field = f[clamp(f.index(self.field) + d, 0, len(f) - 1)]

    def _change(self, d: int) -> None:
        e = self.engine
        r = self.row
        if self.field == 'part':
            e.selection[r] = clamp(e.selection[r] + d, 0, 15)
            e.refresh()
        elif self.field == 'snd':
            e.sounds[r] = clamp(e.sounds[r] + d, 0, 3)
            e.refresh()
        elif r == 5:
            e.master = round(clamp(e.master + d * 0.05, 0.0, 1.0), 2)
        else:
            g = GAIN_INDEX[r]
            e.gains[g] = round(clamp(e.gains[g] + d * 0.05, 0.0, 1.5), 2)
        self.changed()

    def _handle_composer(self, event: str, char: str) -> None:
        e = self.engine
        if event == 'space':
            self._play_stop()
        elif self.row == TIMELINE and event in ('left', 'right'):
            e.seek_block(e.block + (-1 if event == 'left' else 1))      # scroll through the song block by block
        elif self.row == TIMELINE and event == 'enter':
            e.rewind()
        elif event == 'enter':
            self.editing = not self.editing
        elif event == 'esc':
            self.editing = False
        elif event in ('left', 'right'):
            d = -1 if event == 'left' else 1
            if self.editing: self._change(d)
            else: self._move_field(d)
        elif event in ('up', 'down') and not self.editing:
            self._move_row(-1 if event == 'up' else 1)
        elif event == 'char' and char in ('m', 's') and self.row in GAIN_INDEX:
            i = GAIN_INDEX[self.row]
            target = e.muted if char == 'm' else e.solo
            target[i] = not target[i]
            self.changed()

    # live page -----------------------------------------------------------------------------------------------------------
    def pad(self, i: int) -> None:
        e = self.engine
        self.pad_flash = (i, time.monotonic() + 0.15)
        if self.recording and e.playing:
            frame = quantize(e.pos / SAMPLES_PER_FRAME - LATENCY_FRAMES, self.grid)
            hits = self.song().hits
            if (frame, i) not in hits and len(hits) < MAX_HITS:
                e.set_hits(hits + [(frame, i)])
                self.changed()
            if sample_position(frame) <= e.pos: e.trigger_pad(i)        # behind the playhead: sound it now
        else:
            e.trigger_pad(i)

    def _handle_live(self, event: str, char: str) -> None:
        e = self.engine
        pads = {'space': 0, 'up': 1, 'down': 2, 'left': 3, 'right': 4}
        if event in pads:
            self.pad(pads[event])
        elif event == 'char' and char == 'r':
            self.recording = not self.recording
            if self.recording and not e.playing: e.play()
        elif event == 'char' and char == 'g':
            self.grid = GRIDS[(GRIDS.index(self.grid) + 1) % len(GRIDS)]
            self.changed()
        elif event == 'char' and char == 't':
            e.take_on = not e.take_on
            self.changed()
        elif event == 'char' and char == 'k':
            if self._confirmed('k', 'Press K again to clear the take'):
                e.set_hits([])
                self.recording = False
                self.changed()
        elif event == 'char' and char in ('-', '=', '+'):
            e.pad_level = round(clamp(e.pad_level + (-0.05 if char == '-' else 0.05), 0.0, 1.5), 2)
            self.changed()

    def _confirmed(self, key: str, question: str) -> bool:
        now = time.monotonic()
        if self.confirm and self.confirm[0] == key and now < self.confirm[1]:
            self.confirm = None
            self.message_until = 0
            return True
        self.confirm = (key, now + 3.0)
        self.say(question, 3.0)
        return False

    # jukebox -------------------------------------------------------------------------------------------------------------
    def _handle_jukebox(self, event: str, char: str) -> None:
        e = self.engine
        if not e.tunes: return
        if event in ('up', 'down'):
            self.jb_row = clamp(self.jb_row + (-1 if event == 'up' else 1), 0, len(e.tunes) - 1)
        elif event in ('enter', 'space'):
            if e.jb_playing and e.jb_index == self.jb_row:
                e.jukebox_stop()
            else:
                self.recording = False
                e.jukebox_play(self.jb_row)
        elif event == 'char' and char == 'l':
            e.jb_loop = not e.jb_loop
        elif event == 'esc':
            e.jukebox_stop()

    # songs ---------------------------------------------------------------------------------------------------------------
    def _handle_songs(self, event: str, char: str) -> None:
        n = len(self.songs)
        if event == 'space':
            self._play_stop()
        elif event in ('up', 'down') and n:
            self.song_row = clamp(self.song_row + (-1 if event == 'up' else 1), 0, n - 1)
        elif event == 'enter' and n:
            song = Song.from_code(self.songs[self.song_row]['code'])
            if song:
                self.apply(song)
                self.say('Loaded "%s"' % self.songs[self.song_row]['name'])
        elif event == 'char' and char == 's':
            self._ask('Name', self._save_song, MAX_NAME)
        elif event == 'char' and char == 'd' and n:
            if self._confirmed('d', 'Press D again to delete'):
                gone = self.songs.pop(self.song_row)
                self.song_row = clamp(self.song_row, 0, max(0, len(self.songs) - 1))
                self._write('songs.json', self.songs)
                self.say('Deleted "%s"' % gone['name'])
        elif event == 'char' and char == 'v':
            self.show_code = not self.show_code
        elif event == 'char' and char == 't':
            self._ask('Code', self._load_code, 400, 'TBOT-')

    def _ask(self, prompt: str, on_done: Callable[[str], None], limit: int, value: str = '') -> None:
        self.text = TextInput(prompt, on_done, limit, value)
        self.message_until = 0.0

    def _save_song(self, name: str) -> None:
        name = name.strip()
        if not name: return
        self.songs = [s for s in self.songs if s['name'] != name]
        self.songs.insert(0, {'name': name, 'code': self.song().code, 'date': datetime.now().strftime('%d.%m. %H:%M')})
        self.song_row = 0
        self._write('songs.json', self.songs)
        self.say('Saved "%s"' % name)

    def _load_code(self, code: str) -> None:
        song = Song.from_code(code)
        if song:
            self.apply(song)
            self.say('Song loaded from code')
        else:
            self.say('Not a valid TBOT code')

    # ---- time ------------------------------------------------------------------------------------------------------------
    def tick(self) -> None:
        if self.recording and not self.engine.playing:
            self.recording = False
        if self.dirty_since and time.monotonic() - self.dirty_since > 1.0:
            self.save_state()

    # ---- drawing -----------------------------------------------------------------------------------------------------------
    @staticmethod
    def clock(samples: int) -> str:
        s = int(samples // SAMPLE_RATE)
        return '%d:%02d' % (s // 60, s % 60)

    def draw(self, scr: 'S.Screen') -> None:
        now = time.monotonic()
        (self._draw_composer, self._draw_live, self._draw_jukebox, self._draw_songs)[self.page](scr)
        scr.put(1, 41, 'TEXT' if self.text_mode else ' NAV', S.CUR if self.text_mode else S.DIM)
        if now < self.message_until:
            scr.put(9, 0, self.message[:45].ljust(45), S.GREEN)

    def _header(self, scr, title: str) -> None:
        e = self.engine
        col = scr.put(0, 0, title) + 1
        col = scr.put(0, col, '>' if e.playing else '=', S.GREEN if e.playing else S.DIM) + 1
        col = scr.put(0, col, self.clock(e.pos)) + 1
        col = scr.put(0, col, 'B%02d/%d' % (e.block + 1, BLOCKS)) + 1
        scr.put(0, col, ARRANGEMENT[e.block][4])

    def _timeline(self, scr, focus: bool = False) -> None:
        e = self.engine
        edge = S.CUR if focus else S.NORMAL
        scr.put(1, 0, '[', edge)
        for b in range(BLOCKS):
            ch, attr = ('#', edge) if b < e.block else (('>', S.EDIT if focus else S.CUR) if b == e.block else ('.', edge if focus else S.DIM))
            scr.put(1, 1 + b, ch, attr)
        col = scr.put(1, 17, ']', edge) + 1
        scr.put(1, col, '%s/%s' % (self.clock(e.pos), self.clock(TOTAL)), edge)

    def _read_levels(self) -> None:
        e = self.engine
        for i in range(5):
            peak, e.peak[i] = e.peak[i], 0.0
            self.levels[i] = max(peak, self.levels[i] * 0.7)
            if self.levels[i] < 0.002: self.levels[i] = 0.0

    @staticmethod
    def meter_segments(level: float) -> int:
        return 0 if level <= 0 else sum(1 for db in METER_DB if 20 * math.log10(level) >= db)

    def _meter(self, scr, line: int, level: float) -> None:
        lit = self.meter_segments(level)
        for i in range(len(METER_DB)):
            scr.put(line, 36 + i, '|' if i < lit else '.', METER_COLOR[i] if i < lit else S.DIM)

    def _draw_composer(self, scr) -> None:
        e = self.engine
        self._read_levels()
        self._header(scr, 'TBOT')
        self._timeline(scr, self.row == TIMELINE)
        scr.put(2, 5, 'PART', S.DIM)
        scr.put(2, 22, 'SND', S.DIM)
        scr.put(2, 27, 'LVL', S.DIM)
        scr.put(2, 32, 'M S', S.DIM)
        scr.put(2, 36, 'LEVEL', S.DIM)
        for r in range(6):
            line = 3 + r
            focus_row = r == self.row
            scr.put(line, 0, ROW_NAMES[r], S.CUR if focus_row else S.NORMAL)
            for field in FIELDS[r]:
                focus = focus_row and field == self.field
                base = (S.EDIT if self.editing else S.CUR) if focus else S.NORMAL
                chosen = S.EDITSEL if focus and self.editing else S.SEL
                if field == 'part':
                    for i, ch in enumerate(HEX):
                        scr.put(line, 5 + i, ch, chosen if i == e.selection[r] else base)
                elif field == 'snd':
                    for i, ch in enumerate('ABCD'):
                        scr.put(line, 22 + i, ch, chosen if i == e.sounds[r] else base)
                else:
                    value = e.master if r == 5 else e.gains[GAIN_INDEX[r]]
                    scr.put(line, 27, '%3d' % round(value * 100), base)
            if r == 5:
                self._meter(scr, line, self.levels[4])
            if r in GAIN_INDEX:
                self._meter(scr, line, self.levels[GAIN_INDEX[r]])
                i = GAIN_INDEX[r]
                scr.put(line, 32, 'M' if e.muted[i] else '.', S.RED if e.muted[i] else S.DIM)
                scr.put(line, 34, 'S' if e.solo[i] else '.', S.GREEN if e.solo[i] else S.DIM)
        if self.row == TIMELINE:
            hint = 'Z/C jump  Enter/0 to start  Space play'
        else:
            hint = 'Z/C change   Enter/Esc done' if self.editing else 'F/X/Z/C move  Enter edit  Space play'
        scr.put(9, 0, hint, S.DIM)

    def _draw_live(self, scr) -> None:
        e = self.engine
        col = scr.put(0, 0, 'LIVE') + 1
        col = scr.put(0, col, '>' if e.playing else '=', S.GREEN if e.playing else S.DIM) + 1
        col = scr.put(0, col, self.clock(e.pos)) + 1
        col = scr.put(0, col, 'REC*' if self.recording else 'REC-', S.RED if self.recording else S.DIM) + 1
        col = scr.put(0, col, GRID_NAMES[self.grid]) + 1
        scr.put(0, col, 'HITS %d' % len(e.hit_pos))
        self._timeline(scr)
        flash = self.pad_flash[0] if time.monotonic() < self.pad_flash[1] else -1
        places = {1: (3, 12), 3: (4, 1), 0: (4, 13), 4: (4, 26), 2: (5, 12)}
        labels = {1: '[ UP   CLAP ]', 3: '[LEFT SNR1]', 0: '[FIRE BASS]', 4: '[RIGHT SNR2]', 2: '[DOWN NINETEEN]'}
        for i, (row, c) in places.items():
            scr.put(row, c, labels[i], S.SEL if i == flash else S.NORMAL)
        scr.put(7, 0, 'Level %3d   Take %s   R rec  G snap' % (round(e.pad_level * 100), 'on ' if e.take_on else 'off'))
        scr.put(8, 0, 'T take  K clear  -/= level  P play  0 top', S.DIM)
        scr.put(9, 0, 'F/X/Z/C + Space = the joystick', S.DIM)

    def _draw_jukebox(self, scr) -> None:
        e = self.engine
        scr.put(0, 0, 'JUKEBOX')
        scr.put(0, 10, '%d songs' % len(e.tunes), S.DIM)
        if not e.tunes:
            scr.put(3, 0, 'No songs found (assets/tunes).', S.RED)
            return
        top = clamp(self.jb_row - 3, 0, max(0, len(e.tunes) - 7))
        for line, i in enumerate(range(top, min(len(e.tunes), top + 7)), start=1):
            t = e.tunes[i]
            mm = int(round(t['seconds']))
            text = '%s%2d %-30s %d:%02d' % ('>' if e.jb_playing and e.jb_index == i else ' ', i + 1, t['title'][:30], mm // 60, mm % 60)
            scr.put(line, 0, text.ljust(40), S.SEL if i == self.jb_row else (S.GREEN if e.jb_playing and e.jb_index == i else S.NORMAL))
        if e.jb_tune is not None and e.jb_index >= 0:
            frac = e.jb_pos / max(1, len(e.jb_tune))
            bar = '#' * int(frac * 12)
            scr.put(8, 0, '[%-12s] %s / %s' % (bar, self.clock(e.jb_pos), self.clock(len(e.jb_tune))))
            if e.jb_loop: scr.put(8, 33, 'LOOP', S.GREEN)
        scr.put(9, 0, 'Enter/Space play  F/X song  L loop  0 top', S.DIM)

    def _draw_songs(self, scr) -> None:
        scr.put(0, 0, 'SONGS')
        scr.put(0, 8, '%d saved' % len(self.songs), S.DIM)
        if not self.songs:
            scr.put(2, 0, 'No saved songs yet. Press S to save.', S.DIM)
        top = clamp(self.song_row - 1, 0, max(0, len(self.songs) - 4))
        for line, i in enumerate(range(top, min(len(self.songs), top + 4)), start=1):
            s = self.songs[i]
            scr.put(line, 0, (' %-26s %s' % (s['name'][:26], s['date'])).ljust(40), S.SEL if i == self.song_row else S.NORMAL)
        if self.show_code:
            code = self.song().code
            scr.put(5, 0, 'Current song code:', S.DIM)
            scr.put(6, 0, code if len(code) <= 45 else code[:42] + '...')
        if self.text:
            value = self.text.value[-34:]
            col = scr.put(7, 0, '%s: ' % self.text.prompt, S.CUR)
            col = scr.put(7, col, value)
            if int(time.monotonic() * 2) % 2 == 0: scr.put(7, col, '_', S.CUR)
            scr.put(9, 0, 'Enter ok   Esc cancel   Backspace', S.DIM)
        else:
            scr.put(8, 0, 'Enter load  S save  D delete', S.DIM)
            scr.put(9, 0, 'T type code  V show code', S.DIM)
