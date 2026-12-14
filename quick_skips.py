# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Skips are findings (i11 test plan, section 5): ``quick.py skips <pytest -rs log or JUnit xml> ... [--repo DIR]`` compares every distinct skip with the repository's
``tools/skips-known.txt`` and exits 1 for a skip that is not listed (an unknown skip is a red) and for a skip whose reason says a file, pack or checkout is missing
(a batch or release run never skips for a missing artefact: it fails).

``tools/skips-known.txt``: one entry per line, three tab-separated columns: ``<test file, as a path suffix>``, ``<a part of the skip reason>``, ``<owner and why it may stay>``;
``#`` starts a comment. The entry silences the skips of that file whose reason contains the text, whatever their line numbers."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

LOG_LINE = re.compile(r"^SKIPPED \[\d+\] (\S+?):\d+: (.*)$")
MISSING = re.compile(r"No such file|not checked out|is not placed|does not exist|not found|lacks|needs a pack|no application checkout|compute is off", re.I)


def parse_log(text: str) -> set[tuple[str, str]]:
    out = set()
    for line in text.splitlines():
        m = LOG_LINE.match(line.strip())
        if m:
            out.add((m.group(1).lstrip("./").replace("../", ""), m.group(2).strip()))
    return out


def _where(tc: ET.Element) -> str:
    """A testcase's place: pytest's file attribute; else a surefire/failsafe class (com.x.Y: a Java class starts its last segment upper-case) as com/x/Y.java; else a dotted pytest module as .py."""
    if tc.get("file"):
        return tc.get("file")
    cls = tc.get("classname") or ""
    last = cls.rsplit(".", 1)[-1]
    return cls.replace(".", "/") + (".java" if last[:1].isupper() else ".py")


def parse_junit(path: Path) -> set[tuple[str, str]]:
    """The skipped testcases of a JUnit XML file (pytest --junitxml, or surefire/failsafe TEST-*.xml): (place, reason); a directory is every TEST-*.xml under it."""
    if path.is_dir():
        out: set[tuple[str, str]] = set()
        for x in sorted(path.rglob("TEST-*.xml")):
            out |= parse_junit(x)
        return out
    out = set()
    for tc in ET.parse(path).getroot().iter("testcase"):
        sk = tc.find("skipped")
        if sk is not None:
            out.add((_where(tc), (sk.get("message") or (sk.text or "")).strip()))
    return out


def collect(paths: list[Path]) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for p in paths:
        found |= parse_junit(p) if p.suffix == ".xml" or p.is_dir() else parse_log(p.read_text(encoding="utf-8", errors="replace"))
    return found


def load_known(path: Path) -> list[tuple[str, str, str]]:
    rows = []
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines():
            if raw.strip() and not raw.lstrip().startswith("#"):
                cols = [c.strip() for c in raw.split("\t")]
                if len(cols) >= 3 and cols[0] and cols[1] and cols[2]:
                    rows.append((cols[0], cols[1], cols[2]))
    return rows


def judge(skips: set[tuple[str, str]], known: list[tuple[str, str, str]]) -> tuple[list[str], list[str]]:
    """(unknown skips, missing-artefact skips), each a printable line."""
    unknown, missing = [], []
    for where, reason in sorted(skips):
        if MISSING.search(reason):
            missing.append(f"{where}: {reason}")
        if not any(where.endswith(f) and frag in reason for f, frag, _ in known):
            unknown.append(f"{where}: {reason}")
    return unknown, missing
