"""Draws the app icon: assets-store/store-icon.png (256x256, store) and launcher/tbotzero.png (100x100, launcher).

A beamed pair of notes above a small keyboard, on the C64 blue of the app. Drawn 4x larger and scaled down (anti-aliasing).
    .venv/bin/python scripts/make_icon.py
"""
import os

os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
import pygame

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BG, FG, DARK, GREEN = (62, 49, 162), (255, 255, 255), (40, 30, 110), (112, 210, 120)
S = 1024                                            # drawing size, 4 x 256


def draw() -> pygame.Surface:
    s = pygame.Surface((S, S))
    s.fill(BG)
    u = S / 32                                       # one grid unit
    r = lambda x, y, w, h: pygame.Rect(round(x * u), round(y * u), round(w * u), round(h * u))
    # notes: two heads, two stems, a thick beam
    for x in (9, 19):
        pygame.draw.ellipse(s, FG, r(x - 3.2, 12, 4.4, 3.4))
        pygame.draw.rect(s, FG, r(x, 4.5, 1.2, 9))
    pygame.draw.polygon(s, FG, [(9 * u, 4 * u), (20.2 * u, 4 * u), (20.2 * u, 6.6 * u), (9 * u, 6.6 * u)])
    # keyboard: frame, 8 white keys, black keys
    pygame.draw.rect(s, FG, r(4, 18, 24, 10), border_radius=round(u * 0.8))
    for i in range(1, 8):
        pygame.draw.rect(s, DARK, r(4 + i * 3 - 0.25, 18, 0.5, 10))
    for i in (1, 2, 4, 5, 6):
        pygame.draw.rect(s, DARK, r(4 + i * 3 - 0.9, 18, 1.8, 6))
    # two sparkles
    for cx, cy, k in ((26.5, 6.5, 1.0), (4.5, 7.5, 0.7)):
        pygame.draw.rect(s, GREEN, r(cx - 0.35 * k * 2, cy - 1.6 * k, 0.7 * k * 2, 3.2 * k))
        pygame.draw.rect(s, GREEN, r(cx - 1.6 * k, cy - 0.35 * k * 2, 3.2 * k, 0.7 * k * 2))
    return s


def main() -> None:
    pygame.init()
    big = draw()
    os.makedirs(os.path.join(ROOT, 'assets-store'), exist_ok=True)
    pygame.image.save(pygame.transform.smoothscale(big, (256, 256)), os.path.join(ROOT, 'assets-store', 'store-icon.png'))
    pygame.image.save(pygame.transform.smoothscale(big, (100, 100)), os.path.join(ROOT, 'launcher', 'tbotzero.png'))
    print('assets-store/store-icon.png, launcher/tbotzero.png')


if __name__ == '__main__':
    main()
