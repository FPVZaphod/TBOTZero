#!/usr/bin/env python3
"""Builds dist/tbotzero_<version>-<revision>_arm64.deb (CardputerZero Store layout) - pure Python, no dpkg-deb needed.

    python3 scripts/build_deb.py                    # version from app-builder.json, revision 1
    TBOT_REVISION=2 python3 scripts/build_deb.py

The music in assets/ is not in git: build it first with scripts/make_assets.py.
Contents (all root:root; every path is allowed by the store's install-path policy):
  /usr/share/APPLaunch/apps/tbotzero/       tbotzero/*.py (the app), assets/ (stems, pads, jukebox songs)
  /usr/share/APPLaunch/bin/tbotzero         launcher wrapper (the "Exec" of the desktop file)
  /usr/share/APPLaunch/applications/tbotzero.desktop + share/images/tbotzero.png
  /usr/share/doc/tbotzero/                  copyright (licenses and notices), changelog
Check:  dpkg-deb -I dist/*.deb ; dpkg-deb -c dist/*.deb ; dpkg --dry-run -i dist/*.deb
"""
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META = json.loads((ROOT / "app-builder.json").read_text(encoding="utf-8"))
PKG = META["package_name"]
APP = f"usr/share/APPLaunch/apps/{PKG}"
ARCH = "arm64"
AUTHOR = META["store"]["author"]
MAINTAINER = f"{AUTHOR['display_name']} <{AUTHOR['github']}@users.noreply.github.com>"
DEPENDS = "python3 (>= 3.9), python3-pygame, python3-numpy, pulseaudio-utils, fonts-dejavu-core"
DESCRIPTION = """Song builder from the C64 game To Be on Top (unofficial fan project)
 Put a song together from the parts of the C64 game To Be on Top (Rainbow Arts,
 1987, music by Chris Hulsbeck): bass, accompaniment, melody, sequence and drums
 with four synthesizer sounds, live sample pads with recording, and a jukebox
 with the songs of the game. Unofficial, not affiliated with Rainbow Arts or
 Chris Hulsbeck; the music and samples belong to their respective owners."""
ASSET_DIRS = {"stems": ".wav", "pads": ".wav", "tunes": (".wav", ".json")}


def sh(*cmd):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True).stdout.strip()


def committed():
    return bool(sh("git", "rev-parse", "--show-toplevel") == str(ROOT) and not sh("git", "status", "--porcelain"))


def version():
    """<app version>-<revision>; "+dirty" marks a state that is not committed: never publish such a file."""
    ver = f"{META['version']}-{os.environ.get('TBOT_REVISION', '1')}"
    return ver if committed() else ver + "+dirty"


def epoch():
    if os.environ.get("SOURCE_DATE_EPOCH"):
        return int(os.environ["SOURCE_DATE_EPOCH"])
    ts = sh("git", "log", "-1", "--format=%ct") if committed() else ""
    return int(ts) if ts.isdigit() else int(time.time())


def paragraph(text):
    return "".join(f" {line}\n" if line.strip() else " .\n" for line in text.strip().splitlines())


def copyright_text():
    mit = (ROOT / "LICENSE").read_text(encoding="utf-8").split("\n\nThis license covers")[0]
    return (
        "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n"
        f"Upstream-Name: {META['app_name']}\nSource: {META['store']['source_repo']}\n\n"
        f"Files: *\nCopyright: 2026 {AUTHOR['display_name']}\nLicense: MIT\n\n"
        f"Files: {APP}/assets/*\n"
        "Copyright: the respective owners of the C64 game \"To Be on Top\" (Rainbow Arts, 1987)\n"
        "License: other\n"
        "Comment:\n" + paragraph(
            "Music by Chris Huelsbeck, with the digitized drum and pad samples of the game,\n"
            "rendered from the game into short loops. These files are NOT covered by the\n"
            "MIT license of the program code and belong to their respective owners.\n\n"
            "This is an unofficial fan project. It is not affiliated with or endorsed by\n"
            "Rainbow Arts or Chris Huelsbeck.") + "\n"
        "License: MIT\n" + paragraph(mit)
    ).encode()


