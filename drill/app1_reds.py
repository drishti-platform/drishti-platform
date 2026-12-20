#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The unit tests of the first application after its build ran to the end over every module (maven.test.failure.ignore): may leg app1 go on?

  drill/app1_reds.py <checkout> <known file>

rc 0: every test class of the source has its report and no test is red, or the only red one is KNOWN, failed by an assertion. rc 1: anything else, one line each: a second red, an error instead of an
assertion, a skipped test, a class without a report, a report without a class, a report that does not read. The accepted red is written to <known file> (class.method, what the assertion said), which the end check
(stages.py judge) names under a heading of its own; the file is empty when nothing is red. The lead accepted this one test for i12 (2026-12-20); no other may be added here without the same word.
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KNOWN = "com.ash.drishtiplatform.banking.var.VarPvStreamEngineRouteTest.aRestartReplaysTheTopicAndAppliesNothingAgain"
NAMED = re.compile(r"Test.*|.*(Test|Tests|TestCase)")                     # the names Maven's test run takes by itself
TEST = re.compile(r"@(Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")
ASSERTION = re.compile(r"(^|\.)Assertion(FailedError|Error)$|\.MultipleFailuresError$")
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
    """(what stops the leg, the accepted red with its words, the counts)."""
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
                    reds.append((name, x.tag, x.get("type") or "", " ".join((x.get("message") or x.text or "").split())[:300]))
                elif x.tag == "skipped":
                    skipped.append(name)
    bad += [f"{c}: no report, so it did not run to its end" for c in sorted(source - ran)] + [f"{c}: a report without a test class in the source" for c in sorted(ran - source)]
    if not source:
        bad.append("no test class in the source: is this the application's checkout?")
    bad += [f"{n}: skipped (this set has no skip)" for n in skipped]
    known = [r for r in reds if r[0] == KNOWN and r[1] == "failure" and ASSERTION.search(r[2])][:1]
    bad += [f"{n}: {tag} {kind}: {words}" for n, tag, kind, words in (r for r in reds if r not in known)]
    if len(reds) > len(known) + sum(r not in known for r in reds):
        bad.append(f"{KNOWN}: red more than once")
    return bad, [(r[0], r[3]) for r in known], f"{len(ran)} of {len(source)} test classes have a report, {tests} tests, {len(reds)} red, {len(skipped)} skipped"


def main(argv: list[str]) -> int:
    checkout, out = Path(argv[0]).resolve(), Path(argv[1])
    out.write_text("", encoding="utf-8")
    bad, known, counts = judge(checkout)
    print(f"== app1 unit tests: {counts}")
    for x in bad:
        print(f"   STOP {x}")
    for name, words in known:
        print(f"   {'known red, not accepted beside the others' if bad else 'KNOWN RED, accepted by the lead for i12, not green'}: {name}: {words}")
    if not bad:
        out.write_text("".join(f"{n}\t{w}\n" for n, w in known), encoding="utf-8")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
