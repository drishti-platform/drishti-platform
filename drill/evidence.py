#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""evidence.py: writes the gate's evidence file from what a drill run left behind (release process R8). Nothing in it is typed by hand but the file given with --notes.

    python3 drill/evidence.py --logs <bench>/logs/<release>/drill [--root DRILL_ROOT] [--clones DIR] [--journal FILE] [--parts DIR] [--moved FILE] [--store legs.tsv] [--host H|any]
        [--clean-room LOG]... [--judge FILE] [--notes FILE]... [--budgets drill/budgets.tsv] [--top 20] [--release R] [--out FILE] [--release-dir DIR]

--logs     the run's log folder: <group>/{chain.journal.tsv, legs-shas.jsonl, skips-<leg>.txt, proof-legs/}
--root     the drill's clones: stands for --clones, --journal and --parts (--moved: the file beside the drill folder, when it is there)
--clones   the drill's clones (Maven reports)         --journal  the framework drill's journal.jsonl (<clones>/drishti/data/drill/journal.jsonl)
--parts    the folder of its part-*.secs and gate-*.secs (same folder)     --moved  the run's moved-between-legs.tsv (fix batches)
--store    the evidence store of drill/legkeys.py (DRILL_EVIDENCE when not given and set): for each leg the key it ran on in this run (legs-shas.jsonl) and the
           LATEST store line of that key, from any run (the judge's rule), then the latest line of each leg under this release label
--host     the store lines of this host only (default: this machine, as the judge reads them; any = every host)
--judge    the saved output of drill/stages.py judge
--notes    known limitations and rulings, taken over word for word
--release-dir  the release folder; by default the parent of `work` in the release settings file DRILL_RELEASE_INI names
It writes the --out file (stdout without it) and copies the run's doors tables (doors*.json under --logs) into <release folder>/evidence/drill, where the
documents gate (D10) reads them; tables there from an earlier run are removed. rc 0 = written (the file says what is red); rc 3 = no journal under --logs."""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import time
from pathlib import Path

import legkeys
import socket
import testlog
from run_id import LEGS, SIDE_LEGS

SLOW_TEST_S = 60
BUDGETS = Path(__file__).with_name("budgets.tsv")
STORE_COLUMNS = legkeys.COLUMNS


def read(path: Path, problems: list[str]) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        problems.append(f"{path}: {e.strerror}")
        return ""


def journals(logs: Path) -> list[dict]:
    """Every leg run of every group's chain.journal.tsv, oldest first: time, leg, set (the sha set, or the leg's key), rc, seconds."""
    rows = set()
    for f in logs.rglob("chain.journal.tsv"):
        if "smoke" in f.relative_to(logs).parts:
            continue
        for x in f.read_text(encoding="utf-8").splitlines():
            c = x.split("\t")
            if len(c) == 5:
                rows.add(tuple(c))
    return [dict(zip(("time", "leg", "set", "rc", "seconds"), r)) for r in sorted(rows)]


def leg_shas(logs: Path, problems: list[str]) -> list[dict]:
    out = []
    for f in sorted(logs.rglob("legs-shas.jsonl")):
        for x in read(f, problems).splitlines():
            try:
                out.append(json.loads(x))
            except ValueError:
                problems.append(f"{f}: a line is not JSON")
    return sorted(out, key=lambda r: r.get("end", ""))


def budgets(path: Path, problems: list[str]) -> dict[str, dict[str, tuple[int, str]]]:
    out: dict[str, dict] = {"leg": {}, "part": {}, "test": {}}
    for n, x in enumerate(read(path, problems).splitlines(), 1):
        if not x.strip() or x.startswith("#"):
            continue
        c = x.split("\t")
        if len(c) != 4 or c[0] not in out or not c[2].isdigit():
            problems.append(f"{path.name}:{n}: not a budget line (kind, name, seconds, note)")
            continue
        out[c[0]][c[1]] = (int(c[2]), c[3])
    return out


def table(head: list[str], rows: list[list]) -> list[str]:
    cell = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(cell, r)) + " |" for r in rows]


def over(seconds: float, budget: tuple[int, str] | None) -> str:
    return "" if not budget else f"OVER by {seconds - budget[0]:.0f}" if seconds > budget[0] else "within"


def sec_legs(rows: list[dict], shas: list[dict], budget: dict) -> list[str]:
    last = {r["leg"]: r for r in rows}
    names = list(LEGS) + [x for x in last if x not in LEGS]
    body = []
    for leg in names:
        r = last.get(leg)
        if not r:
            body.append([leg, "NOT RUN", "", "", "", "", ""])
            continue
        b = budget["leg"].get(leg)
        body.append([leg, "green" if r["rc"] == "0" else f"RED rc={r['rc']}", r["seconds"], b[0] if b else "", over(int(r["seconds"] or 0), b), r["set"],
                     sum(1 for x in rows if x["leg"] == leg)])
    out = ["## Legs (the last run of each)", ""] + table(["leg", "result", "seconds", "budget", "", "sha set / key", "runs"], body)
    out += ["", "### Every run", ""] + table(["time", "leg", "rc", "seconds", "sha set / key"], [[r["time"], r["leg"], r["rc"], r["seconds"], r["set"]] for r in rows])
    if rows:
        done = [s for s in shas if s.get("start") and s.get("end")]
        span = max(testlog.stamp(s["end"]) for s in done) - min(testlog.stamp(s["start"]) for s in done) if done else 0
        out += ["", f"Machine time of all leg runs: {sum(int(r['seconds'] or 0) for r in rows)} s. First leg start to last leg end: {span:.0f} s."]
    return out


def sec_shas(rows: list[dict], shas: list[dict]) -> list[str]:
    """The commits of every sha set, as what moved from the set before."""
    out = ["## Sha sets", ""]
    prev: dict[str, str] | None = None
    seen: set[str] = set()
    by_end = {(s.get("leg"), s.get("end")): s for s in shas}
    for r in rows:
        if r["set"] in seen:
            continue
        s = by_end.get((r["leg"], r["time"])) or next((x for x in shas if x.get("leg") == r["leg"] and x.get("end", "") <= r["time"]), None)
        if not s:
            continue
        seen.add(r["set"])
        now = s.get("commits", {})
        legs = sorted({x["leg"] for x in rows if x["set"] == r["set"]})
        out.append(f"- `{r['set']}` (from {r['time']}; legs {', '.join(legs)})")
        if prev is None:
            out += [f"  - {k} {v}" for k, v in sorted(now.items())]
        else:
            out += [f"  - {k} {prev.get(k, '-')[:10]} -> {now.get(k, '-')[:10]}" for k in sorted({*prev, *now}) if prev.get(k) != now.get(k)] or ["  - no commit moved"]
        prev = now
    bad = [f"- {s['leg']} ({s.get('end')}): {b}" for s in shas for b in s.get("bad") or []]
    return out + (["", "Clones that moved or held changed files while a leg ran:"] + bad if bad else [])


def sec_counts(tests: list[testlog.Test], records: collections.Counter, logs: Path, problems: list[str]) -> list[str]:
    n: dict[tuple[str, str], collections.Counter] = collections.defaultdict(collections.Counter)
    for t in tests:
        n[(t.leg, t.part)][t.outcome] += 1
    total = collections.Counter(t.outcome for t in tests)
    out = ["## Test counts", "", f"{total['passed']} passed, {total['failed']} failed, {total['skipped']} skipped in the records read (each test once, as it last ended; "
           "\"records\" counts every line read, so a test a part runs twice stands twice there). The Maven reports and XML files hold the last run of a module; an earlier run's is overwritten.", ""]
    out += table(["leg", "part", "passed", "failed", "skipped", "records"], [[leg, part, c["passed"], c["failed"], c["skipped"], records[(leg, part)]] for (leg, part), c in sorted(n.items())])
    # the suites that write no XML: the closing line of each pytest log
    other = []
    for f in sorted(logs.rglob("proof-legs/*.log")):
        found = re.findall(r"^=*\s*((?:\d+ (?:failed|passed|skipped|xfailed|deselected)[^=\n]*?) in [\d.]+s[^=\n]*?)\s*=*$", read(f, problems), re.M)
        if found:
            other.append(f"- {f.relative_to(logs).as_posix()}: {found[-1]}")
    return out + (["", "Closing lines of the legs' own logs:", ""] + other if other else [])


def sec_reds(rows: list[dict], tests: list[testlog.Test], flaky: list[testlog.Test], logs: Path, problems: list[str]) -> list[str]:
    last = {r["leg"]: r for r in rows}
    out = ["## Reds", ""]
    red = [leg for leg in last if last[leg]["rc"] != "0"]
    out.append("Legs whose last run is red: " + (", ".join(red) or "none") + ". Legs not run: " + (", ".join(x for x in LEGS if x not in last) or "none") + ".")
    earlier = [r for r in rows if r["rc"] != "0" and last[r["leg"]] is not r]
    out += ["", "Red runs that a later run replaced:"] + ([f"- {r['leg']} {r['time']} rc={r['rc']} on {r['set']}" for r in earlier] or ["- none"])
    failed = sorted((t for t in tests if t.outcome == "failed"), key=lambda t: (t.leg, t.part, t.name))
    out += ["", "Tests that ended red (a leg that is green all the same has ruled them: see the notes):"]
    out += [f"- {t.leg} / {t.part}: `{t.name}`" for t in failed] or ["- none in the records read"]
    out += ["", "Tests that failed once and passed later (flaky until shown otherwise):"]
    out += [f"- {t.leg} / {t.part}: `{t.name}`" for t in flaky] or ["- none in the records read"]
    known = [x for f in sorted(logs.rglob("*known-red.tsv")) for x in read(f, problems).splitlines() if x.strip()]
    out += ["", "Accepted known reds written by the legs:"] + ([f"- {x}" for x in known] or ["- none"])
    skips = [f"- {f.stem.removeprefix('skips-')}: {x}" for f in sorted(logs.rglob("skips-*.txt")) for x in read(f, problems).splitlines()
             if re.search(r"(?i)\bunknown\b|UNLISTED|not listed|\bRED\b", x)]
    return out + ["", "Skips a leg's skip judge does not know:"] + (skips or ["- none"])


def sec_moves(moved: Path | None, problems: list[str]) -> list[str]:
    """Fix batches: the run's rows of time, repository (or seed / list), what, words."""
    out = ["## Fix batches and hand changes", ""]
    rows = [x.split("\t") for x in read(moved, problems).splitlines() if x.strip() and not x.startswith("#")] if moved else []
    if not rows:
        return out + ["none recorded" + ("" if moved else " (no --moved file given)")]
    return out + [f"- {' · '.join(c)}" for c in rows]


