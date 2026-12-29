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
        reads the log of the lake's build, kept by leg stores in files-run beside the run's legs-shas.jsonl); any other red of files, or a files run that is missing, stops.
        Every record a leg writes beside its run (proof-legs/app1-known-red.tsv, on-known-red.tsv, files-run) is read from the folder of the leg's LAST row only: never another run's or release's.
        The framework's last run may hold a few parts only: what its own drill still has open (a part that did not pass at the commit, a test whose last result is red) needs a line in
        <base>/fw-repeats.tsv (part or test, 'green again' or 'known red', the log that shows it, words). Without one, or without that log, it is red.
        app1 may end red and stand all the same (app1_open), read from its own run (DRILL_APP1_STATE): at its last build every part passed, but for its integration tests, whose
        only red is APP1_KNOWN with its words (the owner's decision), counted against the part's own log; that one is listed as known red.
        A repository may move once between the legs for a correction that was decided to need one leg only: drill/moved-between-legs.tsv (repository, commit before, commit after, the leg that
        runs again, one changed file a line). The other legs stand when they ran on the commit before, the final one is the commit after, and what changed is exactly those files."""
import json
from datetime import datetime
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
APP1_HEADING = "app1: red in its own run only for the known red below; every other part passed at its last build (its own journal, drill.env DRILL_APP1_STATE)"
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
                out[store] = {"rc": 1 if run["bad"] else int(rc), "end": at, "commits": run["commits"], "bad": run["bad"], "_dir": run.get("_dir")}
    return out


def files_refused(base: Path, row: dict | None) -> int:
    """How many tables the lake's configuration refused in the files run of this row, or 0 when the run was red for anything else: one build log, ended in the second of the row, every failure in
    it the refusal, and no table failed without it."""
    logs = list(Path(row["_dir"]).glob("files-run/*.BUILD-failed.log")) if row and row.get("_dir") else []     # the run's own folder, never another run's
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


#: every part of app1's own run (Banking's tools/drill.py), in order; each passed at the last build, but for the integration tests, whose only red may be APP1_KNOWN
APP1_PARTS = ("preflight", "build", "pack", "install", "start", "goldens", "it", "lake", "console", "browser")
APP1_TEST = "com.ash.drishtiplatform.banking.it.MarketRiskBuildTimeTest"
#: the one test that stays red, a known limitation by the owner's decision (its test date puts one book under two desks, which the engine refuses by design), only with these words
APP1_KNOWN = (f"{APP1_TEST}.theShippedLimitLetsTheSameBuildEndAndItIsMadeOnce", "names its nodes by their own value (ids: leaf)")
#: where app1's run keeps its evidence: the parts' journal and the integration tests' log in its state folder (drill.env DRILL_APP1_STATE), the reports in Banking's clone
APP1_JOURNAL, APP1_IT_LOG, APP1_IT_REPORTS = "out/journal.jsonl", "out/it.log", "drishti-banking/tests/it/target/surefire-reports"


def reports(folder: Path, names: str = "TEST-*.xml") -> dict[str, tuple[str, str]]:
    """The tests of a folder of JUnit reports: class.method -> (passed, red or skipped; a red one's words)."""
    out = {}
    for f in sorted(folder.glob(names)):
        for t in ET.parse(f).getroot().iter("testcase"):
            bad = next((x for x in (t.find("failure"), t.find("error")) if x is not None), None)
            out[f"{t.get('classname')}.{t.get('name')}"] = ("red", f"{bad.get('message') or ''} {bad.text or ''}") if bad is not None else ("skipped" if t.find("skipped") is not None else "passed", "")
    return out


def app1_open(root: Path, state: Path | None) -> tuple[list[str], list[str], list[str]]:
    """What a red app1 has open, read from its own run, never from a hand record: (the parts settled, the known red, the items nobody settled).
    The parts' journal (<state>/out/journal.jsonl, Banking's tools/drill.py) names each part's outcome per build key: at the last build every part of APP1_PARTS
    passed, but for the integration tests, which may fail only on APP1_KNOWN with its words; their reports (Banking's tests/it/target/surefire-reports) are what
    the last summary line of <state>/out/it.log counts, none skipped. The key names the Banking build, so a part resumed later stands on the same package."""
    journal = state / APP1_JOURNAL if state else None
    log, folder = (state / APP1_IT_LOG if state else None), root / APP1_IT_REPORTS
    if not journal or not journal.is_file() or not log.is_file() or not folder.is_dir():
        return [], [], [f"its parts' journal or its integration tests' reports are not there (DRILL_APP1_STATE {state}, {folder})"]
    lines = [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines() if x.strip()]
    builds = [x["key"] for x in lines if x["part"] == "build"]
    if not builds:
        return [], [], ["its parts' journal holds no build"]
    got = {x["part"]: x["outcome"] for x in lines if x["key"] == builds[-1]}
    open_ = [f"part {p}: {got.get(p, 'not run')}" for p in APP1_PARTS if p != "it" and got.get(p) != "passed"]
    good = [f"part {p}: passed at build {builds[-1]}" for p in APP1_PARTS if p != "it" and got.get(p) == "passed"]
    its = [x for x in lines if x["part"] == "it" and x["key"] == builds[-1]]
    if not its:
        return good, [], open_ + ["part it: not run at the last build"]
    # the folder also holds the goldens part's reports: only those the last run of the part wrote count (its end minus its seconds, a minute's grace)
    since = datetime.fromisoformat(its[-1]["at"]).timestamp() - its[-1].get("seconds", 0) - 60
    ran = {t: v for f in sorted(folder.glob("TEST-*.xml")) if f.stat().st_mtime >= since for t, v in reports(folder, f.name).items()}
    reds = {t: words for t, (o, words) in ran.items() if o == "red"}
    total = re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)$", log.read_text(encoding="utf-8", errors="replace"), re.M)
    if not total or int(total[-1][0]) != len(ran) or int(total[-1][1]) + int(total[-1][2]) != len(reds):
        open_.append(f"the integration tests' reports ({len(ran)} tests, {len(reds)} red) are not what their log counts ({total[-1] if total else 'nothing'})")
    open_ += [f"skipped: {t}" for t, (o, _) in ran.items() if o == "skipped"]
    known = [f"RED {t}: {APP1_KNOWN[1]}" for t, words in reds.items() if t == APP1_KNOWN[0] and APP1_KNOWN[1] in words]
    open_ += [f"red: {t}" for t, words in reds.items() if not (t == APP1_KNOWN[0] and APP1_KNOWN[1] in words)]
    if got.get("it") != "passed" and not reds:
        open_.append(f"part it: {got.get('it', 'not run')} without a red test")
    return good, known, open_


def counted_rc(counted: Path | None, part: str, sha: str) -> str:
    """The last line of the counted parts' file for a part on this commit: its rc, or ''."""
    rows = [x.split("\t") for x in counted.read_text(encoding="utf-8").splitlines()] if counted and counted.is_file() else []
    return next((r[2] for r in reversed(rows) if len(r) >= 4 and r[0] == part and len(r[1]) >= 10 and sha.startswith(r[1])), "")


def own_rows(row: dict | None, name: str) -> list[list[str]]:
    """The lines of a leg's own record (<its run's folder>/proof-legs/NAME, written by the leg itself): never a file of another run or release."""
    f = Path(row["_dir"]) / "proof-legs" / name if row and row.get("_dir") else None
    return [x.split("\t") for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f and f.is_file() else []


def judge(base: Path, root: Path, final: dict[str, str], docs_ok: bool, counted: Path | None = None) -> int:
    last, red = {}, 0
    # each row keeps the folder of its run: what a leg wrote beside it (its known reds, the files run) is read from there alone, never from another run's folder
    rows = [{**json.loads(x), "_dir": str(f.parent)} for f in base.glob("*/legs-shas.jsonl") for x in f.read_text(encoding="utf-8").splitlines()]
    for row in sorted(rows, key=lambda r: r["end"]):
        last[row["leg"]] = row
    here = commits(root)
    for r, sha in final.items():
        if here.get(r) != sha:
            print(f"RED  {r}: the clone is at {str(here.get(r))[:10]}, the final commit is {sha[:10]}")
            red = 1
    stores = by_store(base, rows)
    known, refused = [], ""
    state = Path(os.environ["DRILL_APP1_STATE"]) if os.environ.get("DRILL_APP1_STATE") else None
    app1, app1_known, app1_left = app1_open(root, state) if last.get("app1", {}).get("rc") else ([], [], [])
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
    reds = own_rows(last.get("app1"), "app1-known-red.tsv")
    ran_on = {(r, c) for row in last.values() for r, c in row["commits"].items()}
    moves = [m for m in decisions() if (m[0], m[1]) in ran_on and final.get(m[0]) and m[4] in decided(root, m[0], m[1], final[m[0]], "")]
    on = own_rows(last.get("on"), "on-known-red.tsv")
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
