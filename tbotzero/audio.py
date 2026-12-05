"""Audio output of the engine.

On the CardputerZero the speaker (ES8389) is the default sink of PipeWire, while plain ALSA "default" is HDMI. So the first
choice is a pipe into `pacat`; without a sound server it is PortAudio (python3-sounddevice), else a pipe into `aplay`.

TBOTZERO_AUDIO=pulse|sounddevice|aplay forces a backend, TBOTZERO_ALSA_DEVICE selects the ALSA device (aplay, sounddevice),
TBOTZERO_APLAY replaces the pipe command (tests).
"""
import os
import shlex
import shutil
import subprocess
import threading
import time

import numpy as np

from .arrangement import SAMPLE_RATE

BLOCKSIZE = 1024                                    # 43 ms
SPEAKER_CARD = 'ES8389Audio'                        # ALSA name of the built-in speaker


def pulse_available() -> bool:
    runtime = os.environ.get('XDG_RUNTIME_DIR', '')
    return bool(shutil.which('pacat')) and bool(runtime) and os.path.exists(os.path.join(runtime, 'pulse', 'native'))


def pacat_command() -> list:
    return ['pacat', '--raw', '--format=s16le', '--rate=%d' % SAMPLE_RATE, '--channels=1', '--latency-msec=80',
            '--client-name=TBOTZero']


def aplay_command() -> list:
    args = ['aplay', '-q', '-t', 'raw', '-f', 'S16_LE', '-r', str(SAMPLE_RATE), '-c', '1', '--buffer-time=120000']
    device = os.environ.get('TBOTZERO_ALSA_DEVICE')
    if not device and os.path.exists('/proc/asound/' + SPEAKER_CARD): device = 'plughw:CARD=' + SPEAKER_CARD
    return args + (['-D', device] if device else [])


class AudioOut:
    def __init__(self, engine) -> None:
        self.engine = engine
        self.backend = ''
        self.error = ''
        self._stream = None
        self._proc = None
        self._thread = None
        self._running = False

    def start(self) -> None:
        wanted = os.environ.get('TBOTZERO_AUDIO')
        if wanted == 'aplay':
            self._start_pipe('aplay', aplay_command())
        elif wanted == 'pulse' or (not wanted and pulse_available()):
            self._start_pipe('pulse', pacat_command())
        else:
            try:
                self._start_sounddevice()
            except Exception as e:                  # missing module or device: fall back
                self.error = 'sounddevice: %s' % e
                self._start_pipe('aplay', aplay_command())

    def _start_sounddevice(self) -> None:
        import sounddevice as sd

        def callback(out, frames, t, status):
            out[:, 0] = self.engine.render(frames)

        device = os.environ.get('TBOTZERO_ALSA_DEVICE') or None
        self._stream = sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype='float32', blocksize=BLOCKSIZE,
                                       callback=callback, device=device)
        self._stream.start()
        self.backend = 'sounddevice'

    def _start_pipe(self, backend: str, args: list) -> None:
        cmd = os.environ.get('TBOTZERO_APLAY')
        if cmd: args = shlex.split(cmd)
        self._proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, bufsize=0)
        try:                                        # a small pipe: otherwise the default 64 KB would add 1.4 s of delay
            import fcntl
            fcntl.fcntl(self._proc.stdin.fileno(), 1031, 4096)        # F_SETPIPE_SZ (Linux)
        except (ImportError, OSError):
            pass
        self._running = True
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        self.backend = backend

    def _pump(self) -> None:
        written, t0 = 0, time.monotonic()
        try:
            while self._running:
                y = self.engine.render(BLOCKSIZE)
                self._proc.stdin.write((np.clip(y, -1, 1) * 32767).astype('<i2').tobytes())
                written += BLOCKSIZE
                ahead = written / SAMPLE_RATE - (time.monotonic() - t0)
                if ahead > 0.12: time.sleep(ahead - 0.12)             # never more than 120 ms ahead of the clock
        except (BrokenPipeError, OSError, ValueError) as e:
            self.error = '%s: %s' % (self.backend, e)

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        if self._thread is not None:
            self._thread.join(1.0)
        if self._proc is not None:
            try:
                self._proc.stdin.close()
                self._proc.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                self._proc.kill()
