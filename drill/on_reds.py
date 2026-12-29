#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The browser tests with the Rupaka pages on ran to the end: may leg on go green but for the one known issue?

  drill/on_reds.py <known file> <junit xml> [<junit xml> ...] [--again DIR]
  drill/on_reds.py again <DIR> <python> <junit xml> [<junit xml> ...]

again: the flake handling of the other legs (the framework's drill_plan.py rerun): the red tests of the reports run once more, file by file, each file
alone in its own process with one worker (DIR/on-again-<file>.log and .xml); run from the home the reports were made in. With --again DIR, a test that
was red and passed in DIR's report of its file is FLAKY: named, written to DIR/flakes.log, not a stop; one red again (or not run again) stops as before.

rc 0: every report reads and holds a passed test, and no test is red but those of KNOWNS, each red with its own words. rc 1: anything else, one line each: another red test, the known one red with other words, an error
at set-up, a report that is missing or does not read. The accepted red is written to <known file> (test, its words), which the end check (stages.py judge) names under a heading of its own; the file is
empty when nothing is red. KNOWN is the Studio's fragment at a newer level than the report it is put into: a known issue of the i12 release notes (the lead, 2026-12-20). It is one test, not its file.
"""
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

KNOWN = ("test_rupaka_studio_browser", "test_an_author_finds_a_fragment_previews_and_inserts_it")
WORDS = "RCH-2008: fragment core/data-table@1 is written for Rachana 1.8 and the Sutra that uses it for 1.7"
#: S13 (Fable, 2026-12-29): after Reset a superseded run's cancellation (DRS-9083 "replaced by a newer selection") is painted on the trades card over the newer
#: answer, so the card holds no value: a known limitation of the S13 release notes, fixed in S14. One test, only with the words of its wait for the card's value
KNOWN_RESET = ("test_rupaka_reports_browser", "test_a_bookmark_and_reset_go_through_the_page_route_and_the_row_shows_the_servers_values")
WORDS_RESET = 'waiting for locator("[data-visual=\\"trades\\"] :is(.bi-card-value, .dv-metric-value)")'
#: every accepted red: (file, test) -> the words its report must hold
KNOWNS = {KNOWN: WORDS, KNOWN_RESET: WORDS_RESET}


#: one file's re-run may take this long (seconds); a hung browser must fail the leg, not block it
AGAIN_LIMIT = 900


def cases_of(f: Path) -> list:
    return list(ET.parse(f).getroot().iter("testcase"))


def is_red(c) -> bool:
    return any(x.tag in ("failure", "error") for x in c)


def test_id(c, root: Path) -> tuple[str, str] | None:
    """(file, pytest id) of a JUnit test case: the classname is the file's path with dots (and the class, if any); None when no file of it is under root."""
    parts = (c.get("classname") or "").split(".")
    for i in range(len(parts), 0, -1):
        f = "/".join(parts[:i]) + ".py"
        if (root / f).is_file():
            return f, "::".join([f, *parts[i:], c.get("name") or ""])
    return None


def again(out: Path, python: str, reports: list[Path], root: Path | None = None) -> int:
    """Every red test of the reports once more, file by file, one process and one worker each. rc 0 when every file passed again."""
    root, out = root or Path.cwd(), out
    out.mkdir(parents=True, exist_ok=True)
    by_file: dict[str, list[str]] = {}
    for f in reports:
        try:
            cases = cases_of(f)
        except (OSError, ET.ParseError):
            continue
        for c in cases:
            if is_red(c) and (t := test_id(c, root)):
                by_file.setdefault(t[0], []).append(t[1])
    rc = 0
    for f, ids in by_file.items():
        stem = Path(f).stem
        began = time.monotonic()
        with (out / f"on-again-{stem}.log").open("w", encoding="utf-8") as fh:
            r = subprocess.run(["timeout", "--kill-after=30", str(AGAIN_LIMIT), python, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "-n", "0",
                                "--junitxml", str(out / f"on-again-{stem}.xml"), *dict.fromkeys(ids)], cwd=root, stdout=fh, stderr=subprocess.STDOUT, check=False).returncode
        print(f"== on: re-ran {len(ids)} red test(s) of {f} alone in {time.monotonic() - began:.0f} s: {'passed' if r == 0 else f'red again (exit {r})'}")
        rc |= int(r != 0)
    if not by_file:
        print("== on: no red test to re-run")
    return rc


def passed_again(folder: Path | None) -> set[str]:
    """classname.name of every test that passed in a re-run report of the folder."""
    out: set[str] = set()
    for f in sorted(folder.glob("on-again-*.xml")) if folder and folder.is_dir() else []:
        try:
            out |= {f"{c.get('classname')}.{c.get('name')}" for c in cases_of(f) if not any(x.tag in ("failure", "error", "skipped") for x in c)}
        except (OSError, ET.ParseError):
            continue
    return out


def judge(reports: list[Path], again_dir: Path | None = None) -> tuple[list[str], dict[str, str], str, list[str]]:
    """(what stops the leg, the accepted red with its words, the counts, the flaky tests: red, then passed alone in their file)."""
    bad, known, passed, red, flaky = [], {}, 0, 0, []
    good_again = passed_again(again_dir)
    for f in reports:
        try:
            cases = list(ET.parse(f).getroot().iter("testcase"))
        except (OSError, ET.ParseError) as e:
            bad.append(f"{f.name}: the report does not read: {e}")
            continue
        good = [c for c in cases if not any(x.tag in ("failure", "error", "skipped") for x in c)]
        passed += len(good)
        if not good:
            bad.append(f"{f.name}: no test passed")
        for c in cases:
            name = f"{c.get('classname')}.{c.get('name')}"
            for x in (x for x in c if x.tag in ("failure", "error")):
                red += 1
                said = " ".join(((x.get("message") or "") + " " + (x.text or "")).split())
                words = KNOWNS.get(((c.get("classname") or "").rpartition(".")[2], c.get("name")))
                if x.tag == "failure" and words and words in said:
                    known[name] = words
                elif name in good_again:
                    flaky.append(name)
                else:
                    bad.append(f"{name}: {x.tag}: {said[:300]}")
    return bad, known, f"{passed} passed, {red} red in {len(reports)} report(s)", flaky


def main(argv: list[str]) -> int:
    if argv and argv[0] == "again":
        return again(Path(argv[1]), argv[2], [Path(x) for x in argv[3:]])
    again_dir = None
    if "--again" in argv:
        i = argv.index("--again")
        again_dir, argv = Path(argv[i + 1]), argv[:i] + argv[i + 2:]
    out = Path(argv[0])
    out.write_text("", encoding="utf-8")
    bad, known, counts, flaky = judge([Path(x) for x in argv[1:]], again_dir)
    print(f"== browser tests with the Rupaka pages: {counts}")
    if flaky:
        with (again_dir / "flakes.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} leg on\n" + "".join(f"{t}\n" for t in flaky))
    for t in flaky:
        print(f"   FLAKY (red, then passed alone in its file; {again_dir / 'flakes.log'}): {t}")
    for x in bad:
        print(f"   STOP {x}")
    for name, words in known.items():
        print(f"   {'known red, not accepted beside the others' if bad else 'KNOWN RED, accepted, not green'}: {name}: {words}")
    if not bad:
        out.write_text("".join(f"{n}\t{w}\n" for n, w in known.items()), encoding="utf-8")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
