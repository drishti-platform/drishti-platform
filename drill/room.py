#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The clean room as a leg (release process R1): the release rehearsal (lists, dry run, check of the local zips, clean room) on the commits of the drill's clones,
built in DRILL_ROOM_DIR. The upgrade proof (drill/legs/upgrade.sh) reads that build.

    room.py run      the leg (drill/legs/cleanroom.sh): settings from the leg's environment
    room.py built    the clean room's build the upgrade proof upgrades to (drill/legs/upgrade.sh), or why there is none
    room.py check    what the two side legs need before they start, one line each (gate0 calls it)

The rehearsal is never put under heavy.sh: only its clean room takes a slot, through the rehearsal's own --heavy setting (HEAVY_DURING_DRILL=1, HEAVY_TIMEOUT=150m).
A slot around the whole rehearsal would end it at that slot's limit and lend the clean room the outer limit. The release commands run in a small environment of
their own: nothing of the drill's Maven, Python or DRILL_ settings reaches the dry run or the clean room.

Settings (drill.env): DRILL_RELEASE_INI (release/release.example.ini filled for this machine), DRILL_ROOM_RELEASE (the row of platform.yaml), DRILL_LIST_BRANCH,
DRILL_LIST_BRANCHES ("folder=branch ..."), DRILL_LIST_INDEX_BRANCH. Standard library only."""
from __future__ import annotations

import configparser
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clean import remove_tree  # noqa: E402  (the one removal of a work folder that may hold read-only parts)

UNPACKED = "IdeaProjects/drishti-platform"     # where drill/fresh_start.py unpacks the zip in its home
HEAVY_PREFIX = "env HEAVY_DURING_DRILL=1 HEAVY_TIMEOUT=150m"
PASSED = ("HOME", "USER", "LOGNAME", "PATH", "LANG", "TMPDIR", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "HEAVY_HOME", "HEAVY_SLOTS")


class Stop(Exception):
    pass


def heavy(env: dict) -> Path:
    cache = env.get("XDG_CACHE_HOME") or str(Path(env.get("HOME", str(Path.home()))) / ".cache")
    return Path(cache) / "drishti-lanes" / "heavy.sh"


def clean_env(env: dict) -> dict:
    out = {k: env[k] for k in PASSED if env.get(k)}
    held = {"DRILL_CLONES_HELD": env["DRILL_ROOT"]} if env.get("DRILL_ROOT") else {}      # this leg holds the clones (chain.sh)
    return {**out, **held, "HEAVY_DURING_DRILL": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def settings(env: dict) -> dict:
    f = Path(env.get("DRILL_RELEASE_INI") or "/nonexistent")
    if not f.is_file():
        raise Stop(f"no release settings file {f} (DRILL_RELEASE_INI): copy release/release.example.ini there and fill it")
    cp = configparser.ConfigParser()
    cp.read(f, encoding="utf-8")
    return {k: str(Path(v).expanduser()) if v.startswith("~") else v for k, v in cp["release"].items()} if cp.has_section("release") else {}


def index_of(env: dict) -> Path:
    index = Path(env.get("DRILL_ROOT") or "/nonexistent") / "drishti-platform"
    if not (index / "release" / "cli.py").is_file():
        raise Stop(f"no index checkout with release/ at {index}")
    return index


def commands(env: dict, room: Path) -> tuple[list[str], list[str]]:
    """(release lists, release rehearse): the two commands of the leg."""
    release = env.get("DRILL_ROOM_RELEASE") or env["DRILL_RELEASE"]
    base = [env.get("DRISHTI_PYTHON") or sys.executable, "-m", "release"]
    common = ["--release", release, "--settings", env["DRILL_RELEASE_INI"], "--work", str(room)]
    lists = [*base, "lists", *common, "--default-branch", env.get("DRILL_LIST_BRANCH") or "develop", "--out", str(room / "lists")]
    for b in env.get("DRILL_LIST_BRANCHES", "").split():
        lists += ["--branch", b]
    if env.get("DRILL_LIST_INDEX_BRANCH"):
        lists += ["--index-branch", env["DRILL_LIST_INDEX_BRANCH"]]
    rehearse = [*base, "rehearse", *common, "--heavy", f"{HEAVY_PREFIX} {heavy(env)}",
                "--shas", str(room / "lists" / "shas.txt"), "--cut", str(room / "lists" / "cut.txt")]
    return lists, rehearse


def moved(shas: str, root: Path) -> list[str]:
    """The listed commits that are not those of the drill's clones: the leg's key reads the clones, so the list must be them."""
    out, seen = [], 0
    for row in (x.split() for x in shas.splitlines() if x.strip() and not x.startswith("#")):
        clone = root / row[0]
        if not (clone / ".git").exists():
            continue
        seen += 1
        head = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head != row[3]:
            out.append(f"{row[0]}: the list has {row[3][:10]}, the drill's clone {head[:10]}")
    return out if seen else ["the list names no repository of the drill's clones"]


def empty(room: Path, bench: Path) -> None:
    """The last run's build goes (it holds read-only files); only ever a folder inside the bench scratch."""
    if bench.resolve() not in room.resolve().parents:
        raise Stop(f"DRILL_ROOM_DIR {room} is not inside DRILL_BENCH_ROOT {bench}: not removed")
    if room.exists():
        remove_tree(room)
    room.mkdir(parents=True)


