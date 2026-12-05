"""Audio engine: mixes the pre-rendered stems exactly like the Mixer of the iOS/macOS app (numpy, 24 kHz mono).

Thread model: the UI thread changes plain attributes and swaps `active` (the resolved stems of the current selection) and the
hit arrays; the audio callback reads them. Stems are loaded in the UI thread before they are swapped in.
"""
import json
import os
import wave
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

import numpy as np

from .arrangement import (ARRANGEMENT, BLOCK, BLOCKS, FRAMES_IN_SONG, PADS, SAMPLE_RATE, SAMPLES_PER_FRAME, TOTAL, VERSE_DRUM)

SCALE = np.float32(1 / 32768)


def read_wav(path: str) -> np.ndarray:
    with wave.open(path) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == SAMPLE_RATE, path
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def sample_position(frame: int) -> int:
    return int(round(frame * SAMPLES_PER_FRAME))


class StemStore:
    """Loads stems on demand from assets/stems and keeps the most recently used ones (each is 360 KB)."""

    def __init__(self, directory: str, capacity: int = 48):
        self.dir, self.capacity = directory, capacity
        self.cache: "OrderedDict[Tuple[str, int, int], np.ndarray]" = OrderedDict()

    def get(self, kind: str, sound: int, part: int) -> np.ndarray:
        key = (kind, sound, part)
        a = self.cache.get(key)
        if a is None:
            name = 'dr_%02d.wav' % part if kind == 'dr' else '%s_%d_%02d.wav' % (kind, sound, part)
            a = read_wav(os.path.join(self.dir, name))
            assert len(a) == BLOCK, name
            self.cache[key] = a
            while len(self.cache) > self.capacity: self.cache.popitem(last=False)
        else:
            self.cache.move_to_end(key)
        return a


