"""The song structure of the game's composer (builder routine at $31AB): 16 blocks of 2 steps = 8 pairs of identical blocks."""

SAMPLE_RATE = 24000
BLOCK = 183_862                      # samples per block (7.66 s); exactly half of the 367 724 samples at 48 kHz
BLOCKS = 16
TOTAL = BLOCK * BLOCKS               # 2:02 min
FRAMES_PER_BLOCK = 384               # player frames (1/50 s)
FRAMES_IN_SONG = FRAMES_PER_BLOCK * BLOCKS
SAMPLES_PER_FRAME = BLOCK / FRAMES_PER_BLOCK

# Table at $319B: drum pattern the verse blocks use for each drum choice.
VERSE_DRUM = [2, 0, 10, 0, 5, 2, 7, 10, 11, 0, 0, 12, 5, 7, 4, 15]

# (voice 0, voice 1, voice 2, drums, title); suffix "up" = transposed stem
_PAIRS = [
    ('seq',    None,     None,       None,     'INTRO'),
    ('seq',    'seq',    None,       'verse',  'VERSE'),
    ('bass',   'accomp', 'melody',   'refrain', 'CHORUS'),
    ('seq',    'seq',    None,       'verse',  'VERSE'),
    ('bass',   'accomp', 'melody',   'refrain', 'CHORUS'),
    ('bassup', 'accomp', 'melody',   'refrain', 'CHORUS HI'),
    ('bassup', 'accomp', 'melodyup', 'refrain', 'CHORUS HI'),
    ('bass',   'accomp', 'melodyup', 'refrain', 'CHORUS HI'),
]
ARRANGEMENT = [p for p in _PAIRS for _ in range(2)]

# Pads of the Rainbow-TV studio, in the order of pad_0 ... pad_4 (joystick fire, up, down, left, right)
PADS = [('BASS', 'FIRE'), ('CLAP', 'UP'), ('NINETEEN', 'DOWN'), ('SNR1', 'LEFT'), ('SNR2', 'RIGHT')]