def run(env: dict) -> int:
    settings(env)
    index, room = index_of(env), Path(env["DRILL_ROOM_DIR"])
    empty(room, Path(env["DRILL_BENCH_ROOT"]))
    lists, rehearse = commands(env, room)
    child = clean_env(env)
    print("== clean room: lists", flush=True)
    if subprocess.run(lists, cwd=index, env=child).returncode:
        raise Stop("release lists is red")
    bad = moved((room / "lists" / "shas.txt").read_text(encoding="utf-8"), Path(env["DRILL_ROOT"]))
    if bad:
        raise Stop("the list is not the drill's commits (the branches moved, or DRILL_LIST_BRANCH names another): " + "; ".join(bad[:5]))
    print("== clean room: rehearse (dry run, local zips, clean room)", flush=True)
    rc = subprocess.run(rehearse, cwd=index, env=child).returncode
    for log in sorted((room / "logs").glob("clean-room-*.log")):
        print(f"-- the end of {log}")
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))
    return rc


def built(env: dict) -> Path:
    """The home folder of the clean room's run, with the framework's jar in it, and a snapshot to upgrade."""
    home = Path(env["DRILL_ROOM_DIR"]) / f"clean-room-{env.get('DRILL_ROOM_RELEASE') or env['DRILL_RELEASE']}" / "home"
    if not (home / UNPACKED / "drishti" / "lib" / "drishti-server-exec.jar").is_file():
        raise Stop(f"no clean-room build at {home}: run leg cleanroom first")
    snap = Path(env.get("DRILL_STACK_SNAPSHOT") or "/nonexistent")
    if not (snap / "origin.env").is_file():
        raise Stop(f"no stack snapshot at {snap} (drill/stack_snapshot.sh)")
    return home


def check(env: dict) -> list[tuple[str, bool, str]]:
    rows = []
    try:
        s = settings(env)
        rows.append(("release settings", True, env["DRILL_RELEASE_INI"]))
    except Stop as e:
        s = None
        rows.append(("release settings", False, str(e)))
    if s is not None:
        missing = [k for k in ("sources", "java_home", "m2_seed", "py313") if not s.get(k) or not Path(s[k]).exists()]
        rows.append(("release settings' folders", not missing, "all there" if not missing else f"missing or no such path: {', '.join(missing)}"))
    h = heavy(env)
    rows.append(("heavy.sh of the side legs", h.is_file(), str(h) if h.is_file() else f"no {h}: install drill/heavy.sh there"))
    snap = Path(env.get("DRILL_STACK_SNAPSHOT") or "/nonexistent")
    ok = (snap / "ID").is_file() and (snap / "origin.env").is_file()
    rows.append(("stack snapshot of the upgrade proof", ok, str(snap) if ok else f"none at {snap}: take one outside the drill unit with drill/stack_snapshot.sh"))
    return rows


def main(argv: list[str]) -> int:
    env = dict(os.environ)
    if argv == ["check"]:
        rows = check(env)
        for name, ok, detail in rows:
            print(f"{'OK  ' if ok else 'FAIL'} {name}: {detail}")
        return 0 if all(r[1] for r in rows) else 1
    if argv == ["built"]:
        try:
            print(built(env))
            return 0
        except (Stop, KeyError) as e:
            print(f"== upgrade: {e}")
            return 1
    if argv != ["run"]:
        print(__doc__)
        return 2
    try:
        return run(env)
    except (Stop, OSError, KeyError) as e:
        print(f"== clean room FAILED: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
