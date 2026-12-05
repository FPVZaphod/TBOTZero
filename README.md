# TBOT Composer Zero

The song builder of the C64 game **To Be on Top** (Rainbow Arts, 1987, music by Chris Hülsbeck) for the
**M5Stack CardputerZero** (320x170, Debian 13).

> Unofficial fan project. It is not affiliated with or endorsed by Rainbow Arts or Chris Hülsbeck.
> The code is MIT licensed; the music and the samples belong to their respective owners and are not part of this
> repository (the store package contains them).

![composer](screenshot/01-composer.png) ![live](screenshot/02-live.png)
![jukebox](screenshot/03-jukebox.png) ![songs](screenshot/04-songs.png)

## What it does

- **Composer:** bass, accompaniment, melody, sequence and drums, 16 parts each (`0`-`F`), four synthesizer sounds
  (`A`-`D`) per voice as on the friend's synthesizer in the game. Level, mute, solo and level meters per track.
  The song runs 2:02 and loops; the top line jumps to any of its 16 blocks.
- **Live:** the five sample pads of the Rainbow-TV studio on the arrow keys and Space, as with the joystick in the
  game. Record them while the song plays, snapped to the beat (eighths, sixteenths, quarters or free).
- **Jukebox:** the ten songs of the game's Top-Ten list.
- **Songs:** save, load and delete songs on the device, or share them as a short text code (`TBOT-...`). Songs and
  codes are compatible with the TBOT Composer app for iPhone, iPad and Mac.

## Keys

In navigation, **F Z X C** are the arrows (up, left, down, right) without `Fn`; while you type a name they are letters.
Everywhere: `Tab` or `1`-`4` page, `P` play/stop, `0` back to the start, **hold `Esc` for 2 s to quit**.

| Page | Keys |
|---|---|
| 1 Composer | top line: left/right jumps by block, `Enter` to the start. Arrows choose a field, `Enter` edits it (left/right change it at once), `Enter`/`Esc` done, `Space` play, `M`/`S` mute/solo |
| 2 Live | arrows + `Space` = the joystick (5 pads), `R` record, `G` grid, `T` recording on/off, `K` (twice) clear, `-`/`=` pad level |
| 3 Jukebox | up/down song, `Enter`/`Space` play/stop, `L` loop |
| 4 Songs | `S` save (type a name), `Enter` load, `D` (twice) delete, `T` type a code, `V` show the code |

Settings and songs are kept in `~/.config/tbotzero/`.

## How it works

Every part was rendered once from the game into a short loop (24 kHz mono); the app mixes the loops of the current
selection in real time with numpy, exactly like the iOS/macOS app. Drawing is done with pygame straight into the
framebuffer (`/dev/fb0`), the keyboard is read from its evdev device, sound goes through PipeWire (`pacat`) to the
built-in speaker. About 50 MB of memory and a quarter of one CPU core while playing.

    tbotzero/   arrangement.py (song structure), songfile.py (song format), engine.py (mixer, pads, recording, jukebox),
                screen.py (45x10 characters), keys.py, app.py (pages and keys), device.py (framebuffer, keyboard),
                audio.py, sim.py (desktop simulator), __main__.py (entry point on the device)
    launcher/   launcher wrapper, desktop entry, icon
    scripts/    build_deb.py (store package), make_icon.py, make_assets.py, install.sh / check_device.sh (development)

## Development

    python3 -m venv .venv && .venv/bin/pip install -r requirements-sim.txt
    ./run-sim.sh                                   # simulator window on the desktop, with sound
    .venv/bin/python -m unittest discover -s tests
    TBOT_HOST=root@<device> ./deploy.sh check      # read-only check of the device; install / run / logs / uninstall
    python3 scripts/build_deb.py                   # dist/tbotzero_<version>-<revision>_arm64.deb

The simulator, the tests and the package need the music in `assets/`, which is not part of this repository.
