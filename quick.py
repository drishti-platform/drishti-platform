#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""quick.py: the one reader of every repository's tools/gates.yaml (i11 test plan, sections 1 to 3 and 7). Part 1: ``commit``, ``doctor``, ``list``.

    python3 quick.py commit [--repo DIR] [--parent DIR] [--base REF] [--all-guards] [--jar]   tier 0: before every commit, under 60 s, no JVM, no server
    python3 quick.py doctor [--repo DIR]                                                       refuse, with the reason, when the lane is not fit to run a gate
    python3 quick.py list TIER [--repo DIR]                                                    print the entries of generators | commit | merge | batch

``commit`` runs, in this order: (a) every ``generators`` entry of the repository's gates.yaml (its ``--check`` line; an entry that needs the
server jar runs when ``--jar`` or DRISHTI_BATCH_JAR says one exists, else it is named as skipped for tier 1); (b) the cross-repository guards
(guards/: sutra-levels, pins, vendor-refs, pack-sha) over this repository and the clones found under ``--parent`` (default: the folder holding
this repository; DRISHTI_PARENT), a finding counts against this repository only (``--all-guards``: against every repository); (c) the changed
paths (``git status`` plus ``--base REF...HEAD``): licence header of changed source files, ``py_compile`` of changed Python, ``pytest
--collect-only`` of changed test files, ``node --check`` of changed JavaScript; (d) the ``commit`` entries whose ``paths`` match a changed path (no
``paths``: always). Exit 0 only when nothing failed. Python in a command line is DRISHTI_PYTHON when set.

tools/gates.yaml (one per repository; a subset of YAML, see guards/guard_lib.py):
    repo: drishti-rachana
    generators:                 # each has a check line; a generator that cannot be checked is not a generator
      - name: icons
        run: python3 tools/icons/gen_icons.py --check
        needs: none             # none | jar (the server jar) | framework (a framework home) | sibling:<folder> | env:<NAME> | wheel (the Lake wheel) | java | node
    commit:  [ {name, run, paths?: [globs], needs?} ]    # tier 0, beyond the generators
    merge:   [ {name, run, heavy: quick|slot, paths?, needs?} ]     # tier 1, read by `list` now, run by quick.py merge later
    batch:   [ ... ]                                                  # tier 2

Measures: every run appends one line to DRISHTI_METRICS (default ~/.cache/drishti-lanes/metrics.jsonl) when its folder exists."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "guards"))
import guard_lib as gl  # noqa: E402

TIERS = ("generators", "commit", "merge", "batch")
BUDGET_S = 60
HEADER_EXT = (".py", ".java", ".js", ".mjs", ".sh", ".html", ".css")
HEADER_SKIP = ("vendor/", "node_modules/", "target/", "dist/", "testdata/", "/fixtures/")
HEADER_MARK = "Ashutosh Sinha"


def say(msg: str) -> None:
    print(f"quick: {msg}", flush=True)


def repo_root(arg: str | None) -> Path:
    if arg:
        return Path(arg).expanduser().resolve()
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return Path(r.stdout.strip()) if r.returncode == 0 else Path.cwd()


def load_gates(root: Path) -> dict:
    path = root / "tools" / "gates.yaml"
    if not path.is_file():
        raise SystemExit(f"quick: {path} does not exist: this repository has no gate list yet")
    g = gl.load_table(path)
    bad = [t for t in g if t not in TIERS and t != "repo"]
    if bad:
        raise SystemExit(f"quick: {path}: unknown key {bad[0]} (expected repo, {', '.join(TIERS)})")
    for tier in TIERS:
        for e in g.get(tier) or []:
            if not isinstance(e, dict) or not e.get("name") or not e.get("run"):
                raise SystemExit(f"quick: {path}: every {tier} entry needs a name and a run line, found {e!r}")
    g.setdefault("repo", root.name)
    return g


def python_cmd(line: str) -> str:
    py = os.environ.get("DRISHTI_PYTHON")
    return re.sub(r"(^|&&\s*|;\s*|\|\|\s*)python3\b", lambda m: m.group(1) + shlex.quote(py), line) if py else line


def glob_match(pattern: str, path: str) -> bool:
    rx = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    return re.fullmatch(rx, path) is not None


