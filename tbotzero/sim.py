"""Desktop simulator: the 320x170 screen in a scaled window, same keys and engine as on the device.

    ./run-sim.sh                                     window (scale 3), audio via sounddevice
    ./run-sim.sh --screenshot shot.png --keys "x x enter c c enter"     headless: press keys, save the screen, exit
Keys: arrows or F/Z/X/C, Enter, Esc (hold 2 s = quit), Space, Tab, 1-4, letters.
"""
import argparse
import os
import sys
import time

from . import screen as S
from .app import App
from .engine import Engine
from .keys import translate

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY_NAMES = {'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right', 'return': 'enter', 'enter': 'enter',
             'escape': 'esc', 'esc': 'esc', 'space': 'space', 'tab': 'tab', 'backspace': 'backspace'}


def send(app: App, name: str, char: str) -> None:
    ev = translate(name, char, app.text_mode)
    if ev: app.handle(*ev)


def open_audio(engine: Engine):
    import sounddevice as sd

    def callback(out, frames, t, status):
        out[:, 0] = engine.render(frames)

    stream = sd.OutputStream(samplerate=24000, channels=1, dtype='float32', blocksize=1024, callback=callback)
    stream.start()
    return stream


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--assets', default=os.path.join(HERE, 'assets'))
    ap.add_argument('--scale', type=int, default=3)
    ap.add_argument('--no-audio', action='store_true')
    ap.add_argument('--screenshot', help='headless: apply --keys, save the screen (scaled) as PNG and exit')
    ap.add_argument('--keys', default='', help='space separated key names or characters, e.g. "x enter c enter 2"')
    ap.add_argument('--advance', type=float, default=0.0, help='headless: let the song run this many seconds before the screenshot')
    a = ap.parse_args()
    if a.screenshot:
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
    import pygame
    pygame.init()
    engine = Engine(a.assets)
    app = App(engine)
    for token in a.keys.split():
        name = KEY_NAMES.get(token.lower(), '')
        send(app, name, '' if name else token)
    if a.advance:
        engine.render(int(a.advance * 24000))
    surface = pygame.Surface((S.WIDTH, S.HEIGHT))
    renderer = S.Renderer()

    def paint() -> None:
        scr = S.Screen()
        app.draw(scr)
        renderer.draw(scr, surface)

    if a.screenshot:
        paint()
        pygame.image.save(pygame.transform.scale(surface, (S.WIDTH * a.scale, S.HEIGHT * a.scale)), a.screenshot)
        return 0

    window = pygame.display.set_mode((S.WIDTH * a.scale, S.HEIGHT * a.scale))
    pygame.display.set_caption('TBOT Composer Zero (simulator)')
    pygame.key.set_repeat(300, 70)
    stream = None if a.no_audio else open_audio(engine)
    clock = pygame.time.Clock()
    esc_down = None
    try:
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    return 0
                if ev.type == pygame.KEYDOWN:
                    name = KEY_NAMES.get(pygame.key.name(ev.key), '')
                    if name == 'esc' and esc_down is None: esc_down = time.monotonic()
                    send(app, name, ev.unicode if not name else '')
                elif ev.type == pygame.KEYUP and ev.key == pygame.K_ESCAPE:
                    esc_down = None
            if esc_down and time.monotonic() - esc_down > 2.0:
                return 0
            app.tick()
            paint()
            pygame.transform.scale(surface, window.get_size(), window)
            pygame.display.flip()
            clock.tick(30)
    finally:
        app.save_state()
        if stream: stream.stop()


if __name__ == '__main__':
    sys.exit(main())
