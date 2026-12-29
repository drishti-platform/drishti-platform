#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard names-not-used: no repository carries another company's product name that its list forbids.

    python3 guards/names_not_used.py [--parent DIR] [--ref origin/develop] [--repo NAME=PATH] [--json]

Each repository's list is its own ``config/names-not-used.txt``; a repository without one is read against this index's
``config/names-not-used.txt`` (the names no repository carries). A repository's own list that holds the line ``include: default`` has both. Read: every tracked text file and every file and folder name. Not read: anything under
a ``vendor/`` folder, the released sections of a CHANGELOG (from the first section heading that carries a date), the list itself, and the list's
``allow:`` (a path prefix) and ``allow-line:`` (a line holding that text) entries. A name matches case-insensitively, with or without a space, hyphen
or underscore between its words, as a whole word (a capital letter may start or end it inside a longer identifier). The same rules as Elements'
``tools/elements/names.py`` (its static guard test runs without this index).

Also read: every Markdown document for a dated owner note (who decided something, and when: "owner 2026-01-31", "product owner", "decided by the
owner"); CHANGELOG, RELEASE_NOTES, ``vendor/`` and ``docs/products/`` (frozen copies of released documents) are exempt."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_lib as gl  # noqa: E402

GUARD = "names-not-used"
NAMES_FILE = "config/names-not-used.txt"
INDEX_LIST = Path(__file__).resolve().parent.parent / NAMES_FILE
#: A line of a repository's own list that adds the index's default names to its own.
INCLUDE_DEFAULT = "include: default"
DATED_HEADING = re.compile(r"^## .*\d{4}-\d{2}-\d{2}", re.M)

#: A dated owner note ("who decided it and when") in a public document: a document states the design as it is, in plain present tense.
_DATE = r"20\d\d-\d\d-\d\d"
OWNER_NOTE = re.compile("(?i)" + "|".join((
    r"\bproduct[ -]owner\b",
    r"\bowner[’']s (?:decision|direction|rule|request|question|ask)\b",
    r"\bowner (?:decision|direction)\b",
    r"\b(?:decided|accepted|chosen|agreed|approved|requested) by the owner\b",
    r"\bthe owner (?:accepted|decided|chose|asked|wants)\b",
    r"\bowner,? (?:on )?" + _DATE,
    _DATE + r" \(owner\b",
)))
#: Not read for owner notes: the change history, and Drishti's frozen copies of other products' released documents (docs/products/).
NOTE_EXEMPT = re.compile(r"(^|/)(CHANGELOG|RELEASE_NOTES)[^/]*$|(^|/)vendor/|^docs/products/")


def rules(text: str) -> tuple[re.Pattern | None, re.Pattern | None, list[str], list[str]]:
    pats, quick, allow, allow_line = [], [], [], []
    for raw in text.splitlines():
        line = raw.split("  #")[0].strip()
        if not line or line.startswith("#"):
            continue
        if line == INCLUDE_DEFAULT:
            continue
        if line.startswith("allow:"):
            allow.append(line[len("allow:"):].strip())
        elif line.startswith("allow-line:"):
            allow_line.append(line[len("allow-line:"):].strip())
        else:
            words = re.split(r"[\s_-]+", line)
            quick.append(b"[ _-]?".join(re.escape(w.lower().encode("utf-8")) for w in words))
            body = r"[\s_-]?".join(re.escape(w) for w in words)
            pats.append(r"(?:(?<![A-Za-z0-9])|(?<=[a-z0-9])(?=[A-Z]))(?i:" + body + r")(?![a-z0-9])")
    if not pats:
        return None, None, allow, allow_line
    return re.compile("|".join(pats)), re.compile(b"|".join(quick)), allow, allow_line   # quick: a first look at a whole file, lower-cased bytes


def found(files: dict[str, bytes], rules_of: str) -> list[tuple[str, str]]:
    """(path, what) for every listed name in the files' names and texts (files: path -> bytes)."""
    pattern, quick, allow, allow_line = rules(rules_of)
    out: list[tuple[str, str]] = []
    if pattern is None:
        return out
    for path in sorted(files):
        if path == NAMES_FILE or "/vendor/" in "/" + path or any(path.startswith(a) for a in allow):
            continue
        m = pattern.search(path)
        if m:
            out.append((path, f"the file name holds {m.group(0)!r}"))
        data = files[path]
        if not data or b"\0" in data[:8192] or not quick.search(data.lower()):
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if Path(path).name.upper().startswith("CHANGELOG"):
            d = DATED_HEADING.search(text)
            text = text[:d.start()] if d else text
        if not pattern.search(text):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            m = pattern.search(line)
            if m and not any(a in line for a in allow_line):
                out.append((f"{path}:{n}", repr(m.group(0))))
    return out


def owner_notes(files: dict[str, bytes]) -> list[tuple[str, str]]:
    """(path:line, what) for every dated owner note in a Markdown document (files: path -> bytes)."""
    out: list[tuple[str, str]] = []
    for path in sorted(files):
        if not path.lower().endswith(".md") or NOTE_EXEMPT.search(path):
            continue
        for n, line in enumerate(files[path].decode("utf-8", "replace").splitlines(), 1):
            m = OWNER_NOTE.search(line)
            if m:
                out.append((f"{path}:{n}", repr(m.group(0))))
    return out


def check_tree(name: str, tree: gl.Tree) -> list[gl.Finding]:
    own = tree.read(NAMES_FILE)
    default = INDEX_LIST.read_text(encoding="utf-8") if INDEX_LIST.is_file() else ""
    rules_of = own.decode("utf-8") if own is not None else default
    if own is not None and INCLUDE_DEFAULT in rules_of.splitlines():
        rules_of = default + "\n" + rules_of
    paths = [p for p in tree.files() if "/vendor/" not in "/" + p]
    files = {p: (tree.read(p) or b"") for p in paths}
    return ([gl.Finding(GUARD, name, p, f"{what}: a name {NAMES_FILE} lists (describe the thing, not the product)") for p, what in found(files, rules_of)]
            + [gl.Finding(GUARD, name, p, f"{what}: a dated owner note (state the design as it is; history belongs in CHANGELOG)") for p, what in owner_notes(files)])


def check(repos: gl.RepoSet, only: str | None = None) -> tuple[list[gl.Finding], list[str]]:
    """Every present repository, or only the one named (quick.py's commit tier reads the repository it gates)."""
    return [f for n, t in repos.present([only] if only else None).items() for f in check_tree(n, t)], []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    a = ap.parse_args(argv)
    repos = gl.repo_set(a, Path(__file__).resolve().parent.parent)
    try:
        findings, notes = check(repos)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a, notes)


if __name__ == "__main__":
    sys.exit(main())