def changed_paths(root: Path, base: str | None) -> list[str]:
    out: set[str] = set()
    r = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "-z", "--untracked-files=all"], capture_output=True, text=True)
    items = r.stdout.split("\0")
    i = 0
    while i < len(items):
        e = items[i]
        if len(e) > 3:
            out.add(e[3:])
            if e[0] in "RC":
                i += 1
        i += 1
    if base:
        r = subprocess.run(["git", "-C", str(root), "diff", "--name-only", "--diff-filter=d", f"{base}...HEAD"], capture_output=True, text=True)
        out.update(x for x in r.stdout.splitlines() if x)
    return sorted(p for p in out if (root / p).is_file())


class Run:
    def __init__(self) -> None:
        self.results: list[tuple[str, str, float, str]] = []     # (step, state, seconds, detail)

    def add(self, step: str, state: str, secs: float, detail: str = "") -> None:
        self.results.append((step, state, secs, detail))
        say(f"{state:7} {step} ({secs:.1f}s)" + (f": {detail}" if detail else ""))

    @property
    def failed(self) -> list[str]:
        return [s for s, st, _, _ in self.results if st == "FAILED"]


def run_line(root: Path, line: str, timeout: int = 600) -> tuple[int, str]:
    try:
        r = subprocess.run(python_cmd(line), cwd=root, shell=True, capture_output=True, text=True, timeout=timeout)
        rc = 0 if r.returncode == 5 and "pytest" in line else r.returncode      # pytest 5: nothing collected (no test of that kind here yet)
        return rc, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"


def runnable(entry: dict, jar: bool, root: Path) -> str | None:
    """None when the entry can run here, else the reason it is left to a later tier."""
    needs = str(entry.get("needs") or "none")
    if "jar" in needs and not (jar or os.environ.get("DRISHTI_BATCH_JAR")):
        return "needs the server jar (tier 1, or --jar / DRISHTI_BATCH_JAR)"
    if "framework" in needs and not (os.environ.get("DRISHTI_FRAMEWORK") or os.environ.get("DRISHTI_HOME")):
        return "needs a framework home (DRISHTI_FRAMEWORK)"
    m = re.search(r"sibling:([A-Za-z0-9_.-]+)", needs)
    if m and not (root.parent / m.group(1)).is_dir():
        return f"needs the clone {m.group(1)} beside this repository"
    for var in re.findall(r"env:([A-Z0-9_]+)", needs):
        if not os.environ.get(var):
            return f"needs {var} set"
    if "wheel" in needs and not any((root / "lib" / "wheels").glob("*.whl")):
        return "needs the pinned Lake wheel in lib/wheels (lib/lake-wheel.pin says how)"
    if "java" in needs or "heavy" in needs:
        return "needs a JVM build (tier 1)"
    if "node" in needs and not shutil.which("node"):
        return "needs node"
    return None


def step_entries(run: Run, root: Path, entries: list[dict], changed: list[str], jar: bool, label: str) -> None:
    for e in entries:
        t = time.time()
        paths = e.get("paths")
        if paths and not any(glob_match(g, p) for g in (paths if isinstance(paths, list) else [paths]) for p in changed):
            continue
        why = runnable(e, jar, root)
        if why:
            run.add(f"{label} {e['name']}", "skipped", 0, why)
            continue
        rc, out = run_line(root, e["run"])
        run.add(f"{label} {e['name']}", "ok" if rc == 0 else "FAILED", time.time() - t, "" if rc == 0 else "\n" + "\n".join(out.splitlines()[-25:]))


def step_guards(run: Run, root: Path, name: str, parent: Path | None, all_guards: bool) -> None:
    import pins, pack_sha, sutra_levels, vendor_refs
    t = time.time()
    repos = gl.RepoSet(parent, {name: str(root)})
    table = gl.load_table(HERE / "pins.yaml")
    try:
        for guard, fn in (("sutra-levels", lambda: sutra_levels.check(repos)),
                          ("pins", lambda: pins.check(table, repos)),
                          ("vendor-refs", lambda: (vendor_refs.check(repos), [])),
                          ("pack-sha", lambda: pack_sha.check(table, repos))):
            t0 = time.time()
            findings, notes = fn()
            mine = [f for f in findings if all_guards or f.repo == name]
            other = len(findings) - len(mine)
            detail = ("\n" + "\n".join("  " + f.line() for f in mine[:30]) if mine else "") + (f" ({other} in other repositories, not counted)" if other else "")
            run.add(f"guard {guard}", "FAILED" if mine else "ok", time.time() - t0, detail)
    finally:
        repos.close()