class Engine:
    def __init__(self, assets: str):
        self.store = StemStore(os.path.join(assets, 'stems'))
        self.pads = [read_wav(os.path.join(assets, 'pads', 'pad_%d.wav' % i)).astype(np.float32) * SCALE for i in range(len(PADS))]
        self.tunes: List[dict] = []
        self.tune_dir = os.path.join(assets, 'tunes')
        tj = os.path.join(self.tune_dir, 'tunes.json')
        if os.path.exists(tj):
            with open(tj, encoding='utf-8') as f: self.tunes = json.load(f)
        # song state (set by the app)
        self.selection = [3, 5, 7, 4, 2]
        self.sounds = [0, 0, 0]
        self.gains = [1.0, 1.0, 1.0, 0.6]          # voice 0, 1, 2, drums
        self.master = 0.9
        self.muted = [False] * 4
        self.solo = [False] * 4
        self.pad_level = 0.6
        self.take_on = True
        self.loop = True
        self.playing = False
        self.pos = 0
        self.active: Dict[str, np.ndarray] = {}
        self.peak = [0.0] * 5                        # loudest sample since the UI last read it: voice 0-2, drums, output
        self._cur = [1.0, 1.0, 1.0, 0.6]           # smoothed gains (audio thread)
        # pad voice (audio thread) and recorded hits
        self.pad_trig = 0                            # pad index + 1, set by the UI
        self._pad = -1
        self._pad_pos = 0
        self.hit_pos = np.zeros(0, dtype=np.int64)
        self.hit_pad = np.zeros(0, dtype=np.int64)
        self._hit_serial = 0
        self._seen_serial = -1
        self._next_hit = 0
        self._last_pos = -1
        # jukebox
        self.jb_tune: Optional[np.ndarray] = None
        self.jb_pos = 0
        self.jb_index = -1
        self.jb_loop = False
        self.jb_playing = False
        self.jb_autonext = True
        self.refresh()

    # ---- selection -----------------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        """Loads the stems for the current selection and sounds and swaps them in (UI thread)."""
        bass, accomp, melody, seq, drum = self.selection
        s, st = self.sounds, self.store
        self.active = {
            'seq0': st.get('v0', s[0], seq), 'bass': st.get('v0', s[0], bass), 'bassup': st.get('v0up', s[0], bass),
            'seq1': st.get('v1', s[1], seq), 'accomp': st.get('v1', s[1], accomp),
            'melody': st.get('v2', s[2], melody), 'melodyup': st.get('v2up', s[2], melody),
            'drum': st.get('dr', 0, drum), 'verse': st.get('dr', 0, VERSE_DRUM[drum & 15]),
        }

    def target_gains(self) -> List[float]:
        any_solo = any(self.solo)
        return [self.gains[i] if ((self.solo[i]) if any_solo else (not self.muted[i])) else 0.0 for i in range(4)]

    # ---- transport -----------------------------------------------------------------------------------------------------
    def play(self) -> None:
        self.jb_playing = False
        self.playing = True

    def stop(self) -> None:
        self.playing = False

    def rewind(self) -> None:
        self.pos = 0

    def seek_block(self, block: int) -> None:
        self.pos = max(0, min(BLOCKS - 1, block)) * BLOCK

    @property
    def block(self) -> int:
        return min(BLOCKS - 1, self.pos // BLOCK)

    # ---- pads ----------------------------------------------------------------------------------------------------------
    def trigger_pad(self, i: int) -> None:
        self.pad_trig = i + 1

    def set_hits(self, hits) -> None:
        h = sorted(hits)
        pos = np.array([sample_position(f) for f, _ in h], dtype=np.int64)
        pad = np.array([p for _, p in h], dtype=np.int64)
        self.hit_pos, self.hit_pad = pos, pad
        self._hit_serial += 1

    # ---- audio ---------------------------------------------------------------------------------------------------------
    def _pad_mix(self, out: np.ndarray, start: int, n: int) -> None:
        """Adds the live pad sample (one at a time, a new trigger cuts the running one) to out[start:start+n]."""
        if self.pad_trig:
            self._pad, self._pad_pos, self.pad_trig = self.pad_trig - 1, 0, 0
        if self._pad < 0: return
        s = self.pads[self._pad]
        k = min(n, len(s) - self._pad_pos)
        if k > 0:
            seg = out[start:start + k] + s[self._pad_pos:self._pad_pos + k] * np.float32(self.pad_level * self.master)
            out[start:start + k] = np.clip(seg, -1, 1)
            self._pad_pos += k
        if self._pad_pos >= len(s): self._pad = -1

    def render(self, frames: int) -> np.ndarray:
        """Next `frames` mono samples (float32, -1...1). Called from the audio thread; the same code renders offline."""
        out = np.zeros(frames, dtype=np.float32)
        if self.jb_playing and self.jb_tune is not None:
            return self._render_jukebox(out)
        done = 0
        target = self.target_gains()
        master = np.float32(self.master)
        while done < frames:
            want = frames - done
            if not self.playing:
                self._pad_mix(out, done, want)
                self.peak[4] = max(self.peak[4], float(np.abs(out[done:done + want]).max()))
                break
            p = self.pos
            if p >= TOTAL:
                if self.loop: p = 0
                else:
                    self.playing, self.pos = False, 0
                    continue
            block, local = divmod(p, BLOCK)
            limit = want
            hp, hd = self.hit_pos, self.hit_pad
            if self.take_on and len(hp):
                if self._hit_serial != self._seen_serial or p != self._last_pos:
                    self._next_hit, self._seen_serial = int(np.searchsorted(hp, p, side='left')), self._hit_serial
                while self._next_hit < len(hp) and hp[self._next_hit] <= p:
                    self._pad, self._pad_pos = int(hd[self._next_hit]), 0
                    self._next_hit += 1
                if self._next_hit < len(hp): limit = int(hp[self._next_hit]) - p
            n = min(want, BLOCK - local, TOTAL - p, limit)
            spec, act = ARRANGEMENT[block], self.active
            v0 = act['seq0'] if spec[0] == 'seq' else (act[spec[0]] if spec[0] else None)
            v1 = act['seq1'] if spec[1] == 'seq' else (act[spec[1]] if spec[1] else None)
            v2 = act[spec[2]] if spec[2] else None
            drums = act['drum'] if spec[3] == 'refrain' else (act['verse'] if spec[3] == 'verse' else None)
            seg = np.zeros(n, dtype=np.float32)
            ramp = np.minimum(1.0, n / (0.01 * SAMPLE_RATE))
            for i, a in enumerate((v0, v1, v2, drums)):
                g0 = self._cur[i]
                g1 = g0 + (target[i] - g0) * ramp
                self._cur[i] = g1
                if a is None or (g0 == 0 and g1 == 0): continue
                chunk = a[local:local + n].astype(np.float32) * SCALE
                self.peak[i] = max(self.peak[i], float(np.abs(chunk).max()) * max(g0, g1))
                seg += chunk * (np.linspace(g0, g1, n, dtype=np.float32) if g0 != g1 else np.float32(g1))
            out[done:done + n] = seg * master
            np.clip(out[done:done + n], -1, 1, out=out[done:done + n])
            self._pad_mix(out, done, n)
            self.peak[4] = max(self.peak[4], float(np.abs(out[done:done + n]).max()))
            self.pos = p + n
            self._last_pos = p + n
            done += n
        return out

    # ---- jukebox -------------------------------------------------------------------------------------------------------
    def jukebox_play(self, index: int) -> None:
        t = self.tunes[index]
        self.jb_tune = read_wav(os.path.join(self.tune_dir, 'tune_%02d.wav' % t['n']))
        self.jb_index, self.jb_pos = index, 0
        self.playing = False
        self.jb_playing = True

    def jukebox_stop(self) -> None:
        self.jb_playing = False

    def _render_jukebox(self, out: np.ndarray) -> np.ndarray:
        tune, n, done = self.jb_tune, len(out), 0
        while done < n and self.jb_playing:
            k = min(n - done, len(tune) - self.jb_pos)
            out[done:done + k] = tune[self.jb_pos:self.jb_pos + k].astype(np.float32) * SCALE * np.float32(self.master)
            self.peak[4] = max(self.peak[4], float(np.abs(out[done:done + k]).max()) if k else 0.0)
            self.jb_pos += k
            done += k
            if self.jb_pos >= len(tune):
                if self.jb_loop: self.jb_pos = 0
                elif self.jb_autonext and self.jb_index + 1 < len(self.tunes): self.jukebox_play(self.jb_index + 1); tune = self.jb_tune
                else: self.jb_playing = False
        return out

    # ---- offline -------------------------------------------------------------------------------------------------------
    def render_song(self) -> np.ndarray:
        """The whole 2:02 song once, from the start (used by the tests and for comparisons with the macOS app)."""
        self.pos, self.playing, self.loop, self.jb_playing = 0, True, False, False
        self._cur = list(self.target_gains())
        chunks, left = [], TOTAL
        while left > 0:
            n = min(4096, left)
            chunks.append(self.render(n)); left -= n
        self.playing = False
        return np.concatenate(chunks)