def sec_parts(parts: Path | None, budget: dict, problems: list[str]) -> list[str]:
    out = ["## Framework parts and gates (wall seconds, last run)", ""]
    body = []
    for f in sorted(parts.glob("*.secs")) if parts else []:
        name, v = f.stem.removeprefix("part-"), read(f, problems).strip()
        if not v.isdigit():
            problems.append(f"{f}: no number")
            continue
        b = budget["part"].get(name)
        body.append([name, int(v), b[0] if b else "", over(int(v), b) if b else "no budget"])
    return out + (table(["part", "seconds", "budget", ""], sorted(body, key=lambda r: -r[1])) if body else ["no part timings given"])


def sec_slow(tests: list[testlog.Test], budget: dict, top: int) -> list[str]:
    by: dict[tuple[str, str], list[testlog.Test]] = collections.defaultdict(list)
    for t in tests:
        by[(t.leg, t.part)].append(t)
    long = sorted((t for t in tests if t.seconds > SLOW_TEST_S), key=lambda t: -t.seconds)
    out = [f"## Tests over {SLOW_TEST_S} s (each needs a written reason in budgets.tsv, or is split)", ""]
    out += [f"- {t.seconds:.1f} s {t.leg} / {t.part}: `{t.name}` : {budget['test'].get(t.name, (0, 'NO REASON'))[1]}" for t in long] or ["- none"]
    out += ["", f"## The {top} slowest tests per leg and part", ""]
    for (leg, part), ts in sorted(by.items()):
        out += [f"### {leg} / {part} ({len(ts)} tests, {sum(t.seconds for t in ts):.0f} s summed)", ""]
        out += [f"- {t.seconds:.1f} s `{t.name}`" for t in sorted(ts, key=lambda t: (-t.seconds, t.name))[:top]] + [""]
    return out


