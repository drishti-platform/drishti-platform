#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The skipped tests of a library's Maven build, read from its reports: each one must be on the list drill/lib-skips-known.tsv (library, class.method, why), or the build is red.
A test that needs a folder and isn't given it skips without a word in the result, and the leg would stay green.

  drill/lib_skips.py <checkout>        rc 0: none, or only known ones; rc 1: the others, one line each
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KNOWN = Path(__file__).with_name("lib-skips-known.tsv")


def skipped(checkout: Path) -> list[tuple[str, str]]:
    """(class.method, the reason the test gave) of every skipped test of the last build."""
    out = []
    for kind in ("surefire-reports", "failsafe-reports"):
        for f in sorted((checkout / "java").rglob(f"target/{kind}/TEST-*.xml")):
            for case in ET.parse(f).getroot().iter("testcase"):
                s = case.find("skipped")
                if s is not None:
                    out.append((f"{case.get('classname')}.{case.get('name') or ''}".rstrip("."), " ".join((s.get("message") or s.text or "").split())[:200]))
    return out


def known(library: str, file: Path = KNOWN) -> set[str]:
    rows = [x.split("\t") for x in file.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    return {r[1].strip() for r in rows if r[0].strip() == library}


def unknown(checkout: Path, file: Path = KNOWN) -> list[tuple[str, str]]:
    ok = known(checkout.name, file)
    return [(t, why) for t, why in skipped(checkout) if t.split("(")[0] not in ok]


def main(argv: list[str]) -> int:
    at = Path(argv[0]).resolve()
    if not any((at / "java").rglob("TEST-*.xml")):
        print(f"== skips {at.name}: no test report under java/: nothing shows that a test ran")
        return 1
    n, bad = len(skipped(at)), unknown(at)
    print(f"== skips {at.name}: {n} skipped, {len(bad)} not on the list {KNOWN.name}")
    for t, why in bad:
        print(f"   {t}: {why or 'no reason given'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
