"""The song format shared with the iOS/macOS app (15 bytes, version 2 appends pad hits) and its text code "TBOT-...".

Layout (see TBOTComposer/Sources/TBOTComposer/SongFile.swift):
  "T" "B" version | bass accomp melody sequence drums (0-15) | sounds (v0 | v1<<2 | v2<<4) | gains % x4 | master % | flags (muted bits 0-3, solo bits 4-7)
  version 2: count (u16 big-endian), then count x u16: frame << 3 | pad   (frame 0...6143, pad 0...4)
"""
import base64
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .arrangement import FRAMES_IN_SONG, PADS

MAX_HITS = 4096
PREFIX = 'TBOT-'


@dataclass
class Song:
    selection: List[int] = field(default_factory=lambda: [3, 5, 7, 4, 2])
    sounds: List[int] = field(default_factory=lambda: [0, 0, 0])
    gains: List[float] = field(default_factory=lambda: [1.0, 1.0, 1.0, 0.6])
    master: float = 0.9
    muted: List[bool] = field(default_factory=lambda: [False] * 4)
    solo: List[bool] = field(default_factory=lambda: [False] * 4)
    hits: List[Tuple[int, int]] = field(default_factory=list)          # (frame, pad)

    def encode(self) -> bytes:
        hits = sorted(self.hits)[:MAX_HITS]
        b = bytearray(b'TB')
        b.append(2 if hits else 1)
        b += bytes(self.selection)
        b.append(self.sounds[0] | self.sounds[1] << 2 | self.sounds[2] << 4)
        b += bytes(min(255, max(0, int(round(g * 100)))) for g in self.gains)
        b.append(min(255, max(0, int(round(self.master * 100)))))
        f = 0
        for i in range(4):
            if self.muted[i]: f |= 1 << i
            if self.solo[i]: f |= 1 << (4 + i)
        b.append(f)
        if hits:
            b += len(hits).to_bytes(2, 'big')
            for frame, pad in hits: b += ((frame << 3) | pad).to_bytes(2, 'big')
        return bytes(b)

    @staticmethod
    def decode(d: bytes) -> Optional['Song']:
        if len(d) < 15 or d[0:2] != b'TB' or d[2] not in (1, 2): return None
        sel = list(d[3:8])
        if any(x > 15 for x in sel) or d[8] >= 64: return None
        hits: List[Tuple[int, int]] = []
        if d[2] == 2:
            if len(d) < 17: return None
            n = int.from_bytes(d[15:17], 'big')
            if n > MAX_HITS or len(d) != 17 + 2 * n: return None
            for i in range(n):
                v = int.from_bytes(d[17 + 2 * i:19 + 2 * i], 'big')
                if v >> 3 >= FRAMES_IN_SONG or (v & 7) >= len(PADS): return None
                hits.append((v >> 3, v & 7))
        elif len(d) != 15:
            return None
        f = d[14]
        return Song(sel, [d[8] & 3, d[8] >> 2 & 3, d[8] >> 4 & 3], [min(x / 100, 1.5) for x in d[9:13]], min(d[13] / 100, 1.0),
                    [bool(f >> i & 1) for i in range(4)], [bool(f >> (4 + i) & 1) for i in range(4)], hits)

    @property
    def code(self) -> str:
        return PREFIX + base64.urlsafe_b64encode(self.encode()).decode().rstrip('=')

    @staticmethod
    def from_code(text: str) -> Optional['Song']:
        t = text.strip()
        if not t.upper().startswith(PREFIX): return None
        t = t[len(PREFIX):]
        try:
            return Song.decode(base64.urlsafe_b64decode(t + '=' * (-len(t) % 4)))
        except Exception:
            return None
