"""Converts the rendered music of the C64-Games project to 24 kHz mono 16-bit WAV for the small device.

Source (single source of truth): ../../C64-Games/export/{stems,pads,jukebox}  (made by analysis/make_stems.py, make_drums.py, make_pads.py, make_jukebox.py)
Target: assets/stems, assets/pads, assets/tunes
24 kHz keeps every stem exactly 183 862 samples (half of the 367 724 samples at 48 kHz), so the block grid stays sample-exact.
Needs macOS `afconvert` (the files are converted on the Mac, not on the device). Usage: python scripts/make_assets.py
"""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.environ.get('TBOT_C64', os.path.normpath(os.path.join(ROOT, '..', '..', 'C64-Games', 'export')))
DST = os.path.join(ROOT, 'assets')


def convert(job):
    src, dst = job
    subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@24000', '-c', '1', src, dst], check=True)


def main():
    jobs = []
    for sub, out in (('stems', 'stems'), ('pads', 'pads'), ('jukebox', 'tunes')):
        os.makedirs(os.path.join(DST, out), exist_ok=True)
        for f in sorted(os.listdir(os.path.join(SRC, sub))):
            if f.endswith('.wav'):
                jobs.append((os.path.join(SRC, sub, f), os.path.join(DST, out, f)))
    with ThreadPoolExecutor(8) as ex: list(ex.map(convert, jobs))
    shutil.copy(os.path.join(SRC, 'jukebox', 'tunes.json'), os.path.join(DST, 'tunes', 'tunes.json'))
    size = sum(os.path.getsize(j[1]) for j in jobs)
    print('%d files converted, %.0f MB' % (len(jobs), size / 1e6))


if __name__ == '__main__':
    sys.exit(main())
