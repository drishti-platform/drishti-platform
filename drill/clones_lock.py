# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The drill clones and a release that reads them (standard library only).

DRILL_ROOT holds DRILL-CLONES.txt: it says that the folders beside it are the drill clones of a release, and drill/chain.sh holds a shared lock on it while a
leg runs (each group its own, so legs run side by side). Whatever reads or moves those clones as a whole takes the lock alone and without waiting:
  - the release commands (python -m release ...) when their sources setting is that folder, or a folder of links into it: they say so and refuse to run
    while a leg runs, and hold the lock to their end, so no leg starts on clones a release is reading or moving;
    A leg that runs such a command itself (lists, rehearse: drill/room.py, DRILL_CLONES_HELD) holds them shared, as every leg does.
  - the rolling proof before it moves the clones to the heads on origin (drill/rolling.py update).
    python3 drill/clones_lock.py note DRILL_ROOT RELEASE     write the note (chain.sh, before the first leg)"""
from __future__ import annotations

import fcntl
import sys
from pathlib import Path

NAME = "DRILL-CLONES.txt"
NOTE = ("The folders beside this file are the drill clones of release {release} (detached clones of the frozen commits).\n"
        "drill/chain.sh holds a lock on this file while a leg runs. A release whose sources setting is this folder (or links into it) refuses to run\n"
        "while a leg runs, and no leg starts while such a release runs; the rolling proof does not move the clones while a leg runs.\n")


class Busy(Exception):
    """A leg runs on the clones (or a release holds them)."""


def note(root: Path, release: str) -> Path:
    f = root / NAME
    if not f.is_file():
        f.write_text(NOTE.format(release=release), encoding="utf-8")
    return f


def drill_root_of(sources: Path) -> Path | None:
    """The drill folder the sources are (DRILL-CLONES.txt in it), or whose clones its folders link to; None for clones of the release's own."""
    sources = Path(sources).expanduser()
    if (sources / NAME).is_file():
        return sources.resolve()
    for c in sorted(sources.iterdir()) if sources.is_dir() else []:
        r = c.resolve()
        if r.is_dir() and (r.parent / NAME).is_file():
            return r.parent
    return None


def hold(root: Path, what: str, shared: bool = False):
    """The lock on <root>/DRILL-CLONES.txt, alone (shared: beside the legs' own), now or never. Returns the open file (keep it: the lock lasts until it is closed); Busy names the holder."""
    f = (root / NAME).open("a")
    try:
        fcntl.flock(f, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        raise Busy(f"a drill leg runs on the clones in {root} (or a release holds them): {what} neither reads nor moves them now; "
                   f"go on once it ended (drill/chain.sh holds {root / NAME} while a leg runs)") from None
    return f


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "note":
        note(Path(sys.argv[2]), sys.argv[3])
        sys.exit(0)
    print(__doc__.splitlines()[-1].strip(), file=sys.stderr)
    sys.exit(3)
