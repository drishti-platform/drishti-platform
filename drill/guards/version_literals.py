#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""Finds version numbers and release dates written outside a repository's one version file: anything that has to be edited, and proven again, when a release is cut.

  drill/guards/version_literals.py [--strict] [--allow FILE] [--counts] TREE [TREE ...]

TREE is a checkout (its folder name is the repository name in the allow-list) or NAME=FOLDER. The tracked files are read (every file, in a folder that is not a
git checkout); binary files and files over 5 MB are skipped. Each finding prints as repository/path:line:literal. Report-only: rc 0 whatever is found;
--strict: rc 1 on any finding; rc 2 when a tree or the allow-list cannot be read. --counts prints the totals by repository and kind instead of the findings.

Kinds: own (the repository's current version, as its version file says it), platform (a 2.9.x Drishti version or tag), product (a product name beside a number),
release (a release name such as "release s15"), date (a date written beside the word release; not in data files). The allow-list (version_literals_allow.tsv) names the one
version file of each repository and the history files (change logs, release notes). Standard library only."""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

ALLOW = Path(__file__).resolve().parent / "version_literals_allow.tsv"
LIMIT = 5 * 1024 * 1024
SKIP_DIRS = {".git", "target", "node_modules", "__pycache__", ".pytest_cache"}

PRODUCTS = (r"(?:Drishti (?:Elements|Lake|Tools|API|Math|Risk|AI|Events|Engines?)|Rachana|Rūpaka|Banking|Genomics|"
            r"drishti-(?:elements|lake|tools|api|math|risk|ai|events|engines?|rachana))")
# (kind, pattern); Earlier kinds win where two overlap.
PATTERNS = (
    ("platform", re.compile(r"(?<![\w.])v?2\.9\.\d+(?:\.(?:i_?\d+[a-z]?|[a-n])(?![\w]))?(?!\.?\d)")),
    ("product", re.compile(PRODUCTS + r"(?:[ \t]+(?:version[ \t]+)?|[/@ \t]*(?:==|[-/@:])[ \t]*)v?\d+\.\d+\.\d+(?!\.?\d)")),
    ("release", re.compile(r"(?i)\b(?:release[sd]?|since|drishti)[ \t]+(?:s\d{1,2}|i\d{1,2}[a-z]?)\b")),
)
DATE = r"(?<![\d-])20\d\d-[01]\d-[0-3]\d(?![\d-])"
# A date counts when "release" (released, releases) stands within 40 characters of it; records in data files are not release dates.
RELEASE_DATE = re.compile(rf"(?i)\breleas(?:e|ed|es)\b[^\n]{{0,40}}?(?P<v>{DATE})|(?P<w>{DATE})[^\n]{{0,20}}?\breleas(?:e|ed)\b")
DATA_SUFFIXES = (".jsonl", ".csv", ".tsv")


def allow_list(path: Path) -> list[tuple[str, str, str]]:
    """The allow-list's rows: repository (or *), path glob, version pattern (or -)."""
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        f = line.split("\t")
        if len(f) != 3:
            raise ValueError(f"{path}:{n}: expected 3 tab-separated fields, found {len(f)}")
        rows.append((f[0], f[1], f[2]))
    return rows


def allowed(rows: list[tuple[str, str, str]], repo: str, rel: str) -> bool:
    return any(r in ("*", repo) and fnmatch.fnmatchcase(rel, glob) for r, glob, _ in rows)


def own_version(rows: list[tuple[str, str, str]], repo: str, tree: Path) -> str:
    """The repository's current version as its version file says it; '' when it has none."""
    for r, rel, pattern in rows:
        if r == repo and pattern != "-" and (tree / rel).is_file():
            m = re.search(pattern, (tree / rel).read_text(encoding="utf-8"))
            if m:
                return m.group(1).strip()
    return ""


def files(tree: Path) -> list[str]:
    if (tree / ".git").exists():
        out = subprocess.run(["git", "-C", str(tree), "ls-files", "-z"], capture_output=True, check=True).stdout
        return sorted(x for x in out.decode("utf-8", "surrogateescape").split("\0") if x)
    found = []
    for base, dirs, names in os.walk(tree):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        found += [(Path(base) / n).relative_to(tree).as_posix() for n in names]
    return sorted(found)


def literals(line: str, own: str, data: bool = False) -> list[tuple[str, str]]:
    """(kind, literal) for each version or release-date literal of one line, left to right."""
    spans: list[tuple[int, int, str]] = []

    def take(kind: str, a: int, b: int) -> None:
        if not any(a < y and x < b for x, y, _ in spans):
            spans.append((a, b, kind))

    if own:
        for m in re.finditer(r"(?<![\d.])v?" + re.escape(own) + r"(?!\.?\d)", line):
            take("own", m.start(), m.end())
    for kind, pattern in PATTERNS:
        for m in pattern.finditer(line):
            take(kind, m.start(), m.end())
    if not data:
        for m in RELEASE_DATE.finditer(line):
            take("date", *m.span("v" if m.group("v") else "w"))
    return [(kind, line[a:b]) for a, b, kind in sorted(spans)]


def scan(repo: str, tree: Path, rows: list[tuple[str, str, str]]) -> list[tuple[str, int, str, str]]:
    """(path, line, kind, literal) for every finding in the tree."""
    own = own_version(rows, repo, tree)
    out = []
    for rel in files(tree):
        f = tree / rel
        if allowed(rows, repo, rel) or f.is_symlink() or not f.is_file() or f.stat().st_size > LIMIT:
            continue
        data = f.read_bytes()
        if b"\0" in data[:8192]:
            continue
        for n, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
            out += [(rel, n, kind, literal) for kind, literal in literals(line, own, rel.endswith(DATA_SUFFIXES))]
    return out


def named(arg: str) -> tuple[str, Path]:
    name, sep, folder = arg.partition("=")
    tree = Path(folder if sep else arg).resolve()
    return (name if sep else tree.name), tree


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="version_literals.py", description="Find version and release-date literals outside each repository's version file.")
    ap.add_argument("tree", nargs="+", help="a checkout, or NAME=FOLDER")
    ap.add_argument("--allow", type=Path, default=ALLOW)
    ap.add_argument("--strict", action="store_true", help="rc 1 on any finding")
    ap.add_argument("--counts", action="store_true", help="totals by repository and kind instead of the findings")
    a = ap.parse_args(argv)
    total = 0
    try:
        rows = allow_list(a.allow)
        for arg in a.tree:
            repo, tree = named(arg)
            if not tree.is_dir():
                raise ValueError(f"{tree}: not a folder")
            found = scan(repo, tree, rows)
            total += len(found)
            if a.counts:
                kinds = {k: sum(1 for x in found if x[2] == k) for k in sorted({x[2] for x in found})}
                print(f"{repo}\t{len(found)}\tin {len({x[0] for x in found})} files\t" + " ".join(f"{k}={v}" for k, v in kinds.items()))
            else:
                for rel, n, _, literal in found:
                    print(f"{repo}/{rel}:{n}:{literal}")
    except (OSError, ValueError, re.error, subprocess.CalledProcessError) as e:
        print(f"version_literals: {e}", file=sys.stderr)
        return 2
    print(f"version_literals: {total} literal(s){'' if a.strict else ' (report only)'}", file=sys.stderr)
    return 1 if a.strict and total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
