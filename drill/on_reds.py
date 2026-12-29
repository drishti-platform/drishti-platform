#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The browser tests with the Rupaka pages on ran to the end: may leg on go green but for the one known issue?

  drill/on_reds.py <known file> <junit xml> [<junit xml> ...]

rc 0: every report reads and holds a passed test, and no test is red but those of KNOWNS, each red with its own words. rc 1: anything else, one line each: another red test, the known one red with other words, an error
at set-up, a report that is missing or does not read. The accepted red is written to <known file> (test, its words), which the end check (stages.py judge) names under a heading of its own; the file is
empty when nothing is red. KNOWN is the Studio's fragment at a newer level than the report it is put into: a known issue of the i12 release notes (the lead, 2026-12-20). It is one test, not its file.
"""
import sys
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


def judge(reports: list[Path]) -> tuple[list[str], dict[str, str], str]:
    """(what stops the leg, the accepted red with its words, the counts)."""
    bad, known, passed, red = [], {}, 0, 0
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
                else:
                    bad.append(f"{name}: {x.tag}: {said[:300]}")
    return bad, known, f"{passed} passed, {red} red in {len(reports)} report(s)"


def main(argv: list[str]) -> int:
    out = Path(argv[0])
    out.write_text("", encoding="utf-8")
    bad, known, counts = judge([Path(x) for x in argv[1:]])
    print(f"== browser tests with the Rupaka pages: {counts}")
    for x in bad:
        print(f"   STOP {x}")
    for name, words in known.items():
        print(f"   {'known red, not accepted beside the others' if bad else 'KNOWN RED, accepted, not green'}: {name}: {words}")
    if not bad:
        out.write_text("".join(f"{n}\t{w}\n" for n, w in known.items()), encoding="utf-8")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
