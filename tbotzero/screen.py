"""A 45 x 10 character screen drawn into the 320 x 170 pixels of the display (7 x 16 pixel cells)."""
import os

COLS, ROWS = 45, 10
WIDTH, HEIGHT = 320, 170
NORMAL, SEL, CUR, EDIT, EDITSEL, GREEN, RED, DIM = range(8)

BG = (62, 49, 162)            # C64 blue
FG = (165, 159, 244)
YELLOW = (255, 215, 90)
COLORS = {                     # attribute: (foreground, background or None)
    NORMAL: (FG, None), SEL: (BG, FG), CUR: (YELLOW, None), EDIT: (BG, YELLOW), EDITSEL: (YELLOW, BG),
    GREEN: ((155, 224, 155), None), RED: ((255, 138, 138), None), DIM: ((120, 110, 215), None),
}
FONTS = ('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', '/System/Library/Fonts/Menlo.ttc')


class Screen:
    def __init__(self):
        self.cells = [[(' ', NORMAL) for _ in range(COLS)] for _ in range(ROWS)]

    def put(self, row: int, col: int, text: str, attr: int = NORMAL) -> int:
        for i, ch in enumerate(text):
            if 0 <= row < ROWS and 0 <= col + i < COLS: self.cells[row][col + i] = (ch, attr)
        return col + len(text)

    def line(self, row: int) -> str:
        return ''.join(c for c, _ in self.cells[row]).rstrip()

    def attrs(self, row: int):
        return [a for _, a in self.cells[row]]


class Renderer:
    def __init__(self):
        import pygame
        self.pg = pygame
        pygame.font.init()
        path = next((p for p in FONTS if os.path.exists(p)), None) or pygame.font.match_font('dejavusansmono,menlo,consolas,couriernew')
        size = 13
        self.font = pygame.font.Font(path, size)
        while size > 8 and self.font.size('M')[0] > 7:                 # a cell is 7 pixels wide
            size -= 1
            self.font = pygame.font.Font(path, size)
        self.cache = {}

    def draw(self, screen: Screen, surface) -> None:
        surface.fill(BG)
        for r in range(ROWS):
            for c in range(COLS):
                ch, attr = screen.cells[r][c]
                fg, bg = COLORS[attr]
                x, y = 2 + c * 7, 5 + r * 16
                if bg: surface.fill(bg, (x, y, 7, 16))
                if ch != ' ':
                    g = self.cache.get((ch, fg))
                    if g is None: g = self.cache[(ch, fg)] = self.font.render(ch, True, fg)
                    surface.blit(g, (x, y + 1))