def step_changed(run: Run, root: Path, changed: list[str]) -> None:
    t = time.time()
    bad = []
    for p in changed:
        if p.endswith(HEADER_EXT) and not any(s in "/" + p for s in HEADER_SKIP):
            head = (root / p).read_text(encoding="utf-8", errors="replace")[:3000]
            if HEADER_MARK not in head:
                bad.append(p)
    run.add("licence header of changed files", "FAILED" if bad else "ok", time.time() - t, "missing in " + ", ".join(bad[:10]) if bad else "")
    t = time.time()
    py = [p for p in changed if p.endswith(".py")]
    errs = []
    for p in py:
        r = subprocess.run([sys.executable, "-c", "import sys,ast;ast.parse(open(sys.argv[1],encoding='utf-8').read(),sys.argv[1])", str(root / p)], capture_output=True, text=True)
        if r.returncode:
            errs.append(f"{p}: {r.stderr.strip().splitlines()[-1] if r.stderr.strip() else 'does not parse'}")
    run.add(f"python parse of {len(py)} changed file(s)", "FAILED" if errs else "ok", time.time() - t, "\n".join(errs))
    tests = [p for p in py if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", p)]
    if tests:
        t = time.time()
        pytest_py = os.environ.get("DRISHTI_PYTHON") or sys.executable
        r = subprocess.run([pytest_py, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *tests], cwd=root, capture_output=True, text=True)
        run.add(f"pytest --collect-only of {len(tests)} changed test file(s)", "ok" if r.returncode in (0, 5) else "FAILED", time.time() - t,
                "" if r.returncode in (0, 5) else "\n".join((r.stdout + r.stderr).strip().splitlines()[-20:]))
    js = [p for p in changed if p.endswith((".js", ".mjs", ".cjs")) and "vendor/" not in p and "/dist/" not in p]
    if js:
        t = time.time()
        if not shutil.which("node"):
            run.add(f"node --check of {len(js)} changed file(s)", "skipped", 0, "node is not installed")
        else:
            errs = []
            for p in js:
                f = str(root / p)
                r = subprocess.run(["node", "--check", f], capture_output=True, text=True)
                if r.returncode and p.endswith(".js"):    # a .js file may be an ES module: read it as one before refusing it
                    r = subprocess.run(["node", "--check", "--experimental-default-type=module", f], capture_output=True, text=True)
                if r.returncode:
                    errs.append(f"{p}: {(r.stderr.strip().splitlines() or ['does not parse'])[0]}")
            run.add(f"node --check of {len(js)} changed file(s)", "FAILED" if errs else "ok", time.time() - t, "\n".join(errs))


def metrics_line(tier: str, root: Path, run: Run, secs: float) -> None:
    path = Path(os.environ.get("DRISHTI_METRICS", Path.home() / ".cache" / "drishti-lanes" / "metrics.jsonl"))
    if not path.parent.is_dir():
        return
    sha = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "lane": os.environ.get("DRISHTI_LANE", root.name), "tier": tier, "repository": root.name,
            "sha": sha, "wait_s": 0, "run_s": round(secs, 1), "rc": 1 if run.failed else 0, "build_kind": "none"}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def cmd_commit(a) -> int:
    root = repo_root(a.repo)
    gates = load_gates(root)
    name = gates["repo"]
    parent = Path(a.parent or os.environ.get("DRISHTI_PARENT") or root.parent)
    changed = changed_paths(root, a.base)
    say(f"{name}: {len(changed)} changed path(s)")
    began, run = time.time(), Run()
    if not a.no_generators:
        step_entries(run, root, gates.get("generators") or [], changed, a.jar, "generator")
    step_guards(run, root, name, parent, a.all_guards)
    step_changed(run, root, changed)
    step_entries(run, root, gates.get("commit") or [], changed, a.jar, "commit")
    secs = time.time() - began
    over = " OVER BUDGET: a selector defect" if secs > 2 * BUDGET_S else (" over the 60 s budget" if secs > BUDGET_S else "")
    say(f"{'FAILED: ' + ', '.join(run.failed) if run.failed else 'ok'} in {secs:.1f}s{over}")
    metrics_line("0", root, run, secs)
    return 1 if run.failed else 0


def cmd_list(a) -> int:
    gates = load_gates(repo_root(a.repo))
    for e in gates.get(a.tier) or []:
        extra = " ".join(f"{k}={v}" for k, v in e.items() if k not in ("name", "run"))
        print(f"{e['name']}\t{e['run']}" + (f"\t[{extra}]" if extra else ""))
    return 0


