"""Key handling. In navigation mode F/Z/X/C work as arrows without FN (an inverted T on the CardputerZero keyboard);
while a text is typed (a song name, a song code) they are ordinary letters. Real arrow keys (FN) always work."""

NAV_ARROWS = {'f': 'up', 'x': 'down', 'z': 'left', 'c': 'right'}
SPECIAL = {'up', 'down', 'left', 'right', 'enter', 'esc', 'space', 'tab', 'backspace'}


def translate(name: str, char: str, text_mode: bool):
    """name: key name ('up', 'enter', ... or ''), char: typed character or ''.  -> (event, char) or None."""
    if name in SPECIAL and not (text_mode and name == 'space'):
        return name, ''
    if text_mode:
        c = ' ' if name == 'space' else char
        return ('char', c) if c and c.isprintable() else None
    c = char.lower()
    if c in NAV_ARROWS: return NAV_ARROWS[c], ''
    return ('char', c) if c else None
