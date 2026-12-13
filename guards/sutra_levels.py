#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard sutra-levels (i11 test plan, section 3): a Sutra that declares language level L and uses a fragment written for a level above L
(RCH-2008 at the compiler) is found at commit time, in every repository of the platform at once.

    python3 guards/sutra_levels.py [--parent DIR] [--ref origin/i10/develop] [--repo NAME=PATH] [--json]

Reads every YAML file of every repository that has a top-level ``rachana: <level>`` key and either uses a fragment (``use: [library/]name@major``) or is
one (``fragment: name``). The rule is the compiler's own (SutraBlocks.expand): a fragment of level F used at level L is a problem when F differs from L
unless L is 1.4 or later and F is not above L ("levels add" from 1.4). A fragment is found by library (``libraries/<library>/fragments/``) or, for a bare
name (the framework's UI kit, a pack's ``sutras/common``), by name and version in the same repository first, then in any other. A use that no repository
holds is listed as a note, not a finding (the library may be a pinned jar the checked set does not hold). Frozen copies (compat/, conformance/, eval/),
builds and vendored trees are not read. Sutras written inline in Java tests are not covered (tier 2)."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_lib as gl  # noqa: E402

GUARD = "sutra-levels"
LEVEL = re.compile(r"^rachana:\s*['\"]?([0-9]+(?:\.[0-9]+)?)['\"]?\s*(?:#.*)?$", re.M)
FRAGMENT = re.compile(r"^fragment:\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*(?:#.*)?$", re.M)
VERSION = re.compile(r"^version:\s*([0-9]+)\s*(?:#.*)?$", re.M)
USE = re.compile(r"\buse:\s*['\"]?([A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)?)@([0-9]+)")
LIBRARY = re.compile(r"(?:^|/)libraries/([^/]+)/fragments/")


def problem(sutra_level: str, fragment_level: str) -> str | None:
    """The compiler's rule (SutraBlocks.expand), or None when the use is allowed."""
    s, f = gl.level_tuple(sutra_level), gl.level_tuple(fragment_level)
    if s == f:
        return None
    if s >= (1, 4) and s >= f:
        return None
    if f > s:
        return f"is written for Rachana {fragment_level}, above the Sutra's {sutra_level}"
    return f"is written for Rachana {fragment_level}; a Sutra below 1.4 ({sutra_level}) uses fragments of its own level only"


def documents(tree: gl.Tree) -> dict[str, tuple[str, str]]:
    """path -> (level, text) of every YAML file of the tree with a top-level ``rachana:`` level."""
    out = {}
    for p in tree.files():
        if p.endswith((".yaml", ".yml")) and not gl.skipped(p):
            t = tree.text(p)
            if t and "rachana:" in t:
                m = LEVEL.search(t)
                if m:
                    out[p] = (m.group(1), t)
    return out


def check(repos: gl.RepoSet) -> tuple[list[gl.Finding], list[str]]:
    trees = repos.present()
    docs = {n: documents(t) for n, t in trees.items()}
    index: dict[tuple[str, str, str], list[tuple[str, str, str]]] = {}   # (library, name, version) -> [(repo, path, level)]
    for repo, d in docs.items():
        for path, (level, text) in d.items():
            f = FRAGMENT.search(text)
            if f:
                lib = LIBRARY.search(path)
                v = VERSION.search(text)
                index.setdefault((lib.group(1) if lib else "", f.group(1), v.group(1) if v else "1"), []).append((repo, path, level))
    findings, unresolved = [], {}
    for repo, d in docs.items():
        for path, (level, text) in d.items():
            for m in USE.finditer(text):
                ref, major = m.group(1), m.group(2)
                lib, _, name = ref.rpartition("/")
                cands = index.get((lib, name, major), [])
                if not lib and not cands:
                    cands = [c for k, v in index.items() if k[1] == name and k[2] == major for c in v]
                if not cands:
                    unresolved.setdefault(f"{ref}@{major}", set()).add(repo)
                    continue
                own = [c for c in cands if c[0] == repo] or cands
                for _, fpath, flevel in own:
                    why = problem(level, flevel)
                    if why:
                        findings.append(gl.Finding(GUARD, repo, path, f"RCH-2008: fragment {ref}@{major} ({fpath}) {why}"))
                        break
    notes = [f"no repository holds the fragment {k} (used in {', '.join(sorted(v))})" for k, v in sorted(unresolved.items())]
    return findings, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    ap.add_argument("--notes", action="store_true", help="also print the uses no repository holds")
    a = ap.parse_args(argv)
    repos = gl.repo_set(a, Path(__file__).resolve().parent.parent)
    try:
        findings, notes = check(repos)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a, notes if a.notes else None)


if __name__ == "__main__":
    sys.exit(main())
