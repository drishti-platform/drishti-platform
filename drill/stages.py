#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""A drill in stages: every leg notes the commits and the key it ran on, and the end judges every leg by its key at the final commits.

  drill/stages.py begin <logs> <root> <leg> [key]  (chain.sh) the commit of every clone at the leg's start, and its key (drill/legkeys.py)
  drill/stages.py end   <logs> <root> <leg> <rc>   (chain.sh) one line in <logs>/legs-shas.jsonl; rc 1 when a clone the leg reads moved, or held changed files, meanwhile
  drill/stages.py judge <base> <root> <shas> [--docs-ok] [--release R]      (DRILL_COUNTED names the side parts' file; R or DRILL_RELEASE names the legs' environment)
        <shas> is the cut's file (folder repository branch commit); every clone must be at it. Each leg's key is computed at those commits in the legs' environment
        (the site file and drill.env sourced: drill/legkeys.py --load); a key that cannot be computed is red, never skipped. A leg counts when the LATEST line of the
        evidence store (this host) for that key is green, from any run; a red line after a green one on the same key is an unstable leg, named and red. With
        --docs-ok a green line of the doc-free key counts too (only documents, *.md and docs/, moved since), and is named. rc 0 = every leg is green for the final commits.
        Leg stores is judged store by store (<base>/*/stores.tsv; it may run in parts, DRILL_STORES): Delta, Iceberg and files block like every leg. PostgreSQL, Aerospike and the side part
        lake-containers do not (owner, 2026-12-20): red or not run, they stand under a heading of their own, never among the green lines.
        One red of store files is accepted the same way (owner, 2026-12-20): the lake's configuration refuses a whole lake on plain files. It has to be exactly that (files_refused
        reads the log of the lake's build, kept by leg stores in files-run beside the run's legs-shas.jsonl); any other red of files, or a files run that is missing, stops.
        Every record a leg writes beside its run (proof-legs/app1-known-red.tsv, on-known-red.tsv, files-run) is read from the folder of the leg's LAST row only: never another run's or release's.
        The framework's last run may hold a few parts only: what its own drill still has open (a part that did not pass at the commit, a test whose last result is red) needs a line in
        <base>/fw-repeats.tsv (part or test, 'green again' or 'known red', the log that shows it, words). Without one, or without that log, it is red.
        app1 may end red and stand all the same (app1_open), read from its own run (DRILL_APP1_STATE): at its last build every part passed, but for its integration tests, whose
        only red is APP1_KNOWN with its words (the owner's decision), counted against the part's own log; that one is listed as known red.
        The exceptions read the runs in <base> whose line in legs-shas.jsonl carries the leg's current key. A move that needs no run of a leg is settled by narrowing READS,
        reviewed, never by a line per move."""
import json
from datetime import datetime
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import accepted as owner_accepted
import deferred
import legkeys
from run_id import LEGS, SIDE_LEGS, commits

ALL = ("",)
BLOCKING, KNOWN = ("delta", "iceberg", "files"), ("postgres", "aerospike")
ON_HEADING = "Known red, not green (the lead, 2026-12-20; drill/on_reds.py): a known issue of the release notes"
ACCEPTED_HEADING = "Reds the owner ACCEPTED for this release (drill/accepted.tsv): not green; each is on the release page as a known limitation"
DOCS_HEADING = "Documents alone moved since the green line (--docs-ok): the doc-free key is green"
RED_HEADING = "Known red, intraday, does not block (owner 2026-12-20), not green (drill/app1_reds.py): the rest of app1 ran on"
FW_HEADING = "Framework: red in its own drill at first, settled by a repeat outside it or a known red by name"
REPEATS_HEADING = "Framework: green only on a repeat or after a page reload (its run's flakes.log): listed, not red"
APP1_KNOWN_HEADING = "Known red, not green (owner, 2026-12-20): a known limitation, handled in i13"
APP1_HEADING = "app1: red in its own run only for the known red below; every other part passed at its last build (its own journal, drill.env DRILL_APP1_STATE)"
FILES_HEADING = "Known red, not green (owner 2026-12-20): a whole lake on plain files cannot be configured, a known issue of the release notes"
REFUSED = "format files: delta, iceberg, postgres or aerospike"
HEADING = "Known, does not block (owner 2026-12-20): PostgreSQL and Aerospike, each a known issue of the release notes unless green"
_BASE = {"drishti-tools": ALL, "drishti-rachana": ALL, "drishti-elements": ALL}
_LIBS = {**_BASE, **{r: ALL for r in ("drishti-math", "drishti-lake", "drishti-api", "drishti-engines", "drishti-risk", "drishti-ai")},
         "drishti-events": ("java/pom.xml", "java/mvnw", "java/.mvn", "java/events-client")}   # the Events client: the server compiles against it
# the framework's own tests read the Rupaka checkout beside it: its console part, its controllers and its pages' tests
_FW = {**_LIBS, "drishti": ALL, "drishti-rupaka": ("console-plugin", "modules")}
#: leg -> repository -> the paths the leg reads there ("" = all of it). A repository that is not named is not read. wave0 (drill/wave0.py) is the producer of Tools and Rachana
#: in the drill's Maven repository: keyed like a leg (drill/legkeys.py), never judged here
READS = {
    "wave0": {"drishti-tools": ALL, "drishti-rachana": ALL},
    "libs": {**_LIBS, "drishti-banking": ("testdata/market-risk", "testdata/counterparty-risk", "modules/banking/packs/market-risk")},
    "extras": {**_BASE, "drishti-genui-sample": ALL},
    **{x: _FW for x in ("framework", "homes", "stores", "p1b", "ai", "cluster")},
    "app2": {**_FW, "drishti-genomics": ALL},
    "rupaka": {**_FW, "drishti-rupaka": ALL, "drishti-banking": ALL},
    "on": {**_FW, "drishti-rupaka": ALL},
    "app1": {**_FW, "drishti-rupaka": ALL, "drishti-banking": ALL},
    "events": {"drishti-events": ALL},                                    # the whole events repository: it builds on no library of ours
    "modules": {**_FW, "drishti-modules": ALL},                            # the catalogue against the framework of the release (the proof home)
    "containment": _FW,                                                    # the suite is in Elements, the sandbox behind the framework's server
}

#: the side legs (run_id.SIDE_LEGS): the clean room builds every repository from the zips; the upgrade proof reads that build (its upstream) and no tree of its own
SIDE_READS = {
    "cleanroom": {**_LIBS, **{r: ALL for r in ("drishti", "drishti-rupaka", "drishti-banking", "drishti-genomics", "drishti-modules", "drishti-genui-sample", "drishti-platform", "drishti-events")}},
    "upgrade": {},
}


def reads(leg: str) -> dict[str, tuple[str, ...]]:
    """READS plus the kit files of the leg's closure (drill/legkeys.py: found by reading the kit, never listed by hand)."""
    return {**{**READS, **SIDE_READS}[leg], "drishti-platform": tuple(legkeys.closure(leg)[0])}


def git(repo: Path, *a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)


def begin(logs: Path, root: Path, leg: str, key: str = "") -> int:
    (logs / f"leg-start-{leg}.shas").write_text(json.dumps({"at": time.strftime("%F %T"), "commits": commits(root), "key": key}), encoding="utf-8")
    return 0


def end(logs: Path, root: Path, leg: str, rc: int) -> int:
    was, now, bad = json.loads((logs / f"leg-start-{leg}.shas").read_text(encoding="utf-8")), commits(root), []
    for r in reads(leg):
        if was["commits"].get(r) != now.get(r):
            bad.append(f"{r} moved from {str(was['commits'].get(r))[:10]} to {str(now.get(r))[:10]}")
        elif r in now and (ch := git(root / r, "status", "--porcelain", "--untracked-files=no").stdout.split("\n")[0]):
            bad.append(f"{r} holds changed files ({ch.strip()})")
    line = {"leg": leg, "rc": rc or (1 if bad else 0), "start": was["at"], "end": time.strftime("%F %T"), "commits": was["commits"], "bad": bad, "key": was.get("key", "")}
    with (logs / "legs-shas.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
    for b in bad:
        print(f"== leg {leg}: {b} while it ran: it proves no commit")
    return 1 if bad else 0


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
APP1_PARTS = ("preflight", "build", "pack", "install", "start", "goldens", "it", "lake", "console", "browser", "timing")
APP1_TEST = "com.ash.drishtiplatform.banking.it.MarketRiskBuildTimeTest"
#: the one test that stays red, a known limitation by the owner's decision (its test date puts one book under two desks, which the engine refuses by design), only with these words
APP1_KNOWN = (f"{APP1_TEST}.theShippedLimitLetsTheSameBuildEndAndItIsMadeOnce", "names its nodes by their own value (ids: leaf)")
#: where app1's run keeps its evidence, all in its state folder (drill.env DRILL_APP1_STATE): the parts' journal, the integration tests' log and their reports
APP1_JOURNAL, APP1_IT_LOG, APP1_IT_REPORTS = "out/journal.jsonl", "out/it.log", "out/it-reports"          # the reports: legs/app1.sh keeps a copy
#: the lake, console and browser side runs beside the Java side in its own out folder (legs/app1.sh, release process R7): its journal counts with the first
APP1_UI_JOURNAL = "out/ui/journal.jsonl"


def reports(folder: Path, names: str = "TEST-*.xml") -> dict[str, tuple[str, str]]:
    """The tests of a folder of JUnit reports: class.method -> (passed, red or skipped; a red one's words)."""
    out = {}
    for f in sorted(folder.glob(names)):
        for t in ET.parse(f).getroot().iter("testcase"):
            bad = next((x for x in (t.find("failure"), t.find("error")) if x is not None), None)
            out[f"{t.get('classname')}.{t.get('name')}"] = ("red", f"{bad.get('message') or ''} {bad.text or ''}") if bad is not None else ("skipped" if t.find("skipped") is not None else "passed", "")
    return out


def app1_open(state: Path | None) -> tuple[list[str], list[str], list[str]]:
    """What a red app1 has open, read from its own run, never from a hand record: (the parts settled, the known red, the items nobody settled).
    The parts' journal (<state>/out/journal.jsonl, Banking's tools/drill.py) names each part's outcome per build key: at the last build every part of APP1_PARTS
    passed, but for the integration tests, which may fail only on APP1_KNOWN with its words; their reports (<state>/out/it-reports, the leg's copy) are what
    the last summary line of <state>/out/it.log counts, none skipped. The key names the Banking build, so a part resumed later stands on the same package."""
    journal = state / APP1_JOURNAL if state else None
    log, folder = (state / APP1_IT_LOG if state else None), (state / APP1_IT_REPORTS if state else None)
    if not journal or not journal.is_file() or not log.is_file() or not folder.is_dir():
        return [], [], [f"its parts' journal or its integration tests' reports are not there (DRILL_APP1_STATE {state}, {folder})"]
    ui = state / APP1_UI_JOURNAL
    lines = [json.loads(x) for f in (journal, ui) if f.is_file() for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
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


def judge(base: Path, root: Path, final: dict[str, str], docs_ok: bool, counted: Path | None = None, env: dict | None = None) -> int:
    env = dict(os.environ) if env is None else env
    legkeys.reset()
    red = 0
    # each row keeps the folder of its run: what a leg wrote beside it (its known reds, the files run) is read from there alone, never from another run's folder
    rows = [{**json.loads(x), "_dir": str(f.parent)} for f in base.glob("*/legs-shas.jsonl") for x in f.read_text(encoding="utf-8").splitlines()]
    here = commits(root)
    for r, sha in final.items():
        if here.get(r) != sha:
            print(f"RED  {r}: the clone is at {str(here.get(r))[:10]}, the final commit is {sha[:10]}")
            red = 1
    if red:
        raise SystemExit("the keys are computed at the final commits: check them out first")
    store, keys = legkeys.rows(env), {}
    legs = (*LEGS, *env.get("DRILL_SIDE_LEGS", "").split())
    for leg in legs:
        try:
            keys[leg] = legkeys.key_of(leg, env)
        except legkeys.KeyError_ as e:
            keys[leg] = None
            print(f"RED  {leg}: its key cannot be computed: {e}")
            red = 1
    # the runs of this folder on each leg's current key: what the exceptions read
    last = {}
    for row in sorted(rows, key=lambda r: r["end"]):
        if keys.get(row["leg"]) and row.get("key") == keys[row["leg"]][0]:
            last[row["leg"]] = row
    stores = by_store(base, [r for r in rows if r["leg"] == "stores" and keys.get("stores") and r.get("key") == keys["stores"][0]])
    known, refused, docs, accepted_reds = [], "", [], []
    state = Path(env["DRILL_APP1_STATE"]) if env.get("DRILL_APP1_STATE") else None
    app1_line = legkeys.latest(store, "app1", keys["app1"][0]) if keys.get("app1") else None
    app1, app1_known, app1_left = app1_open(state) if app1_line and app1_line["rc"] != "0" else ([], [], [])
    for leg in legs:
        if leg == "stores" or not keys.get(leg):
            continue
        k, dockey = keys[leg][0], keys[leg][1]
        line = legkeys.latest(store, leg, k)
        if legkeys.green(store, leg, k):
            print(f"OK   {leg}: key {k} green {line['time']} ({line['run']})")
            continue
        if docs_ok and legkeys.green(store, leg, dockey, "dockey"):
            d = legkeys.latest(store, leg, dockey, "dockey")
            docs.append(f"     {leg}: doc-free key {dockey} green {d['time']} ({d['run']}), key {d['key']}")
            continue
        if leg == "app1" and line and not app1_left:
            app1.insert(0, f"rc {line['rc']} {line['time']} key {k}")
            continue
        said = f"rc {line['rc']} {line['time']}" if line else "not run"
        names = (env.get("DRILL_RELEASE", ""), env.get("DRILL_ROOM_RELEASE", ""))
        ran = last.get(leg) or {}
        test_reds = own_rows(ran, f"{leg}-red.tsv") if ran.get("key") == k else []             # the red tests of the run on this very key, as its leg wrote them
        if line and (acc := owner_accepted.accepted(leg, k, *names) or owner_accepted.named(leg, test_reds, *names)):    # drill/accepted.tsv: listed, never green
            accepted_reds.append(f"     {leg}: {said}: {owner_accepted.said(acc)}")
            continue
        if why := deferred.reason(leg, env.get("DRILL_RELEASE", ""), env.get("DRILL_ROOM_RELEASE", "")):     # a leg the owner put off for this release (drill/deferred.tsv): said, not red
            known.append(f"     {leg}: deferred ({why}); {said}")
            continue
        if legkeys.unstable(store, leg, k):
            said += "; UNSTABLE: green earlier on the same inputs, red since"
        print(f"RED  {leg}: key {k}: {said}")
        red = 1
    for x in (*BLOCKING, *KNOWN):
        row, name = stores.get(x), f"stores/{x}"
        bad = not row or row["rc"] != 0
        said = "not run on its key" if not row else f"rc {row['rc']} {row['end']}"
        if bad and x in KNOWN:
            known.append(f"     {name}: {said}")
            continue
        if x == "files" and row and (n := files_refused(base, row)):
            refused = f"     {name}: RED {said}; every one of {n} tables refused with: {REFUSED}"
            continue
        red |= bad
        print(f"{'RED ' if bad else 'OK  '} {name}: {said}")
    for x in app1_left:
        print(f"RED  app1: {x}")
        red = 1
    settled, open_ = framework_open(base, root, last.get("framework"))
    for x in open_:
        print(f"RED  framework: {x}: red or not passed in its own drill, and no repeat shows it")
        red = 1
    reds = own_rows(last.get("app1"), "app1-known-red.tsv")
    on = own_rows(last.get("on"), "on-known-red.tsv")
    rc = counted_rc(counted, "lake-containers", final.get("drishti-lake", ""))
    if rc == "0":
        print("OK   lake-containers: rc 0")
    else:
        said = "rc " + rc if rc else "not run"
        why = deferred.reason("lake-containers", env.get("DRILL_RELEASE", ""), env.get("DRILL_ROOM_RELEASE", ""))
        known.append(f"     lake-containers: {f'deferred ({why}); {said}' if why else said}")
    if settled:
        print("\n".join([FW_HEADING, *(f"     {x}" for x in settled)]))
    if again := own_rows(last.get("framework"), "framework-repeats.txt"):
        print("\n".join([REPEATS_HEADING, *(f"     framework: {' | '.join(r)}" for r in again)]))
    if app1 and not app1_left:
        print("\n".join([APP1_HEADING, *(f"     app1: {x}" for x in app1)]))
    if app1_known and not app1_left:
        print("\n".join([APP1_KNOWN_HEADING, *(f"     app1: {x}" for x in app1_known)]))
    if docs:
        print("\n".join([DOCS_HEADING, *docs]))
    if on:
        print("\n".join([ON_HEADING, *(f"     on: RED {' | '.join(r)}" for r in on)]))
    if refused:
        print(f"{FILES_HEADING}\n{refused}")
    if accepted_reds:
        print("\n".join([ACCEPTED_HEADING, *accepted_reds]))
    if known:
        print("\n".join([HEADING, *known]))
    if reds:
        print("\n".join([RED_HEADING, *(f"     app1: RED {' | '.join(r)}" for r in reds)]))
    return int(red)


def main(a: list[str]) -> int:
    if a[0] == "begin":
        return begin(Path(a[1]), Path(a[2]), a[3], a[4] if len(a) > 4 else "")
    if a[0] == "end":
        return end(Path(a[1]), Path(a[2]), a[3], int(a[4]))
    if a[0] == "judge":
        from wave0 import read_shas                     # here only: begin and end, which the chain calls, need nothing but git
        release = a[a.index("--release") + 1] if "--release" in a else os.environ.get("DRILL_RELEASE", "")
        try:
            env = legkeys.load_env(release, dict(os.environ)) if release else None
        except legkeys.KeyError_ as e:
            env = None
            print(f"RED  the legs' environment: {e}")
        if env is None:
            print("RED  no release named (--release or DRILL_RELEASE): the keys are computed in the legs' environment, and a key that cannot be computed is red")
            return 1
        return judge(Path(a[1]), Path(a[2]), read_shas(Path(a[3])), "--docs-ok" in a, Path(env["DRILL_COUNTED"]) if env.get("DRILL_COUNTED") else None, env)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
