#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Disk guard and clean-up of the drill chain and the batch logs (owner 2026-12-15: the last drill consumed the whole disk).

    clean.py free [PATH]                      free GB of the disk holding PATH (default: DRILL_BENCH_ROOT, else the home folder)
    clean.py leg LEG [--dry]                  delete what leg LEG created and no later leg needs (its server homes, Maven copies, SDK copies), by the
                                              chain's environment (DRILL_*); a text log is never deleted; DRILL_CLEAN=0 deletes nothing
    clean.py fw-installs [--dry]              before the framework leg: the framework group (com/ash/drishtiplatform/framework) of the drill's Maven repository
                                              (a seed or an earlier build's installs would mask the checkout's jars); the libraries stay
    clean.py chain-end [--dry]                after a GREEN chain: the drill's Maven repository (a red chain keeps it for --resume); the lake caches stay (one per kind)
    clean.py others --release R [--dry]       at a chain's start: the home copies, state and Maven repositories of every OTHER release (keep the latest only)
    clean.py batch-logs --root DIR [--keep N] [--dry]   the i11-batch/logs folder: of every batch but the latest N, delete the heavy folders (homes, lakes, m2s,
                                              SDK copies, drill checkouts), keeping text logs (copied out of data/drill first)

Every deletion is of a folder under an allowed root (DRILL_BENCH_ROOT, DRILL_LANES_ROOT, DRILL_STATE, the folder named by --root), never a root itself, never the home
folder; the read-only trees (the SDK, Maven's) are made writable first. Prints one line per deletion and the GB freed. Standard library only."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path


TEXT = {".log", ".txt", ".tsv", ".out", ".md", ".csv", ".jsonl", ".json", ".sh", ".py", ".diff", ".yaml", ".yml", ".ini", ".xml", ".html"}
MAX_TEXT = 20 * 2**20            # a text file over 20 MB is a data file in disguise
HEAVY_NAMES = re.compile(r"^(drishti|drishti-.*|m2|m2-.*|.*-m2|sdk|envs|envs-.*|data|data-.*|lake.*|home.*|root|state|stack-.*|bin|src|target|\.venv|node_modules|logs-run.*)$")


def free_gb(path: str | os.PathLike | None = None) -> float:
    p = Path(path or os.environ.get("DRILL_BENCH_ROOT") or Path.home())
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 2**30


def tree_gb(path: Path) -> float:
    total = 0
    for dp, _dn, fns in os.walk(path, followlinks=False):
        for f in fns:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return total / 2**30


def allowed_roots(extra: list[str] | None = None) -> list[Path]:
    names = ["DRILL_BENCH_ROOT", "DRILL_LANES_ROOT", "DRILL_STATE"]
    roots = [Path(os.environ[n]).resolve() for n in names if os.environ.get(n)]
    return roots + [Path(e).resolve() for e in (extra or [])]


def safe(path: Path, roots: list[Path]) -> bool:
    """True when PATH is strictly inside one allowed root (a root itself, the home folder and '/' are never deleted)."""
    try:
        r = path.resolve() if not path.is_symlink() else path.parent.resolve() / path.name
    except OSError:
        return False
    if r == Path.home().resolve() or r == Path("/") or len(r.parts) < 4:
        return False
    return any(root != r and root in r.parents for root in roots)


STAMPS = "leg-keys"      # drill/legkeys.py: <folder>/leg-keys/<leg>.key says which key made the folder


def drop_stamps(path: Path, only: set[str] | None = None, dry: bool = False) -> None:
    """Before any part of a stamped folder goes, its stamps go (only: of these legs): a folder deleted half way, or a group taken out of it, must not carry a key."""
    for d in (path, *path.parents):
        for f in sorted((d / STAMPS).glob("*.key")) if (d / STAMPS).is_dir() else []:
            if only is None or f.stem in only:
                if not dry:
                    f.unlink(missing_ok=True)
                print(f"clean: {'would remove' if dry else 'removed'} the stamp {f}")


def remove_tree(path: Path | str) -> None:
    """Removes a folder that may hold read-only parts (an engine's sealed code cache: folders 555, files 444; the SDK's and Maven's trees): every folder is
    made writable first (chmod -R u+w on folders is enough to unlink read-only files), then the tree goes. A link is removed, never followed; an absent path
    is no error. The one removal of the kit's own work folders (rehearsal, clean room, after-publish, this file, the rolling proof, hooks; drill/fresh_start.py holds a copy:
    it runs alone in its sandbox). platform_lib.remove_tree calls it."""
    p = Path(path)
    if p.is_symlink() or p.is_file():
        p.unlink()
        return
    if not p.exists():
        return
    for dp, dn, _ in os.walk(p, followlinks=False):
        for d in (dp, *(os.path.join(dp, n) for n in dn)):
            if not os.path.islink(d):
                try:
                    os.chmod(d, os.stat(d).st_mode | 0o700)
                except OSError:
                    pass
    shutil.rmtree(p)


def remove(path: Path, roots: list[Path], dry: bool = False, stamps: set[str] | None = None) -> float:
    """Delete one folder, file or link; returns the GB freed (0 when it was absent or refused). The stamps of the folders it is part of go first (stamps: only those legs')."""
    if not (path.exists() or path.is_symlink()):
        return 0.0
    if not safe(path, roots):
        print(f"clean: REFUSED {path}: not inside an allowed root", file=sys.stderr)
        return 0.0
    drop_stamps(path, stamps, dry)
    if path.is_symlink() or path.is_file():
        if not dry:
            path.unlink()
        print(f"clean: {'would remove' if dry else 'removed'} {path}")
        return 0.0
    gb = tree_gb(path)
    if not dry:
        try:
            remove_tree(path)                                       # the SDK, copied Maven trees and sealed engine caches are read-only
        except OSError as e:
            print(f"clean: NOT all removed {path}: {e}", file=sys.stderr)
    print(f"clean: {'would remove' if dry else 'removed'} {path} ({gb:.1f} GB)")
    return gb


def env_path(name: str) -> Path | None:
    v = os.environ.get(name, "").strip()
    return Path(v) if v else None


def leg_paths(leg: str) -> list[Path]:
    """What a leg of drill/chain.sh made and no later leg reads (the order: libs framework homes p1b rupaka on app1 stores app2 ai cluster extras)."""
    e = env_path
    st = e("DRILL_STATE")
    root = e("DRILL_ROOT")
    out: dict[str, list[Path | None]] = {
        "homes": [root / "drishti" / "sdk" if root else None],                                   # the SDK built for the home copies (each home has its own)
        "p1b": [st / "envs-p1b" if st else None, st / "data-p1b" if st else None],
        "on": [e("DRILL_FW_HOME_RUPAKA")],
        "app1": [e("DRILL_FW_HOME_APP1"), e("DRILL_APP1_STATE"), e("DRILL_APP1_M2"), e("DRILL_RUPAKA_M2"),   # app1 is the last reader of the Rupaka repository
                 e("DRILL_APP1_LAKE_CACHE"),
                 e("DRILL_APP1_HOME") / "tests" / "it" / "target" if e("DRILL_APP1_HOME") else None],       # the build of tests/it (19 GB); its reports are kept in out/                                                         # the home's lake cache goes with the home
        "stores": [st / "stores" if st else None],                                                  # the store stack's lakes and logs (summaries stay in the log folder: stores.tsv)
        "app2": [e("DRILL_FW_HOME_APP2"), e("DRILL_APP2_STATE"), e("DRILL_APP2_M2")],
        "ai": [st / "envs-ai" if st else None, st / "data-ai" if st else None],
        "cluster": [st / "envs-cluster" if st else None, st / "stack-cluster" if st else None],     # the proof home stays: p1b, modules and containment read it too
    }
    return [p for p in out.get(leg, []) if p]


def other_release_paths(release: str) -> list[Path]:
    b = env_path("DRILL_BENCH_ROOT")
    if not b or not b.is_dir():
        return []
    out = []
    for p in sorted(b.iterdir()):
        m = re.match(r"^drill-(.+?)-(home-[a-z0-9]+|m2|state|room)$", p.name)
        if m and m.group(1) != release:
            out.append(p)
    return out


def batch_logs(root: Path, keep: int, dry: bool) -> float:
    """The batch logs folder: files B<nn>-*; of every batch except the newest KEEP, delete the heavy folders (text logs of data/drill copied out first)."""
    roots = [root.resolve()]
    batches = sorted({m.group(1) for p in root.iterdir() if (m := re.match(r"^(B\d+)-", p.name))})
    freed = 0.0
    for b in batches[: max(0, len(batches) - keep)]:
        for d in sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith(b + "-")):
            kept = d / "kept-logs"
            for dp, _dn, fns in os.walk(d):
                if "/data/drill" in dp.replace(str(d), "", 1) and "kept-logs" not in dp:
                    for f in fns:
                        src = Path(dp) / f
                        if src.suffix in TEXT and src.stat().st_size <= MAX_TEXT and not dry:
                            kept.mkdir(exist_ok=True)
                            shutil.copy2(src, kept / (str(src.relative_to(d)).replace("/", "__")))
            for child in sorted(d.iterdir()):
                if child.name == "kept-logs":
                    continue
                if child.is_dir() or child.is_symlink():
                    freed += remove(child, roots, dry)
                elif child.suffix not in TEXT or child.stat().st_size > MAX_TEXT:
                    freed += child.stat().st_size / 2**30
                    remove(child, roots, dry)
    return freed


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("free"); f.add_argument("path", nargs="?")
    for name in ("leg", "fw-installs", "chain-end", "others", "batch-logs"):
        s = sub.add_parser(name); s.add_argument("--dry", action="store_true")
        if name == "leg":
            s.add_argument("leg")
        if name == "others":
            s.add_argument("--release", required=True)
        if name == "batch-logs":
            s.add_argument("--root", required=True); s.add_argument("--keep", type=int, default=1)
    a = ap.parse_args(argv)
    if a.cmd == "free":
        print(f"{free_gb(a.path):.0f}")
        return 0
    if os.environ.get("DRILL_CLEAN", "1") == "0":
        print("clean: DRILL_CLEAN=0: nothing deleted")
        return 0
    freed = 0.0
    if a.cmd == "batch-logs":
        freed = batch_logs(Path(a.root), a.keep, a.dry)
    else:
        roots = allowed_roots()
        if a.cmd == "leg":
            paths = leg_paths(a.leg)
        elif a.cmd == "others":
            paths = other_release_paths(a.release)
        elif a.cmd == "fw-installs":
            m2 = env_path("DRISHTI_LOCAL_MAVEN_REPO")
            paths = [m2 / "com" / "ash" / "drishtiplatform" / "framework"] if m2 else []
        else:
            paths = [p for p in (env_path("DRISHTI_LOCAL_MAVEN_REPO"), env_path("DRILL_FW_M2")) if p]      # the lake caches stay: one per kind, keyed by hash inside
        for p in dict.fromkeys(paths):
            freed += remove(p, roots, a.dry, {"framework"} if a.cmd == "fw-installs" else None)
    print(f"clean: {a.cmd}: {freed:.1f} GB {'would be ' if a.dry else ''}freed; {free_gb():.0f} GB free")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
