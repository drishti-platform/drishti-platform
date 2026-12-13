#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard parse (i11 test plan, section 3): every tracked Python file, JSON file and gate table of a repository parses.

    python3 guards/parse_check.py [--parent DIR] [--ref origin/i10/develop] [--repo NAME=PATH] [--json]

One SyntaxError in a test file removed three guards from collection in i10b; ``quick.py commit`` checks the CHANGED files, this guard reads ALL of them
(``ast.parse``, ``json.loads``, and the mini-YAML reading of tools/gates.yaml with its entry rules). Not read: vendored trees, builds, test data,
fixtures, Java test resources, Delta logs and deploy templates (placeholders) (they may hold broken files on purpose), frozen copies (guard_lib.SKIP_DIRS), files in the repository's ``exempt:`` list (gates.yaml)."""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generator_registry  # noqa: E402
import guard_lib as gl  # noqa: E402

GUARD = "parse"
HERE = Path(__file__).resolve().parent.parent
SKIP_PARTS = ("vendor", "testdata", "fixtures", "test-data", "node_modules", "site-packages", "_delta_log", "templates")
TIERS = ("generators", "commit", "merge", "batch")


def _skip(p: str) -> bool:
    return gl.skipped(p) or "src/test/resources/" in p or any(part in SKIP_PARTS for part in p.split("/")[:-1])


def check_tree(name: str, tree: gl.Tree) -> list[gl.Finding]:
    out: list[gl.Finding] = []
    exempt: list[str] = []
    gtext = tree.text("tools/gates.yaml")
    if gtext is not None:
        try:
            gates = gl.parse_mini_yaml(gtext) or {}
            exempt = [str(e.get("path")) for e in (gates.get("exempt") or []) if isinstance(e, dict) and e.get("path")]
            for t in TIERS:
                for e in gates.get(t) or []:
                    if not isinstance(e, dict) or not e.get("name") or not e.get("run"):
                        out.append(gl.Finding(GUARD, name, "tools/gates.yaml", f"{t}: every entry needs a name and a run line, found {e!r}"))
        except ValueError as e:
            out.append(gl.Finding(GUARD, name, "tools/gates.yaml", f"does not parse: {e}"))
    for p in tree.files():
        if not p.endswith((".py", ".json")) or _skip(p) or any(p == g or generator_registry.gl_match(g, p) for g in exempt):
            continue
        data = tree.read(p)
        if data is None:
            continue
        try:
            if p.endswith(".py"):
                ast.parse(data.decode("utf-8", "replace"), p)
            else:
                json.loads(data.decode("utf-8-sig", "replace"))
        except SyntaxError as e:
            out.append(gl.Finding(GUARD, name, p, f"does not parse: {e.msg} (line {e.lineno})"))
        except ValueError as e:
            out.append(gl.Finding(GUARD, name, p, f"does not parse: {str(e).splitlines()[0]}"))
    return out


def check(repos: gl.RepoSet) -> tuple[list[gl.Finding], list[str]]:
    findings: list[gl.Finding] = []
    for name, tree in repos.present().items():
        findings += check_tree(name, tree)
    return findings, []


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
