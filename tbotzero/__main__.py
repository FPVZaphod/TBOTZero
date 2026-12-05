"""Entry point on the device: python3 -m tbotzero  (started by the launcher through run-tbotzero.sh).

Hold Esc for 2 s to leave. SIGUSR1 writes the screen to /tmp/tbotzero-screen.png (./deploy.sh shot).
"""
import os
import queue
import signal
import sys
import time

HOLD_EXIT_SECS = 2.0
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
    os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
    import pygame

    from . import screen as S
    from .app import App
    from .audio import AudioOut
    from .device import EvdevKeys, FbDisplay
    from .engine import Engine
    from .sim import send

    pygame.display.init()
    pygame.font.init()
    engine = Engine(os.environ.get('TBOTZERO_ASSETS') or os.path.join(HERE, 'assets'))
    app = App(engine)
    display = FbDisplay((S.WIDTH, S.HEIGHT))
    events: 'queue.Queue' = queue.Queue()
    keys = EvdevKeys(events)
    keys.start()
    audio = AudioOut(engine)
    audio.start()
    print('audio: %s %s' % (audio.backend, audio.error), flush=True)

    canvas = pygame.Surface((S.WIDTH, S.HEIGHT))
    renderer = S.Renderer()
    state = {'running': True, 'shot': False}
    signal.signal(signal.SIGUSR1, lambda *_: state.update(shot=True))
    for sig in (signal.SIGTERM, signal.SIGINT):                       # the launcher ends the app: save and release
        signal.signal(sig, lambda *_: state.update(running=False))
    esc_down = None
    try:
        while state['running']:
            started = time.monotonic()
            while not events.empty():
                name, char, pressed = events.get()
                if name == 'esc':
                    esc_down = time.monotonic() if pressed else None
                    if pressed and not app.text_mode and not app.editing: app.say('Hold Esc for 2 s to exit')
                if pressed: send(app, name, char)
            if esc_down and time.monotonic() - esc_down >= HOLD_EXIT_SECS:
                break
            if keys.error: app.say(keys.error, 1.0)
            app.tick()
            scr = S.Screen()
            app.draw(scr)
            renderer.draw(scr, canvas)
            display.show(canvas)
            if state['shot']:
                state['shot'] = False
                pygame.image.save(canvas, '/tmp/tbotzero-screen.png')
            time.sleep(max(0.0, 1 / 20 - (time.monotonic() - started)))
    finally:
        app.save_state()
        audio.stop()
        display.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
