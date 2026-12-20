#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""A drill in stages: every leg notes the commits it ran on, and the end judges them against the final commits.

  drill/stages.py begin <logs> <root> <leg>        (chain.sh) the commit of every clone at the leg's start
  drill/stages.py end   <logs> <root> <leg> <rc>   (chain.sh) one line in <logs>/legs-shas.jsonl; rc 1 when a clone the leg reads moved, or held changed files, meanwhile
  drill/stages.py judge <base> <root> <shas> [--docs-ok]      (DRILL_COUNTED names the side parts' file)
        <shas> is the cut's file (folder repository branch commit). For each leg the LAST line of <base>/*/legs-shas.jsonl counts: it is green, and every
        repository the leg reads (READS) is at the final commit, or differs from it only outside the paths the leg reads. A difference in documents alone
        (*.md, docs/) is named, and is red without --docs-ok. rc 0 = every leg is green for the final commits.
        Leg stores is judged store by store (<base>/*/stores.tsv; it may run in parts, DRILL_STORES): Delta, Iceberg and files block like every leg. PostgreSQL, Aerospike and the side part
        lake-containers do not (owner, 2026-12-20): red or not run, they stand under a heading of their own, never among the green lines.
        One red of store files is accepted the same way (owner, 2026-12-20): the lake's configuration refuses a whole lake on plain files. It has to be exactly that (files_refused
        reads the log of the lake's build, kept in <base>/*/files-run); any other red of files, or a files run that is missing, stops.
        The framework's last run may hold a few parts only: what its own drill still has open (a part that did not pass at the commit, a test whose last result is red) needs a line in
        <base>/fw-repeats.tsv (part or test, 'green again' or 'known red', the log that shows it, words). Without one, or without that log, it is red.
        app1 may end red and stand all the same (app1_open): every part passed when it last ran (the goldens alone afterwards; lake, console and browser whole on the final commits), but for its integration tests, whose only reds are the two of
        APP1_TEST with the words APP1_WORDS (the test writes a settings file the server has to refuse), and the corrected class is green on the final commit of Banking, but for APP1_KNOWN with its
        words (the owner's decision): that one is listed as known red.
        A repository may move once between the legs for a correction that was decided to need one leg only: drill/moved-between-legs.tsv (repository, commit before, commit after, the leg that
        runs again, one changed file a line). The other legs stand when they ran on the commit before, the final one is the commit after, and what changed is exactly those files."""
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from run_id import LEGS, commits

MOVES = Path(__file__).with_name("moved-between-legs.tsv")

ALL = ("",)
BLOCKING, KNOWN = ("delta", "iceberg", "files"), ("postgres", "aerospike")
ON_HEADING = "Known red, not green (the lead, 2026-12-20; drill/on_reds.py): a known issue of the release notes"
MOVED_HEADING = "Moved between the legs by decision (drill/moved-between-legs.tsv): exactly these files, proven by the leg that ran again"
RED_HEADING = "Known red, intraday, does not block (owner 2026-12-20), not green (drill/app1_reds.py): the rest of app1 ran on"
FW_HEADING = "Framework: red in its own drill at first, settled by a repeat outside it or a known red by name"
APP1_KNOWN_HEADING = "Known red, not green (owner, 2026-12-20): a known limitation, handled in i13"
APP1_HEADING = "app1: red in its own run, settled by name (the lead, 2026-12-20): the goldens passed in a run of their own, the test's own fault passed corrected on the final commit, but for the known red below"
FILES_HEADING = "Known red, not green (owner 2026-12-20): a whole lake on plain files cannot be configured, a known issue of the release notes"
REFUSED = "format files: delta, iceberg, postgres or aerospike"
HEADING = "Known, does not block (owner 2026-12-20): PostgreSQL and Aerospike, each a known issue of the release notes unless green"
_BASE = {"drishti-tools": ALL, "drishti-rachana": ALL, "drishti-elements": ALL}
_LIBS = {**_BASE, **{r: ALL for r in ("drishti-math", "drishti-lake", "drishti-api", "drishti-engines", "drishti-risk", "drishti-ai")}}
# the framework's own tests read the Rupaka checkout beside it: its console part, its controllers and its pages' tests
_FW = {**_LIBS, "drishti": ALL, "drishti-rupaka": ("console-plugin", "modules")}
_KIT = ("drill/chain.sh", "drill/drill.env", "drill/legs/lib.sh")
#: leg -> repository -> the paths the leg reads there ("" = all of it). A repository that is not named is not read
READS = {
    "libs": {**_LIBS, "drishti-banking": ("testdata/market-risk", "testdata/counterparty-risk", "modules/banking/packs/market-risk")},
    "extras": {**_BASE, "drishti-genui-sample": ALL},
    **{x: _FW for x in ("framework", "homes", "stores", "p1b", "ai", "cluster")},
    "app2": {**_FW, "drishti-genomics": ALL},
    "rupaka": {**_FW, "drishti-rupaka": ALL, "drishti-banking": ALL},
    "on": {**_FW, "drishti-rupaka": ALL},
    "app1": {**_FW, "drishti-rupaka": ALL, "drishti-banking": ALL},
}


def reads(leg: str) -> dict[str, tuple[str, ...]]:
    return {**READS[leg], "drishti-platform": (*_KIT, f"drill/legs/{leg}.sh", *(f"drill/{leg}_reds.py" for x in ("app1", "on") if x == leg))}


def git(repo: Path, *a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)


def begin(logs: Path, root: Path, leg: str) -> int:
    (logs / f"leg-start-{leg}.shas").write_text(json.dumps({"at": time.strftime("%F %T"), "commits": commits(root)}), encoding="utf-8")
    return 0


def end(logs: Path, root: Path, leg: str, rc: int) -> int:
    was, now, bad = json.loads((logs / f"leg-start-{leg}.shas").read_text(encoding="utf-8")), commits(root), []
    for r in reads(leg):
        if was["commits"].get(r) != now.get(r):
            bad.append(f"{r} moved from {str(was['commits'].get(r))[:10]} to {str(now.get(r))[:10]}")
        elif r in now and (ch := git(root / r, "status", "--porcelain", "--untracked-files=no").stdout.split("\n")[0]):
            bad.append(f"{r} holds changed files ({ch.strip()})")
    line = {"leg": leg, "rc": rc or (1 if bad else 0), "start": was["at"], "end": time.strftime("%F %T"), "commits": was["commits"], "bad": bad}
    with (logs / "legs-shas.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
    for b in bad:
        print(f"== leg {leg}: {b} while it ran: it proves no commit")
    return 1 if bad else 0


def changed(repo: Path, a: str, b: str, paths: tuple[str, ...]) -> list[str]:
    r = git(repo, "diff", "--name-only", "--no-renames", a, b, "--", *(p for p in paths if p))
    if r.returncode:
        raise SystemExit(f"{repo}: git cannot compare {a[:10]} with {b[:10]}: {r.stderr.strip()[-200:]}")
    return r.stdout.split("\n")[:-1]


def is_doc(path: str) -> bool:
    return path.endswith(".md") or path.startswith("docs/")


def decisions() -> list[list[str]]:
    """The lines of moved-between-legs.tsv: repository, commit before, commit after, the leg that runs again, one changed file."""
    rows = [x.split("\t") for x in MOVES.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")] if MOVES.is_file() else []
    if any(len(r) != 5 for r in rows):
        raise SystemExit(f"{MOVES}: a line needs five words, separated by tabs")
    return rows


def decided(root: Path, repo: str, a: str, b: str, leg: str) -> set[str]:
    """The files whose change from a to the final commit b was decided to need no run of this leg. The decision names its own commit after; a final commit beyond it (a merge, documents)
    keeps the decision only when it changes no code but the files named, and these are as they were decided."""
    for to in dict.fromkeys(m[2] for m in decisions() if m[:2] == [repo, a] and m[3] != leg):
        named = {m[4] for m in decisions() if m[:3] == [repo, a, to] and m[3] != leg}
        code = {f for f in changed(root / repo, a, b, ALL) if not is_doc(f)}
        if named == set(changed(root / repo, a, to, ALL)) and code == {f for f in named if not is_doc(f)} and not code & set(changed(root / repo, to, b, ALL)):
            return named
    return set()


def moved(root: Path, row: dict, leg: str, final: dict[str, str], decisions_count: bool = True) -> tuple[list[str], list[str]]:
    """What changed between the commits of a run and the final ones, in what the leg reads: (code, documents)."""
    code, docs = [], []
    for r, paths in reads(leg).items():
        a, b = row["commits"].get(r), final.get(r)
        if not a or not b:
            code.append(f"{r}: no commit noted" if not a else f"{r}: no final commit")
        elif a != b:
            named = decided(root, r, a, b, leg) if decisions_count else set()
            files = [f for f in changed(root / r, a, b, paths) if f not in named]
            for into, some in ((code, [f for f in files if not is_doc(f)]), (docs, [f for f in files if is_doc(f)])):
                if some:
                    into.append(f"{r} {a[:10]}..{b[:10]} {len(some)} file(s): {', '.join(some[:4])}")
    return code, docs


def by_store(base: Path, rows: list[dict]) -> dict[str, dict]:
    """The last run of each store: its own rc, with the commits of the leg run it belongs to."""
    out = {}
    for f in base.glob("*/stores.tsv"):
        for at, store, rc, *_ in (x.split("\t") for x in f.read_text(encoding="utf-8").splitlines()):
            run = next((r for r in rows if r["leg"] == "stores" and r["start"] <= at <= r["end"]), None)
            if run and (store not in out or out[store]["end"] < at):
                out[store] = {"rc": 1 if run["bad"] else int(rc), "end": at, "commits": run["commits"], "bad": run["bad"]}
    return out


def files_refused(base: Path, row: dict | None) -> int:
    """How many tables the lake's configuration refused in the files run of this row, or 0 when the run was red for anything else: one build log, ended in the second of the row, every failure in
    it the refusal, and no table failed without it."""
    logs = list(base.glob("*/files-run/*.BUILD-failed.log"))
    if not row or row["rc"] == 0 or row["bad"] or len(logs) != 1:
        return 0
    lines = [x for x in logs[0].read_text(encoding="utf-8").splitlines() if x.strip()]
    ended = re.fullmatch(r"(\S+)T(\S+) lake_cache: exit 1 after \d+ s", lines[-1]) if lines else None
    if not ended or f"{ended[1]} {ended[2]}" != row["end"]:
        return 0
    failed = [re.match(r"\s*(\S+): failed (.*)$", x) for x in lines]
    words = [(m[1].split("/")[-1], m[2]) for m in failed if m]
    lost = [re.match(r"\s*(\S+?)(:| in )", x) for x in lines if x.endswith("(failed)")]
    refused = {t for t, _ in words}
    if not words or not all(w.endswith(f".yaml: {REFUSED}") for _, w in words) or not all(m and m[1].split("/")[-1] in refused for m in lost) or any("Traceback" in x for x in lines):
        return 0
    return len(refused)


def framework_open(base: Path, root: Path, row: dict | None) -> tuple[list[str], list[str]]:
    """What the framework's own drill has open at the commit of its last row: (the items settled outside it, the items nobody settled)."""
    logs, sha = root / "drishti/data/drill", (row or {}).get("commits", {}).get("drishti", "")
    state, tests = logs / "lanes-state.json", {}
    if not row or not state.is_file() or not (logs / "journal.jsonl").is_file():
        return [], ["its own drill's state is not there"] if row else []
    for x in (logs / "journal.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(x)
        if r["commit"] == sha:
            tests[r["id"]] = r["outcome"]
    left = [p for p, s in json.loads(state.read_text(encoding="utf-8")).items() if s.get("passed_at") != sha] + sorted(t for t, o in tests.items() if o not in ("passed", "skipped"))
    f = base / "fw-repeats.tsv"
    said = {r[0]: r[1:] for r in (x.split("\t") for x in f.read_text(encoding="utf-8").splitlines()) if len(r) == 4} if f.is_file() else {}
    good = {i: said[i] for i in left if i in said and said[i][0] in ("green again", "known red") and (base / said[i][1]).is_file()}
    return [f"{'RED ' if g[0] == 'known red' else ''}{i}: {' | '.join(g)}" for i, g in good.items()], [i for i in left if i not in good]


APP1_PARTS, APP1_LATER = ("preflight", "build", "pack", "install", "start", "goldens"), ("pack", "install", "lake", "console", "browser")
APP1_TEST, APP1_WORDS = "com.ash.drishtiplatform.banking.it.MarketRiskBuildTimeTest", "snapshot.hot: a whole number"
#: the classes that ran by themselves on Banking's last pack, and the one thing that pack changes: the limit of a date's build, 600 seconds instead of 300 (owner, 2026-12-20)
APP1_CLASSES = ("MarketRiskBuildTimeTest", "PackagedVarGoldenTest", "ExposureAccessEngineRouteTest", "VarSiteEngineFileTest", "ExposureUpgradedSiteTest")
APP1_NUMBER = ("modules/banking/engines/market-risk.yaml", "${DRISHTI_MARKET_RISK_REQUEST_SECONDS:300}", "${DRISHTI_MARKET_RISK_REQUEST_SECONDS:600}")
#: the one test that stays red when corrected, a known limitation by the owner's decision (its test date puts one book under two desks, which the engine refuses by design), only with these words
APP1_KNOWN = (f"{APP1_TEST}.theShippedLimitLetsTheSameBuildEndAndItIsMadeOnce", "names its nodes by their own value (ids: leaf)")


def reports(folder: Path, names: str = "TEST-*.xml") -> dict[str, tuple[str, str]]:
    """The tests of a folder of JUnit reports: class.method -> (passed, red or skipped; a red one's words)."""
    out = {}
    for f in sorted(folder.glob(names)):
        for t in ET.parse(f).getroot().iter("testcase"):
            bad = next((x for x in (t.find("failure"), t.find("error")) if x is not None), None)
            out[f"{t.get('classname')}.{t.get('name')}"] = ("red", f"{bad.get('message') or ''} {bad.text or ''}") if bad is not None else ("skipped" if t.find("skipped") is not None else "passed", "")
    return out


def one_number(repo: Path, a: str, b: str) -> bool:
    """Between the two commits Banking's product differs in APP1_NUMBER alone; tests and documents may differ (the moves file names them one by one)."""
    path, old, new = APP1_NUMBER
    if [f for f in changed(repo, a, b, ALL) if f != path and not is_doc(f) and "/src/test/" not in f and not f.startswith("tests/")]:
        return False
    was, now = (git(repo, "show", f"{c}:{path}").stdout for c in (a, b))
    return was.count(old) == 1 and now == was.replace(old, new)


#: the two browser tests that stay red in i12, known limitations (the lead, 2026-12-20), each only with these words of its report: the label of a masked name (no name reaches the reader), and
#: the drill-down from a year to its quarters (the server refuses it, as i11.3 did)
_CROSS = "tests.console.test_rupaka_reports_cross_browser."
APP1_BROWSER_KNOWN = {_CROSS + "test_an_analyst_sees_the_masked_name_as_dots_and_the_report_says_it_is_masked": "assert ['\u2013'] == ['Restricted']",
                      _CROSS + "test_the_ladder_drills_from_year_to_quarter_and_the_legs_matrix_has_totals": "Page.wait_for_function: Timeout 30000ms exceeded"}


def junit_file(f: Path) -> dict[str, tuple[str, str]]:
    """The tests of one JUnit report: class.method -> (passed, red or skipped; a red one's words); {} without the file."""
    return reports(f.parent, f.name) if f.is_file() else {}


def console_tests_only(repo: Path, a: str, b: str) -> bool:
    """From a to b only documents and the console's own tests changed: nothing a Java class or a package reads."""
    if not a or not b or git(repo, "cat-file", "-e", f"{a}^{{commit}}").returncode:
        return False
    return all(is_doc(f) or f.startswith("tests/console/") for f in changed(repo, a, b, ALL))


def app1_open(base: Path, root: Path, row: dict, final: dict[str, str], docs_ok: bool) -> tuple[list[str], list[str], list[str]]:
    """What a red app1 has open: (the reds settled by name, the known red, the items nobody settled). Its evidence is in <base>/apps/proof-legs: app1-parts.jsonl (the journal of its parts), app1-it (the
    reports of the integration tests and their log), app1-classes (the reports of the corrected class, and `commit`: the commit of Banking it ran on). Its lake, console and browser parts ran whole after the legs, on the final commits: app1-final.jsonl (their
    journal), app1-final.commits (every clone's commit, the same before and after) and app1-final.console.xml / .browser.xml (their tests: none red)."""
    at, banking = base / "apps/proof-legs", final.get("drishti-banking", "")
    if row["bad"] or not (at / "app1-parts.jsonl").is_file() or not (at / "app1-it/it.log").is_file():
        return [], [], ["its parts' journal or its integration tests' reports are not there"]
    lines = [json.loads(x) for x in (at / "app1-parts.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    key = [x for x in lines if x["part"] == "build"][-1]["key"] if any(x["part"] == "build" for x in lines) else ""
    part = {x["part"]: x["outcome"] for x in lines if x["key"] == key}
    open_ = [f"part {p}: {part.get(p, 'not run')}" for p in APP1_PARTS if part.get(p) != "passed"]
    good, known = [], []
    later, where = at / "app1-final.jsonl", at / "app1-final.commits"
    if later.is_file() and where.is_file():
        rows = [json.loads(x) for x in later.read_text(encoding="utf-8").splitlines() if x.strip()]
        rows = [x for x in rows if x["key"] == rows[-1]["key"]]                    # the last build's lines: drill.py puts the lake before each part that reads it, so a part may stand twice
        got = {x["part"]: x["outcome"] for x in rows}
        red_in = {p for p in ("console", "browser") if any(o == "red" for o, _ in junit_file(at / f"app1-final.{p}.xml").values())}
        open_ += [f"part {p} on the final commits: {got.get(p, 'not run')}" for p in APP1_LATER if got.get(p) != "passed" and not (got.get(p) == "failed" and p in red_in)]   # its red tests are judged below, one by one
        code, docs = moved(root, {"commits": json.loads(where.read_text(encoding="utf-8"))}, "app1", final)
        open_ += [f"its console and browser parts ran on other commits: {x}" for x in code + ([] if docs_ok else docs)]
        for p in ("console", "browser"):
            tests, again = (junit_file(at / f"app1-final.{p}{x}.xml") for x in ("", ".again"))
            if not tests or not set(again) <= set(tests):
                open_.append(f"part {p} on the final commits: {'no tests in its report' if not tests else 'its repeat holds tests the whole run did not have'}")
            if p == "browser" and again:                             # the files with a red test, whole, on the final commits (their tests were corrected)
                files = {t.rpartition(".")[0] for t, (o, _) in tests.items() if o == "red"}
                open_ += [f"part browser: {t} is missing in the repeat of its file" for t in tests if t.rpartition(".")[0] in files and t not in again]
                at2 = at / "app1-final.browser.again.commits"
                code, docs = moved(root, {"commits": json.loads(at2.read_text(encoding="utf-8")) if at2.is_file() else {}}, "app1", final, decisions_count=False)
                open_ += [f"the repeat of the browser files ran on other commits: {x}" for x in code + ([] if docs_ok else docs)]
            for t, (o, words) in {**tests, **again}.items():
                if o == "red" and p == "browser" and t in APP1_BROWSER_KNOWN and APP1_BROWSER_KNOWN[t] in words:
                    known.append(f"RED {t}: {APP1_BROWSER_KNOWN[t]}")
                elif o == "red" or (tests.get(t, ("",))[0] == "red" and o != "passed"):
                    open_.append(f"part {p} on the final commits: red: {t}")
                elif tests.get(t, ("",))[0] == "red":
                    good.append(f"{p} part: {t} red in the whole run, green again")
    else:
        open_.append("its lake, console and browser parts on the final commits: not run")
    ran, again = reports(at / "app1-it"), reports(at / "app1-classes")
    reds = {t: words for t, (o, words) in ran.items() if o == "red"}
    total = re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)$", (at / "app1-it/it.log").read_text(encoding="utf-8"), re.M)
    if not total or int(total[-1][0]) != len(ran) or int(total[-1][1]) + int(total[-1][2]) != len(reds):
        open_.append(f"the integration tests' reports ({len(ran)} tests, {len(reds)} red) are not what their log counts ({total[-1] if total else 'nothing'})")
    if part.get("it") != "passed" and not reds:
        open_.append("the integration tests are red without a red test")
    open_ += [f"skipped: {t}" for t, (o, _) in ran.items() if o == "skipped"]
    sha = (at / "app1-classes/commit").read_text(encoding="utf-8").strip() if (at / "app1-classes/commit").is_file() else ""
    start = row["commits"].get("drishti-banking", "")
    if not start or not banking or not one_number(root / "drishti-banking", start, banking):
        open_.append(f"drishti-banking {start[:10]}..{banking[:10]}: the product changes more, or other, than {APP1_NUMBER[2]}")
    else:
        good.append(f"drishti-banking {start[:10]} -> {banking[:10]}: the product changes one number, {APP1_NUMBER[1]} -> {APP1_NUMBER[2]} in {APP1_NUMBER[0]}")
    have = {t.rpartition(".")[0].rpartition(".")[2] for t in again}
    open_ += [f"class {c} did not run by itself on drishti-banking {banking[:10]}" for c in APP1_CLASSES if c not in have]
    still = {t: words for t, (o, words) in again.items() if o != "passed"}             # the corrected run: every test of the class green, but for the known one with its words
    late = [f"RED {t}: {APP1_KNOWN[1]}" for t, words in still.items() if t == APP1_KNOWN[0] and again[t][0] == "red" and APP1_KNOWN[1] in words]
    known += late
    whole = console_tests_only(root / "drishti-banking", sha, banking) and len(late) == len(still) and {t for t in ran if t.startswith(APP1_TEST + ".")} <= set(again)
    for t, words in reds.items():
        if t.rpartition(".")[0] == APP1_TEST and APP1_WORDS in words and whole:
            good += [f"{t}: {APP1_WORDS}; green corrected on drishti-banking {sha[:10]}"] if t not in still else []
        else:
            open_.append(f"red: {t}")
    return good, known, open_


def counted_rc(counted: Path | None, part: str, sha: str) -> str:
    """The last line of the counted parts' file for a part on this commit: its rc, or ''."""
    rows = [x.split("\t") for x in counted.read_text(encoding="utf-8").splitlines()] if counted and counted.is_file() else []
    return next((r[2] for r in reversed(rows) if len(r) >= 4 and r[0] == part and len(r[1]) >= 10 and sha.startswith(r[1])), "")


def judge(base: Path, root: Path, final: dict[str, str], docs_ok: bool, counted: Path | None = None) -> int:
    last, red = {}, 0
    rows = [json.loads(x) for f in base.glob("*/legs-shas.jsonl") for x in f.read_text(encoding="utf-8").splitlines()]
    for row in sorted(rows, key=lambda r: r["end"]):
        last[row["leg"]] = row
    here = commits(root)
    for r, sha in final.items():
        if here.get(r) != sha:
            print(f"RED  {r}: the clone is at {str(here.get(r))[:10]}, the final commit is {sha[:10]}")
            red = 1
    stores = by_store(base, rows)
    known, refused = [], ""
    app1, app1_known, app1_left = app1_open(base, root, last["app1"], final, docs_ok) if last.get("app1", {}).get("rc") else ([], [], [])
    for name, leg, row in [(x, x, last.get(x)) for x in LEGS if x != "stores"] + [(f"stores/{x}", "stores", stores.get(x)) for x in (*BLOCKING, *KNOWN)]:
        by_name = name == "app1" and row and row["rc"] != 0 and not app1_left
        code, docs = moved(root, row, leg, final) if row and (row["rc"] == 0 or by_name) else ([], [])
        bad = not row or (row["rc"] != 0 and not by_name) or bool(code) or (bool(docs) and not docs_ok)
        said = ("not run" if not row else f"rc {row['rc']} {row['end']}") + (f"; run again for {'; '.join(code)}" if code else "") + (f"; documents moved since: {'; '.join(docs)}" if docs else "")
        if bad and name.removeprefix("stores/") in KNOWN:
            known.append(f"     {name}: {said}")
            continue
        if name == "stores/files" and row and not moved(root, row, leg, final)[0] and (n := files_refused(base, row)):
            refused = f"     {name}: RED {said}; every one of {n} tables refused with: {REFUSED}"
            continue
        red |= bad
        if by_name and not bad:
            app1.insert(0, said)
            continue
        print(f"{'RED ' if bad else 'OK  '} {name}: {said}")
    for x in app1_left:
        print(f"RED  app1: {x}")
    settled, open_ = framework_open(base, root, last.get("framework"))
    for x in open_:
        print(f"RED  framework: {x}: red or not passed in its own drill, and no repeat shows it")
        red = 1
    reds = [x.split("\t") for f in sorted(base.glob("*/proof-legs/app1-known-red.tsv")) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    ran_on = {(r, c) for row in last.values() for r, c in row["commits"].items()}
    moves = [m for m in decisions() if (m[0], m[1]) in ran_on and final.get(m[0]) and m[4] in decided(root, m[0], m[1], final[m[0]], "")]
    on = [x.split("\t") for f in sorted(base.glob("*/proof-legs/on-known-red.tsv")) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    rc = counted_rc(counted, "lake-containers", final.get("drishti-lake", ""))
    if rc == "0":
        print("OK   lake-containers: rc 0")
    else:
        known.append(f"     lake-containers: {'rc ' + rc if rc else 'not run'}")
    if settled:
        print("\n".join([FW_HEADING, *(f"     {x}" for x in settled)]))
    if app1 and not app1_left:
        print("\n".join([APP1_HEADING, *(f"     app1: {x}" for x in app1)]))
    if app1_known and not app1_left:
        print("\n".join([APP1_KNOWN_HEADING, *(f"     app1: {x}" for x in app1_known)]))
    if moves:
        print("\n".join([MOVED_HEADING, *(f"     {m[0]} {m[1][:10]}..{m[2][:10]}: {m[4]} (leg {m[3]})" for m in moves)]))
    if on:
        print("\n".join([ON_HEADING, *(f"     on: RED {' | '.join(r)}" for r in on)]))
    if refused:
        print(f"{FILES_HEADING}\n{refused}")
    if known:
        print("\n".join([HEADING, *known]))
    if reds:
        print("\n".join([RED_HEADING, *(f"     app1: RED {' | '.join(r)}" for r in reds)]))
    return int(red)


def main(a: list[str]) -> int:
    if a[0] == "begin":
        return begin(Path(a[1]), Path(a[2]), a[3])
    if a[0] == "end":
        return end(Path(a[1]), Path(a[2]), a[3], int(a[4]))
    if a[0] == "judge":
        from wave0 import read_shas                     # here only: begin and end, which the chain calls, need nothing but git
        return judge(Path(a[1]), Path(a[2]), read_shas(Path(a[3])), "--docs-ok" in a, Path(os.environ["DRILL_COUNTED"]) if os.environ.get("DRILL_COUNTED") else None)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