def collect():
    """[(destination without leading slash, content, mode)]"""
    files = []
    for py in sorted((ROOT / "tbotzero").glob("*.py")):
        files.append((f"{APP}/tbotzero/{py.name}", py.read_bytes(), 0o644))
    assets = ROOT / "assets"
    for sub, ext in ASSET_DIRS.items():
        found = sorted(p for p in (assets / sub).glob("*") if p.suffix in ((ext,) if isinstance(ext, str) else ext))
        if not found:
            sys.exit(f"assets/{sub} is empty: run .venv/bin/python scripts/make_assets.py")
        files += [(f"{APP}/assets/{sub}/{p.name}", p.read_bytes(), 0o644) for p in found]
    if sum(1 for f in files if "/assets/stems/" in f[0]) != 336:
        sys.exit("assets/stems: expected 336 stems")
    files += [
        (f"usr/share/APPLaunch/bin/{META['bin_name']}", (ROOT / "launcher" / "run-tbotzero.sh").read_bytes(), 0o755),
        (f"usr/share/APPLaunch/applications/{PKG}.desktop", (ROOT / "launcher" / "tbotzero.desktop").read_bytes(), 0o644),
        (f"usr/share/APPLaunch/share/images/{PKG}.png", (ROOT / "launcher" / "tbotzero.png").read_bytes(), 0o644),
        (f"usr/share/doc/{PKG}/copyright", copyright_text(), 0o644),
    ]
    return files


def changelog(ver, ts):
    date = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(ts))
    commit = sh("git", "rev-parse", "--short", "HEAD") if committed() else "uncommitted"
    text = f"{PKG} ({ver}) unstable; urgency=low\n\n  * Package built from {commit}.\n\n -- {MAINTAINER}  {date}\n"
    return gzip.compress(text.encode(), 9, mtime=0)


def tar_gz(entries, ts):
    """entries: [(name, kind, mode, data)] -> gzip compressed tar, everything root:root."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=ts, compresslevel=6) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tf:
            for name, kind, mode, data in entries:
                ti = tarfile.TarInfo(name)
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = "root"
                ti.mtime = ts
                ti.mode = mode
                if kind == "dir":
                    ti.type = tarfile.DIRTYPE
                    tf.addfile(ti)
                else:
                    ti.size = len(data)
                    tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def ar(members, ts):
    out = b"!<arch>\n"
    for name, data in members:
        out += (f"{name:<16}{ts:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n").encode()
        out += data + (b"\n" if len(data) % 2 else b"")
    return out


def main():
    ver, ts = version(), epoch()
    files = collect()
    files.append((f"usr/share/doc/{PKG}/changelog.gz", changelog(ver, ts), 0o644))

    dirs = sorted({"/".join(f[0].split("/")[:i]) for f in files for i in range(1, len(f[0].split("/")))})
    data_entries = [(f"./{d}/", "dir", 0o755, b"") for d in dirs] + [(f"./{n}", "file", m, d) for n, d, m in files]
    data_tar = tar_gz(data_entries, ts)

    size_kib = (sum(len(d) for _, d, _ in files) + 1023) // 1024
    control = (f"Package: {PKG}\nVersion: {ver}\nSection: sound\nPriority: optional\nArchitecture: {ARCH}\n"
               f"Depends: {DEPENDS}\nInstalled-Size: {size_kib}\nMaintainer: {MAINTAINER}\n"
               f"Homepage: {META['store']['source_repo']}\nDescription: {DESCRIPTION}\n").encode()
    md5 = "".join(f"{hashlib.md5(d).hexdigest()}  {n}\n" for n, d, _ in files).encode()
    ctl_entries = [("./", "dir", 0o755, b""), ("./control", "file", 0o644, control),
                   ("./md5sums", "file", 0o644, md5),
                   ("./postinst", "file", 0o755, (ROOT / "packaging/debian/postinst").read_bytes())]

    deb = ar([("debian-binary", b"2.0\n"), ("control.tar.gz", tar_gz(ctl_entries, ts)), ("data.tar.gz", data_tar)], ts)
    out = ROOT / "dist" / f"{PKG}_{ver}_{ARCH}.deb"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(deb)
    print(out, f"({len(deb) / 1048576:.1f} MiB, {len(files)} files, version {ver})")
    if ver.endswith("+dirty"):
        print("NOTE: not committed - commit before building the file you publish.", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
