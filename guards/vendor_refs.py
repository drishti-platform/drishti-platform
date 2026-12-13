#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard vendor-refs (i11 test plan, section 3): every path under a vendored Elements release tree that a template, script, page or test names exists.

    python3 guards/vendor_refs.py [--parent DIR] [--ref origin/i10/develop] [--repo NAME=PATH] [--json]

A repository that holds ``<anything>/vendor/drishti-elements/<version>/`` is checked. In every other text file of the repository the guard reads
  * ``drishti-elements/<version>/<path>``  (a URL ``/static/vendor/drishti-elements/4.0.0/css/x.css``, an import, a test's path): the version must be a
    vendored one and the file must exist in that tree;
  * ``ELEMENTS_DIR }}/<path>`` (the console's templates): the file must exist in the vendored tree or in the console's own static folder
    (``drishti-console/web/static/<path>``: Drishti's own libraries sit beside Elements' there).
Not read: the vendored trees themselves, CHANGELOGs and release notes, ``docs/plans``, ``docs/products`` (frozen copies of a product's documents), ``docs/lenses/mockups`` and ``perf/results`` (records of their day),
frozen customer copies, builds. A reference that names a folder, a wildcard or a placeholder (``<version>``, ``*``, ``${``) is skipped.
Not yet checked (cut order of the plan): that each ``E.<name>`` a consumer uses is in the pack's exports list."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_lib as gl  # noqa: E402

GUARD = "vendor-refs"
TEXT = (".html", ".htm", ".j2", ".jinja", ".js", ".mjs", ".css", ".py", ".md", ".yaml", ".yml", ".json", ".txt", ".xml", ".sh", ".java", ".properties", ".ini", ".ts")
SKIP_FILES = re.compile(r"(^|/)(CHANGELOG[^/]*|RELEASE_NOTES[^/]*|VENDOR\.md|VERSIONS\.json)$|^docs/(plans|products|lenses/mockups)/|(^|/)perf/results/|(^|/)vendor/drishti-elements/")
VERSIONED = re.compile(r"drishti-elements/(\d+\.\d+\.\d+[A-Za-z0-9.+_-]*)/([A-Za-z0-9_@./-]+)")
ELEMENTS_DIR = re.compile(r"ELEMENTS_DIR\s*\}\}/([A-Za-z0-9_@./-]+)")
STATIC_OWN = "drishti-console/web/static/"


def vendored(tree: gl.Tree) -> dict[str, str]:
    """version -> folder, for every ``vendor/drishti-elements/<version>/`` of the tree."""
    out = {}
    for p in tree.files():
        m = re.search(r"(^|.*/)(vendor/drishti-elements/([^/]+))/", p)
        if m:
            out[m.group(3)] = m.group(1) + m.group(2)
    return out


def clean(path: str) -> str | None:
    path = path.rstrip(".,;:)")
    if not path or path.endswith("/") or any(c in path for c in "*<>{$") or "/" not in path and "." not in path:
        return None
    return path


def check_tree(name: str, tree: gl.Tree) -> list[gl.Finding]:
    packs = vendored(tree)
    if not packs:
        return []
    files = set(tree.files())
    trees = {v: {p[len(root) + 1:] for p in files if p.startswith(root + "/")} for v, root in packs.items()}
    out = []
    for p in sorted(files):
        if not p.endswith(TEXT) or SKIP_FILES.search(p) or gl.skipped(p):
            continue
        text = tree.text(p)
        if not text or "drishti-elements" not in text and "ELEMENTS_DIR" not in text:
            continue
        seen = set()
        for m in VERSIONED.finditer(text):
            v, rel = m.group(1), clean(m.group(2))
            if rel is None or (v, rel) in seen:
                continue
            seen.add((v, rel))
            if v not in packs:
                out.append(gl.Finding(GUARD, name, p, f"names Elements {v}/{rel}; the vendored version is {', '.join(sorted(packs))}"))
            elif rel not in trees[v] and not any(f.startswith(rel + "/") for f in trees[v]):
                out.append(gl.Finding(GUARD, name, p, f"names {packs[v]}/{rel}, which is not in the vendored pack"))
        for m in ELEMENTS_DIR.finditer(text):
            rel = clean(m.group(1))
            if rel is None or ("", rel) in seen:
                continue
            seen.add(("", rel))
            if not any(rel in t for t in trees.values()) and (STATIC_OWN + rel) not in files:
                out.append(gl.Finding(GUARD, name, p, f"names ELEMENTS_DIR/{rel}, which is in neither the vendored pack nor {STATIC_OWN}"))
    return out


def check(repos: gl.RepoSet) -> list[gl.Finding]:
    return [f for n, t in repos.present().items() for f in check_tree(n, t)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    a = ap.parse_args(argv)
    repos = gl.repo_set(a, Path(__file__).resolve().parent.parent)
    try:
        findings = check(repos)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a)


if __name__ == "__main__":
    sys.exit(main())