def sec_store(store: Path | None, release: str, shas: list[dict], logs: Path, host: str, problems: list[str]) -> list[str]:
    if not store:
        return []
    rows = [dict(zip(STORE_COLUMNS, x.split("\t"))) for x in read(store, problems).splitlines() if x.count("\t") == len(STORE_COLUMNS) - 1]
    rows = rows if host == "any" else [r for r in rows if r["host"] == host]
    keys = {s["leg"]: s["key"] for s in shas if s.get("leg") and s.get("key")}          # sorted by end: a leg's last run in this folder
    here = str(logs.resolve())
    keyed = []
    for leg in [x for x in ("wave0", *LEGS, *SIDE_LEGS) if x in keys]:
        k, line = keys[leg], legkeys.latest(rows, leg, keys[leg])
        said = "not in the store" if not line else "green" if line["rc"] == "0" else "UNSTABLE (green earlier, red since)" if legkeys.unstable(rows, leg, k) else "red"
        where = "-" if not line else ("this run" if line["run"].partition(" ")[2].startswith(here) else "run " + line["run"])
        keyed.append([leg, k, said, line["rc"] if line else "-", line["seconds"] if line else "-", line["time"] if line else "-", where])
    out = []
    if keyed:
        out += ["", "## Evidence store: each leg's key in this run, its latest line (any run)", ""] + table(["leg", "key", "verdict", "rc", "seconds", "time", "from"], keyed)
    last = {r["leg"]: r for r in rows if not release or r["run"].split(" ")[0] == release}
    return out + ["", "## Evidence store (latest line of each leg for this release)", ""] + table(
        ["leg", "rc", "seconds", "key", "time", "run"], [[x, r["rc"], r["seconds"], r["key"], r["time"], r["run"].split(" ")[0]] for x, r in sorted(last.items())])


