#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard generator-registry (i11 test plan, section 3): every generator has a ``--check`` entry in tools/gates.yaml, and every entry names a script that exists.

    python3 guards/generator_registry.py [--parent DIR] [--ref origin/i10/develop] [--repo NAME=PATH] [--json]

Per repository that has a tools/gates.yaml:
  * a tracked script (.py, .js, .mjs) that accepts ``--check`` (``add_argument("--check"``, ``"--check" in sys.argv``, ``argv.includes("--check")`` ...)
    must be named by a ``generators`` entry's run line, or by a ``commit``, ``merge`` or ``batch`` entry (it is then still run), or sit in the
    ``exempt:`` list with a reason (``- path: <glob>`` ``reason: <why it is no generator>``); an exempt entry may add ``listed_in: <file>``: the
    script is then run by another generator, and the guard checks that the file names it (docs generate --check runs the GENERATORS of
    tools/docs/generate.py: a new generator there needs no line of its own, but must really be in that list);
  * the script a ``generators`` run line names (the first ``*.py|js|mjs`` path of the line) must exist in the repository, and the line must
    contain ``--check`` (a generator that cannot be checked is not a generator) unless the entry says ``check: default`` (its plain run is the
    check and ``--write`` regenerates, as the Rachana docs tools do).
Not read: tests, vendored trees, builds, frozen copies (guard_lib.SKIP_DIRS)."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_lib as gl  # noqa: E402

GUARD = "generator-registry"
HERE = Path(__file__).resolve().parent.parent
ACCEPTS = re.compile(r"""add_argument\(\s*["']--check["']|["']--check["']\s+in\s+(?:sys\.)?argv|argv\.(?:includes|indexOf)\(\s*["']--check["']|["']--check["']\s*:\s*|==\s*["']--check["']|\.has\(\s*["']--check["']""")
SCRIPT = re.compile(r"(?:^|\s)((?:[\w.\-]+/)*[\w.\-]+\.(?:py|mjs|js))(?=\s|$)")
SKIP = re.compile(r"(^|/)(tests?|vendor|node_modules|target|dist|fixtures|testdata)/|(^|/)(test_[^/]*|[^/]*_test)\.py$|(^|/)conftest\.py$|\.test\.m?js$")


def gl_match(pattern: str, path: str) -> bool:
    """``*`` is one path segment, ``**`` any depth (fnmatch's ``*`` would cross ``/``)."""
    rx = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    return re.fullmatch(rx, path) is not None


def _lines(entry: dict) -> list[str]:
    return [str(entry.get("run") or "")]


def check_tree(name: str, tree: gl.Tree) -> list[gl.Finding]:
    text = tree.text("tools/gates.yaml")
    if text is None:
        return []
    try:
        gates = gl.parse_mini_yaml(text) or {}
    except ValueError as e:
        return [gl.Finding(GUARD, name, "tools/gates.yaml", f"does not parse: {e}")]
    entries = [e for e in (gates.get("exempt") or []) if isinstance(e, dict) and e.get("path")]
    bad = [e for e in (gates.get("exempt") or []) if not (isinstance(e, dict) and e.get("path") and e.get("reason"))]
    out = [gl.Finding(GUARD, name, "tools/gates.yaml", f"exempt entry {e!r} needs a path and a reason") for e in bad]
    listings: dict[str, str] = {}

    def is_exempt(p: str) -> bool:
        broken = []
        for e in entries:
            if p == e["path"] or gl_match(str(e["path"]), p):
                src = e.get("listed_in")
                if not src:
                    return True
                if src not in listings:
                    listings[src] = tree.text(str(src)) or ""
                if p.rsplit("/", 1)[-1] in listings[src] or p in listings[src]:
                    return True
                broken.append(str(src))
        if broken:
            out.append(gl.Finding(GUARD, name, p, f"exempt as run by {broken[0]}, but {broken[0]} does not name it"))
            return True            # said once, here; not a second finding for the same file
        return False

    named: set[str] = set()
    for tier in ("generators", "commit", "merge", "batch"):
        for e in gates.get(tier) or []:
            for line in _lines(e):
                named.update(m.group(1).lstrip("./") for m in SCRIPT.finditer(line))
    files = set(tree.files())
    for e in gates.get("generators") or []:
        run = str(e.get("run") or "")
        scripts = [m.group(1).lstrip("./") for m in SCRIPT.finditer(run)]
        if not scripts:
            out.append(gl.Finding(GUARD, name, "tools/gates.yaml", f"generator {e.get('name')}: the run line names no script ({run})"))
            continue
        if scripts[0] not in files and not any(is_exempt(s) for s in scripts):
            out.append(gl.Finding(GUARD, name, "tools/gates.yaml", f"generator {e.get('name')}: {scripts[0]} does not exist in the repository"))
        if "--check" not in run and str(e.get("check")) != "default" and not is_exempt(scripts[0]):
            out.append(gl.Finding(GUARD, name, "tools/gates.yaml", f"generator {e.get('name')}: the run line has no --check ({run})"))
    for p in sorted(files):
        if not p.endswith((".py", ".js", ".mjs")) or gl.skipped(p) or SKIP.search(p) or p in named:
            continue
        if ACCEPTS.search(tree.text(p) or "") and not is_exempt(p):
            out.append(gl.Finding(GUARD, name, p, "accepts --check but has no entry in tools/gates.yaml (add it to generators, or to exempt: with a reason)"))
    return out


def check(repos: gl.RepoSet) -> tuple[list[gl.Finding], list[str]]:
    findings, notes = [], []
    for name, tree in repos.present().items():
        if tree.exists("tools/gates.yaml"):
            findings += check_tree(name, tree)
        else:
            notes.append(f"{name}: no tools/gates.yaml, not checked")
    return findings, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    a = ap.parse_args(argv)
    repos = gl.repo_set(a, HERE)
    try:
        findings, notes = check(repos)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a, notes)


if __name__ == "__main__":
    sys.exit(main())