def cmd_doctor(a) -> int:
    root = repo_root(a.repo)
    problems: list[str] = []
    notes: list[str] = []
    try:
        gates = load_gates(root)
        notes.append(f"gates.yaml: {sum(len(gates.get(t) or []) for t in TIERS)} entries for {gates['repo']}")
    except SystemExit as e:
        gates = None
        problems.append(str(e).removeprefix("quick: "))
    git = lambda *x: subprocess.run(["git", "-C", str(root), *x], capture_output=True, text=True).stdout.strip()
    notes.append(f"{root.name} at {git('rev-parse', '--short', 'HEAD') or '?'} on {git('rev-parse', '--abbrev-ref', 'HEAD') or '?'}")
    home = Path.home()
    tmp = os.environ.get("TMPDIR", "")
    if not tmp:
        problems.append("TMPDIR is not set (use ~/drishti-bench-scratch/tmp: /tmp is RAM)")
    elif Path(tmp).resolve() == Path("/tmp") or str(Path(tmp).resolve()).startswith("/tmp/"):
        problems.append(f"TMPDIR={tmp} is under /tmp (RAM): use ~/drishti-bench-scratch/tmp")
    envs = os.environ.get("DRISHTI_ENVS", "")
    if not envs:
        problems.append("DRISHTI_ENVS is not set: a gate would write the owner's settings folder")
    elif Path(envs).expanduser().resolve() == (home / "drishti-envs").resolve():
        problems.append(f"DRISHTI_ENVS={envs} is the owner's ~/drishti-envs")
    m2 = os.environ.get("DRISHTI_LOCAL_MAVEN_REPO", "")
    if m2 and Path(m2).expanduser().resolve() == (home / ".m2" / "repository").resolve():
        problems.append("DRISHTI_LOCAL_MAVEN_REPO is ~/.m2: builds use a lane m2")
    py = os.environ.get("DRISHTI_PYTHON")
    if not py:
        problems.append("DRISHTI_PYTHON is not set (the test interpreter)")
    elif not Path(py).is_file():
        problems.append(f"DRISHTI_PYTHON={py} does not exist")
    for tool in ("git", "node"):
        if not shutil.which(tool):
            notes.append(f"{tool} is not on the PATH (tests that need it will be skipped or fail)")
    batch = os.environ.get("BATCH")
    if not batch:
        notes.append("BATCH is not set: batch-set checks skipped (no batch set yet)")
    else:
        b = Path(batch)
        meta = b / "BATCH.json"
        if not meta.is_file():
            problems.append(f"{meta} does not exist")
        else:
            info = json.loads(meta.read_text(encoding="utf-8"))
            sha = git("rev-parse", "HEAD")
            want = (info.get("repositories") or {}).get(gates["repo"] if gates else root.name)
            if want and not sha.startswith(want[:7]) and not want.startswith(sha[:7]):
                dirty = git("status", "--porcelain")
                notes.append(f"this repository is at {sha[:10]}, the batch was built at {str(want)[:10]}" + ("" if dirty else " (no local change)"))
            jar = info.get("jar_sha256")
            libs = sorted((root / "lib").glob("drishti-server-*-exec.jar")) if (root / "lib").is_dir() else []
            if jar and libs:
                import hashlib
                got = hashlib.sha256(libs[-1].read_bytes()).hexdigest()
                if got != jar:
                    problems.append(f"{libs[-1]} is not the batch's jar (sha256 {got[:12]}, the batch {jar[:12]}): a red is not trusted")
            if not (b / "env.sh").is_file():
                problems.append(f"{b / 'env.sh'} does not exist")
    for n in notes:
        say("note: " + n)
    for p in problems:
        say("REFUSED: " + p)
    say("doctor: " + ("refuses, " + str(len(problems)) + " problem(s)" if problems else "ok"))
    return 1 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("commit", help="tier 0")
    c.add_argument("--repo")
    c.add_argument("--parent", help="the folder holding the other repositories' clones (default: next to this repository; DRISHTI_PARENT)")
    c.add_argument("--base", help="also count the paths changed since this ref (REF...HEAD)")
    c.add_argument("--all-guards", action="store_true", help="a guard finding in ANY repository fails the run (default: this repository's only)")
    c.add_argument("--jar", action="store_true", help="a server jar exists: run the generators that need it")
    c.add_argument("--no-generators", action="store_true")
    d = sub.add_parser("doctor", help="refuse, with the reason, when the lane is not fit to run a gate")
    d.add_argument("--repo")
    li = sub.add_parser("list", help="print the entries of a tier")
    li.add_argument("tier", choices=TIERS)
    li.add_argument("--repo")
    a = ap.parse_args(argv)
    return {"commit": cmd_commit, "doctor": cmd_doctor, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