def sec_files(title: str, files: list[Path], problems: list[str], tail: int = 0) -> list[str]:
    out = [f"## {title}", ""]
    if not files:
        return out + ["none given"]
    for f in files:
        lines = read(f, problems).splitlines()
        if tail:
            out += [f"`{f.name}` (last {tail} lines):", "", "```"] + [x.replace("```", "'''") for x in lines[-tail:]] + ["```", ""]
        else:
            out += lines + [""]
    return out


#: a name that says it holds a secret, followed by its value; a bearer token; a signed token; the shapes of public services' keys
MASKS = ((re.compile(r"""(?i)\b([\w.-]*(?:secret|token|password|passwd|credential|api[_-]?key)[\w.-]*["']?\s*[=:]\s*["']?)(?!<|\*\*\*)([^\s"',;&]+)"""), r"\1***"),
         (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1***"),
         (re.compile(r"\b(?:eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+|sk-ant-[A-Za-z0-9_-]{20,}|gh[opsur]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,})"), "***"))


def masked(text: str) -> str:
    """Nothing secret-looking goes into the gate's file, whatever log it was copied from."""
    for rx, to in MASKS:
        text = rx.sub(to, text)
    return text


def build(a: argparse.Namespace) -> str | None:
    problems: list[str] = []
    rows = journals(a.logs)
    if not rows:
        return None
    shas = leg_shas(a.logs, problems)
    budget = budgets(a.budgets, problems)
    release = a.release
    if not release and (a.logs / "run.json").is_file():
        release = json.loads(read(a.logs / "run.json", problems) or "{}").get("release", "")
    windows = [(s["leg"], testlog.stamp(s["start"]), testlog.stamp(s["end"])) for s in shas if s.get("start") and s.get("end")]
    tests = testlog.junit_tests(a.logs, LEGS, problems)
    if a.journal:
        tests += testlog.read_journal(a.journal, "framework", problems)
    if a.clones:
        tests += testlog.maven_tests(a.clones, windows, bool(a.journal), problems)
    records = collections.Counter((t.leg, t.part) for t in tests)
    tests, flaky = testlog.last_of_each(tests)
    out = [f"# Drill evidence: release {release or '?'}", "", f"Generated {time.strftime('%F %T')} by drill/evidence.py from the run's journals and logs. Do not edit: rerun it.", ""]
    for part in (sec_legs(rows, shas, budget), sec_shas(rows, shas), sec_counts(tests, records, a.logs, problems), sec_reds(rows, tests, flaky, a.logs, problems),
                 sec_moves(a.moved, problems), sec_files("Known limitations and rulings", a.notes, problems), sec_store(a.store, release, shas, a.logs, a.host, problems),
                 sec_files("Judge", [a.judge] if a.judge else [], problems, 40), sec_files("Clean room", a.clean_room, problems, 15),
                 sec_parts(a.parts, budget, problems), sec_slow(tests, budget, a.top)):
        if part:
            out += part + [""]
    out += ["## Inputs that could not be read", ""] + ([f"- {p}" for p in problems] or ["none"])
    return masked("\n".join(out).replace(str(Path.home()) + os.sep, "~/")) + "\n"


def keep_doors(logs: Path, release_dir: Path | None) -> list[str]:
    """The run's doors tables into <release folder>/evidence/drill (release/docs_gate.py D10 reads them), named by their folder under logs."""
    if release_dir is None:
        ini = os.environ.get("DRILL_RELEASE_INI")
        if not (ini and Path(ini).is_file()):
            return []
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from release import settings
        try:
            release_dir = settings.load(ini).work_dir.parent
        except Exception as e:
            print(f"evidence: doors tables not copied: {e}", file=sys.stderr)
            return []
    found = sorted(logs.rglob("doors*.json"))
    if not found:
        return []
    to = release_dir / "evidence" / "drill"
    to.mkdir(parents=True, exist_ok=True)
    for old in to.glob("doors*.json"):
        old.unlink()
    names = []
    for f in found:
        names.append("doors-" + "-".join(f.relative_to(logs).parts))      # <group>-...-doors-<module>.json: two legs never share a name
        (to / names[-1]).write_bytes(f.read_bytes())
    return names


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="evidence.py", description="Write the gate's evidence file from a drill run's journals and logs.")
    ap.add_argument("--logs", type=Path, required=True)
    for name in ("clones", "journal", "parts", "moved", "store", "judge", "out"):
        ap.add_argument(f"--{name}", type=Path)
    ap.add_argument("--clean-room", type=Path, action="append", default=[])
    ap.add_argument("--notes", type=Path, action="append", default=[])
    ap.add_argument("--budgets", type=Path, default=BUDGETS)
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--release", default="")
    ap.add_argument("--host", default=socket.gethostname())
    ap.add_argument("--root", type=Path)
    ap.add_argument("--release-dir", type=Path)
    a = ap.parse_args(argv)
    if a.root:
        data = a.root / "drishti" / "data" / "drill"
        a.clones = a.clones or a.root
        a.journal = a.journal or (data / "journal.jsonl" if (data / "journal.jsonl").is_file() else None)
        a.parts = a.parts or (data if data.is_dir() else None)
    a.store = a.store or (Path(os.environ["DRILL_EVIDENCE"]) if os.environ.get("DRILL_EVIDENCE") else None)
    beside = a.logs.resolve().parent / "moved-between-legs.tsv"
    a.moved = a.moved or (beside if beside.is_file() else None)
    text = build(a)
    if text is None:
        print(f"evidence: no chain.journal.tsv with a leg line under {a.logs}", file=sys.stderr)
        return 3
    if a.out:
        a.out.write_text(text, encoding="utf-8")
        print(f"evidence: written to {a.out}")
    else:
        sys.stdout.write(text)
    if kept := keep_doors(a.logs, a.release_dir):
        print(f"evidence: {len(kept)} doors table(s) kept for the documents gate", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
