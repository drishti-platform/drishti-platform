#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The unit tests of the first application after its build ran to the end over every module (maven.test.failure.ignore): may leg app1 go on?

  drill/app1_reds.py <checkout> <known file>

rc 0: every test class of the source has its report and no test is red outside the classes of KNOWN. rc 1: anything else, one line each: a red test of any other class, a skipped test (of any class), a class
without a report (also one of KNOWN: it has to run to its end), a report without a class, a report that does not read. Every accepted red is written to <known file> (class.method, failure or error and its words),
which the end check (stages.py judge) names under a heading of its own; the file is empty when nothing is red. KNOWN holds the two classes of the intraday PV stream: intraday does not hold back i12 (the owner,
2026-12-20), it is corrected in i13; no other class may be added here without the same word.
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KNOWN = frozenset(f"com.ash.drishtiplatform.banking.var.{c}" for c in ("VarPvStreamTest", "VarPvStreamEngineRouteTest"))
NAMED = re.compile(r"Test.*|.*(Test|Tests|TestCase)")                     # the names Maven's test run takes by itself
TEST = re.compile(r"@(Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")
OWN_RUN = "tests"                                                        # tests/it: run by the parts goldens and it, not by the build


def in_source(checkout: Path) -> set[str]:
    """The test classes that the build has to run: named as a test, not abstract, with a test of its own or of a class it extends."""
    found = {}
    for f in checkout.glob("**/src/test/java/**/*.java"):
        at = f.relative_to(checkout).parts
        if at[0] == OWN_RUN or "target" in at[:at.index("src")]:
            continue
        text = f.read_text(encoding="utf-8")
        parent = re.search(rf"\bclass\s+{re.escape(f.stem)}\b[^{{]*?\bextends\s+(?:[\w.]*\.)?(\w+)", text)
        found[".".join(at[at.index("java", at.index("src")) + 1:])[:-5]] = (bool(TEST.search(text)), parent and parent[1], bool(re.search(rf"\babstract\s+class\s+{re.escape(f.stem)}\b", text)))
    by_name = {}
    for name in found:
        by_name.setdefault(name.rpartition(".")[2], []).append(name)

    def tests(name: str, seen: tuple = ()) -> bool:
        own, parent, _ = found[name]
        return own or any(tests(p, (*seen, name)) for p in by_name.get(parent, []) if p not in (*seen, name))
    return {n for n, (_, _, abstract) in found.items() if NAMED.fullmatch(n.rpartition(".")[2]) and not abstract and tests(n)}


def judge(checkout: Path) -> tuple[list[str], list[tuple[str, str]], str]:
    """(what stops the leg, the accepted reds with their words, the counts)."""
    source, ran, bad, reds, tests, skipped = in_source(checkout), set(), [], [], 0, []
    for f in sorted(checkout.glob("**/target/surefire-reports/TEST-*.xml")):
        if f.relative_to(checkout).parts[0] == OWN_RUN:
            continue
        ran.add(f.name[5:-4].split("$")[0])
        try:
            suite = ET.parse(f).getroot()
        except ET.ParseError as e:
            bad.append(f"{f.name}: the report does not read: {e}")
            continue
        cases = list(suite.iter("testcase"))
        if not cases:
            bad.append(f"{f.name}: the report holds no test")
        tests += len(cases)
        if sum(int(suite.get(k) or 0) for k in ("failures", "errors")) != sum(1 for c in cases for x in c if x.tag in ("failure", "error")):
            bad.append(f"{f.name}: its count of failures is not the number it names")
        for c in cases:
            name = f"{c.get('classname')}.{c.get('name') or ''}"
            for x in c:
                if x.tag in ("failure", "error"):
                    reds.append((c.get("classname") or "", name, x.tag, x.get("type") or "", " ".join((x.get("message") or x.text or "").split())[:300]))
                elif x.tag == "skipped":
                    skipped.append(name)
    bad += [f"{c}: no report, so it did not run to its end" for c in sorted(source - ran)] + [f"{c}: a report without a test class in the source" for c in sorted(ran - source)]
    if not source:
        bad.append("no test class in the source: is this the application's checkout?")
    bad += [f"{n}: skipped (this set has no skip)" for n in skipped]
    bad += [f"{n}: {tag} {kind}: {words}" for cls, n, tag, kind, words in reds if cls not in KNOWN]
    return bad, [(n, f"{tag} {kind}: {words}") for cls, n, tag, kind, words in reds if cls in KNOWN], f"{len(ran)} of {len(source)} test classes have a report, {tests} tests, {len(reds)} red, {len(skipped)} skipped"


def main(argv: list[str]) -> int:
    checkout, out = Path(argv[0]).resolve(), Path(argv[1])
    out.write_text("", encoding="utf-8")
    bad, known, counts = judge(checkout)
    print(f"== app1 unit tests: {counts}")
    for x in bad:
        print(f"   STOP {x}")
    for name, words in known:
        print(f"   {'known red, not accepted beside the others' if bad else 'KNOWN RED, accepted for i12, not green'}: {name}: {words}")
    if not bad:
        out.write_text("".join(f"{n}\t{w}\n" for n, w in known), encoding="utf-8")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
