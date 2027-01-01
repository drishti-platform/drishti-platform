#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The upgrade proof's copy must never reach the stack it was taken from: its ports are moved to 28xxx in every settings file, then everything that came from the
snapshot is read again and a file that still names one of the old ports stops the proof before anything starts.

    upgrade_ports.py COPY      rc 0 = nothing names them; rc 1 = the files that do (names only, never a line: they may hold secrets)

A settings file (envs, home/config, the application's distribution, and every ini, yaml, env and properties file of the data and the application) is rewritten and may
not hold the number at all. Every other text file of the data and the application may not hold it as a port (":18480", "port = 18480"): a bare number there is a figure.
Binary files are not read. Standard library only."""
from __future__ import annotations

import re
import sys
from pathlib import Path

PORTS = {"18480": "28480", "18791": "28791", "18792": "28792", "17480": "27480"}
NUMBER = "|".join(PORTS)
BARE = re.compile(rf"(?<!\d)(?<!\d\.)({NUMBER})(?!\d)(?!\.\d)")
AS_PORT = re.compile(rf"(?i)(?::|port[\w.\-\"']*\s*[=:]?\s*[\"']?)({NUMBER})(?!\d)(?!\.\d)")
SETTINGS_SUFFIX = {".ini", ".yaml", ".yml", ".env", ".properties", ".conf", ".toml"}
ROOTS = ("envs", "apps", "home/config", "home/data")
SETTINGS_DIRS = ("envs", "home/config", "apps/banking/distribution")
#: not read for a port (settings files there are still moved and checked): what a server re-makes from its packages at start (the modules' unpacked files), the audit history (its file names carry the writing node's
#: port), and prose (.md: guides name example addresses); none of them is a setting a started copy reads to reach another node
NOT_READ = re.compile(r"(^|/)data/cache/modules/|(^|/)data/console/module-parts/|(^|/)data/fstore/items/audit/|\.md$")


def files(copy: Path):
    for root in ROOTS:
        for f in sorted((copy / root).rglob("*")):
            if f.is_file() and not f.is_symlink():
                with f.open("rb") as h:
                    if b"\0" not in h.read(8192):
                        rel = f.relative_to(copy).as_posix()
                        yield f, rel, f.suffix in SETTINGS_SUFFIX or any(rel.startswith(d + "/") for d in SETTINGS_DIRS)


def move(copy: Path) -> None:
    for f, _, settings in files(copy):
        if settings:
            text = f.read_bytes().decode("utf-8", "surrogateescape")
            new = BARE.sub(lambda m: PORTS[m[1]], text)
            if new != text:
                f.write_bytes(new.encode("utf-8", "surrogateescape"))


def naming(copy: Path) -> list[str]:
    out = []
    for f, rel, settings in files(copy):
        if NOT_READ.search(rel) and not settings:               # a settings file is checked wherever it is; it was rewritten by move()
            continue
        rx = BARE if settings else AS_PORT
        with f.open(encoding="utf-8", errors="replace") as h:
            if any(rx.search(line) for line in h):
                out.append(rel)
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not Path(argv[0]).is_dir():
        print(__doc__)
        return 2
    copy = Path(argv[0])
    move(copy)
    bad = naming(copy)
    for x in bad:
        print(f"names a port of the copied stack: {x}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
