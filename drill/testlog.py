#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""testlog.py: reads what a drill's legs wrote about single tests, for drill/evidence.py. One row per test: leg, part, name, seconds, outcome, at.

Three sources: the framework drill's journal (journal.jsonl: id, lane = part, seconds, outcome), JUnit XML of pytest (<logs>/<group>/proof-legs/**.xml) and the
Maven reports in the drill's clones (**/surefire-reports/TEST-*.xml, failsafe too). Read only; standard library only. A file that cannot be read is named in
``problems``, never skipped in silence."""
from __future__ import annotations

import json
import os
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

#: a clone whose Maven reports belong to one leg whenever they were written; drishti is decided by the leg's time window, every other repository is libs
REPO_LEG = {"drishti-banking": "app1", "drishti-genomics": "app2", "drishti-rupaka": "rupaka"}
FRAMEWORK_REPO, LIBS_LEG = "drishti", "libs"


@dataclass
class Test:
    leg: str
    part: str
    name: str
    seconds: float
    outcome: str      # passed | failed | skipped
    at: float = 0.0   # when the record was written: the last one of a test says how it ended


def read_journal(path: Path, leg: str, problems: list[str]) -> list[Test]:
    """The rows of a drill journal that are single tests (app1's journal holds parts, not tests: no "id", left out). Lines are in the order they happened."""
    out: list[Test] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        problems.append(f"{path}: {e.strerror}")
        return out
    for n, line in enumerate(lines, 1):
        try:
            r = json.loads(line)
            if "id" not in r:
                continue
            out.append(Test(leg, r.get("lane") or "gate", r["id"], float(r.get("seconds") or 0), r.get("outcome", "?"), float(n)))
        except (ValueError, TypeError, AttributeError):
            problems.append(f"{path}:{n}: not a journal line")
    return out


def read_xml(path: Path, leg: str, part: str, problems: list[str]) -> list[Test]:
    """JUnit / surefire XML: one row per <testcase>. A collection skip (no class name) is not a test."""
    try:
        root, at = ET.parse(path).getroot(), path.stat().st_mtime
    except (ET.ParseError, OSError) as e:
        problems.append(f"{path}: cannot be read ({type(e).__name__})")
        return []
    out = []
    for c in root.iter("testcase"):
        kinds = {x.tag for x in c}
        outcome = "failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds else "passed"
        cls, name = c.get("classname", ""), c.get("name", "?")
        if not cls and outcome == "skipped":
            continue
        out.append(Test(leg, part, f"{cls}#{name}" if cls else name, float((c.get("time") or "0").replace(",", "")), outcome, at))
    return out


def junit_tests(logs: Path, legs: tuple[str, ...], problems: list[str]) -> list[Test]:
    """The pytest XML a leg wrote into its proof-legs folder. The leg is the file name's first word when that names a leg (on-main.xml), else the group folder;
    the part is the file's name, the reruns (on-again/) count under the name of the file they run again."""
    out = []
    for f in sorted(logs.rglob("*.xml")):
        rel = f.relative_to(logs).parts
        if "proof-legs" not in rel:
            continue
        head = f.stem.split("-")[0]
        leg = head if head in legs else rel[0]
        out += read_xml(f, leg, "rerun" if f.parent.name.endswith("-again") else f.stem, problems)
    return out


def _window_leg(at: float, windows: list[tuple[str, float, float]], wanted: tuple[str, ...]) -> str | None:
    hit = [(start, leg) for leg, start, end in windows if leg in wanted and start <= at <= end + 1]
    return max(hit)[1] if hit else None


def maven_tests(clones: Path, windows: list[tuple[str, float, float]], skip_framework: bool, problems: list[str]) -> list[Test]:
    """The Maven reports under <clones>/<repository>. ``windows``: (leg, start, end) of every leg run. Part = the repository and its module folder.
    ``skip_framework``: the framework's own tests are in its journal already; reports of drishti outside another leg's window are then left out."""
    out = []
    if not clones.is_dir():
        problems.append(f"{clones}: no such folder")
        return out
    for repo in sorted(p for p in clones.iterdir() if p.is_dir() and not p.is_symlink()):
        for folder, dirs, files in os.walk(repo):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv")]
            if os.path.basename(folder) not in ("surefire-reports", "failsafe-reports"):
                continue
            module = Path(folder).parent.parent.relative_to(repo).as_posix()
            part = repo.name if module == "." else f"{repo.name}/{module}"
            for name in sorted(files):
                if not (name.startswith("TEST-") and name.endswith(".xml")):
                    continue
                f = Path(folder, name)
                leg = REPO_LEG.get(repo.name, LIBS_LEG)
                if repo.name == FRAMEWORK_REPO:
                    leg = _window_leg(f.stat().st_mtime, windows, ("cluster", "p1b", "on", "stores")) or "framework"
                    if leg == "framework" and skip_framework:
                        continue
                out += read_xml(f, leg, part, problems)
    return out


def journal_red(path: Path, commit: str) -> tuple[list[str], int]:
    """(the tests whose last line at the commit failed, the tests with a line at the commit): the framework leg's verdict from its journal, never
    from the drill's exit code. A class-level line ("pkg.Cls#", a fork that died) counts only until a test of that class has a later line."""
    last: dict[tuple[str, str], str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return [], 0
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or "id" not in r or r.get("commit") != commit:
            continue
        lane, i = r.get("lane") or "gate", str(r["id"])
        if not i.endswith("#") and "#" in i:
            last.pop((lane, i.split("#", 1)[0] + "#"), None)
        last[(lane, i)] = r.get("outcome", "?")
    return sorted(f"{lane}: {i}" for (lane, i), o in last.items() if o == "failed"), len(last)


def main(argv: list[str]) -> int:
    """testlog.py red --journal FILE --commit SHA: rc 1 when a test's last line at the commit failed, or no test has a line at the commit."""
    import argparse
    ap = argparse.ArgumentParser(prog="testlog.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("red")
    r.add_argument("--journal", required=True, type=Path)
    r.add_argument("--commit", required=True)
    a = ap.parse_args(argv)
    failed, n = journal_red(a.journal, a.commit)
    for f in failed:
        print(f"== FAILED in the journal: {f}")
    if not n:
        print(f"== no test of commit {a.commit[:10]} in the journal {a.journal}: no test ran")
    return 1 if failed or not n else 0


def stamp(text: str) -> float:
    """"2026-12-29 22:41:23" (the local time the kit writes) as seconds."""
    return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))


def last_of_each(tests: list[Test]) -> tuple[list[Test], list[Test]]:
    """(one row per test as it ended, the tests that failed once and passed later). A test is its leg and name: a rerun in another file replaces the first run."""
    last: dict[tuple[str, str], Test] = {}
    red: set[tuple[str, str]] = set()
    for t in sorted(tests, key=lambda t: t.at):
        k = (t.leg, t.name)
        if t.outcome == "failed":
            red.add(k)
        prev = last.get(k)
        if prev and t.part == "rerun":
            t = Test(t.leg, prev.part, t.name, t.seconds, t.outcome, t.at)
        last[k] = t
    return list(last.values()), [last[k] for k in sorted(red) if last[k].outcome == "passed"]


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
