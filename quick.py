#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""quick.py: the one reader of every repository's tools/gates.yaml (i11 test plan, sections 1 to 3 and 7). ``commit``, ``merge``, ``batch``, ``doctor``, ``report``, ``list``, ``metric``.

    python3 quick.py commit [--repo DIR] [--parent DIR] [--base REF] [--all-guards] [--jar]   tier 0: before every commit, under 60 s, no JVM, no server
    python3 quick.py merge [--repo DIR] [--base REF] [--prefix P] [--no-heavy] [--no-doctor] [--dry-run]   tier 1: the repository's merge entries, in a heavy slot where they ask for one
    python3 quick.py batch --build [--parent DIR] [--ref REF] [--skip-build] [--dry-run]       tier 2: build the chain ONCE, publish i11-batch/B<nn> (BATCH.json, env.sh)
    python3 quick.py batch --run [--set DIR] [--only REPO,...] [--foreground] [--dry-run]       tier 2: run every repository's ``batch`` entries on that set, detached, logs in i11-batch/logs/
    python3 quick.py doctor [--repo DIR]                                                       refuse, with the reason, when the lane is not fit to run a gate
    python3 quick.py report [--since DAYS] [--lane L] [--json]                                  the measures (metrics.jsonl) and the batch set $BATCH
    python3 quick.py skips LOG|XML|DIR... [--repo DIR]                                                a skip that tools/skips-known.txt does not list, or a skip for a missing artefact, is a red
    python3 quick.py list TIER [--repo DIR]                                                    print the entries of generators | commit | merge | batch

``commit`` runs, in this order: (a) every ``generators`` entry of the repository's gates.yaml (its ``--check`` line; an entry that needs the
server jar runs when ``--jar`` or DRISHTI_BATCH_JAR says one exists, else it is named as skipped for tier 1); (b) the guards the repository lists as
``commit`` entries with the run line ``guard <name>`` (guards/: sutra-levels, pins, vendor-refs, pack-sha, generator-registry, leg-commands, parse), each
over this repository and the clones found under ``--parent`` (default: the folder holding this repository; DRISHTI_PARENT); a finding counts against
this repository only (``--all-guards``: against every repository); (c) the changed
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
    merge:   [ {name, run, heavy: quick|slot, paths?, needs?} ]     # tier 1: `heavy: quick` = HEAVY_QUICK=1 heavy.sh, `slot` = heavy.sh, none = direct
    batch:   [ ... ]                                                  # tier 2, run by the gate runners' `batch` step, listed here
    exempt:  [ {path: <glob>, reason: <why>} ]                        # scripts that accept --check or do not parse on purpose (guards generator-registry, parse)

A merge run line may hold ``<changed modules>`` (the Maven modules under java/ with a changed path) or ``<prefix>`` (--prefix, DRISHTI_LANE_PREFIX): an entry
whose placeholder cannot be filled is REFUSED (never run as written). A merge entry whose ``needs`` are unmet is REFUSED, not skipped: a merge that did not
run its gate is not a pass. Tier 1 also fails when the sha256 list of ~/drishti-envs (DRISHTI_OWNER_ENVS) differs before and after.
Measures: every run appends one line to DRISHTI_METRICS (default ~/.cache/drishti-lanes/metrics.jsonl) when its folder exists (quick_metrics.py)."""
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
import quick_batch  # noqa: E402
import quick_metrics  # noqa: E402
import quick_skips  # noqa: E402

TIERS = ("generators", "commit", "merge", "batch")
BUDGET_S = 60
MERGE_BUDGET_S = 600
HEAVY = Path(os.environ.get("DRISHTI_HEAVY") or Path.home() / ".cache" / "drishti-lanes" / "heavy.sh")
BASE_DEFAULT = "origin/i11/develop"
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
    bad = [t for t in g if t not in TIERS and t not in ("repo", "exempt")]
    if bad:
        raise SystemExit(f"quick: {path}: unknown key {bad[0]} (expected repo, {', '.join(TIERS)}, exempt)")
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


def batch_jar() -> bool:
    return bool(os.environ.get("DRISHTI_BATCH_JAR"))


def runnable(entry: dict, jar: bool, root: Path, tier: str = "commit") -> str | None:
    """None when the entry can run here, else the reason it is left to a later tier (commit) or refused (merge)."""
    needs = str(entry.get("needs") or "none")
    if "jar" in needs and not (jar or batch_jar()):
        return "needs the server jar (tier 1, or --jar / DRISHTI_BATCH_JAR)"
    if "framework" in needs and not (os.environ.get("DRISHTI_FRAMEWORK") or os.environ.get("DRISHTI_HOME")):
        return "needs a framework home (DRISHTI_FRAMEWORK)"
    m = re.search(r"sibling:([A-Za-z0-9_.-]+)", needs)
    if m and not (root.parent / m.group(1)).is_dir():
        return f"needs the clone {m.group(1)} beside this repository"
    for var in re.findall(r"env:([A-Z0-9_]+)", needs):
        if not os.environ.get(var):
            return f"needs {var} set"
    if "wheel" in needs and not any((root / "lib" / "wheels").glob("*.whl")) and not os.environ.get("DRISHTI_LAKE_WHEEL"):
        return "needs the pinned Lake wheel in lib/wheels (lib/lake-wheel.pin says how)"
    if ("java" in needs or "heavy" in needs) and tier == "commit":
        return "needs a JVM build (tier 1)"
    if "node" in needs and not shutil.which("node"):
        return "needs node"
    return None


GUARDS = {"sutra-levels": "sutra_levels", "pins": "pins", "vendor-refs": "vendor_refs", "pack-sha": "pack_sha",
          "generator-registry": "generator_registry", "leg-commands": "leg_commands", "parse": "parse_check",
          "names-not-used": "names_not_used"}


def run_guard(guard: str, root: Path, name: str, parent: Path | None, all_guards: bool) -> tuple[bool, str]:
    """One guard over this repository and the clones beside it: (ok, detail). A finding of another repository does not count (``all_guards``: it does)."""
    import importlib
    if guard not in GUARDS:
        return False, f"unknown guard {guard!r} (guards: {', '.join(GUARDS)})"
    mod = importlib.import_module(GUARDS[guard])
    repos = gl.RepoSet(parent, {name: str(root)})
    try:
        if guard == "pins":
            findings, _ = mod.check(gl.load_table(HERE / "pins.yaml"), repos)
        elif guard == "pack-sha":
            findings, _ = mod.check(gl.load_table(HERE / "pins.yaml"), repos)
        elif guard == "vendor-refs":
            findings = mod.check(repos)
        elif guard == "names-not-used":
            findings, _ = mod.check(repos, None if all_guards else name)
        else:
            findings, _ = mod.check(repos)
    finally:
        repos.close()
    mine = [f for f in findings if all_guards or f.repo == name]
    other = len(findings) - len(mine)
    detail = ("\n" + "\n".join("  " + f.line() for f in mine[:30]) if mine else "") + (f" ({other} in other repositories, not counted)" if other else "")
    return not mine, detail


SLOW = re.compile(r"conformance|teavm|browser|playwright|build_js|\bverify\b", re.I)
CROSS_REPO_GUARDS = ("sutra-levels", "pins", "vendor-refs", "pack-sha", "leg-commands")


def slow_reason(entry: dict) -> str | None:
    """Why a ``commit`` entry is not tier 0 (budget 60 s): it says ``tier: 1``, or its name or run line names a conformance, TeaVM, browser or
    build suite (js-bundles-conformance ran 287 s). The merge list holds the same suite; tier 1 runs it."""
    if str(entry.get("tier", "0")) in ("1", "merge"):
        return "tier 1 (merge): the entry says so"
    if SLOW.search(str(entry.get("name", "")) + " " + str(entry.get("run", ""))):
        return "tier 1 (merge): a conformance / TeaVM / browser suite is slower than the 60 s of tier 0"
    return None


def missing_repos(root: Path, name: str, parent: Path) -> list[str]:
    """The repositories the cross-repository guards compare that are not under ``parent`` (this repository, at ``root``, never counts)."""
    return [n for n in gl.FOLDERS if n != name and not (parent / n).is_dir()]


def step_entries(run: Run, root: Path, entries: list[dict], changed: list[str], jar: bool, label: str, parent: Path | None = None, all_guards: bool = False) -> None:
    name = root.name
    for e in entries:
        t = time.time()
        paths = e.get("paths")
        if paths and not any(glob_match(g, p) for g in (paths if isinstance(paths, list) else [paths]) for p in changed):
            continue
        why = runnable(e, jar, root) or (slow_reason(e) if label == "commit" else None)
        if why:
            run.add(f"{label} {e['name']}", "skipped", 0, why)
            continue
        line = str(e["run"]).strip()
        if line.startswith("guard "):
            ok, detail = run_guard(line.split(None, 1)[1].strip(), root, name, parent, all_guards)
            run.add(f"{label} {e['name']}", "ok" if ok else "FAILED", time.time() - t, detail)
            continue
        rc, out = run_line(root, line)
        errors = collect_errors(out) if rc else []                 # a pytest entry that could not collect: each file with its own reason (the summary cuts them short)
        detail = "\n".join([*errors, *out.strip().splitlines()[-1:]]) if errors else "\n".join(out.splitlines()[-25:])
        run.add(f"{label} {e['name']}", "ok" if rc == 0 else "FAILED", time.time() - t, "" if rc == 0 else "\n" + detail)


def collect_groups(root: Path, tests: list[str]) -> dict[str, list[str]]:
    """The changed test files by test tree: the top-most folder above each that holds a conftest.py ('' for none)."""
    out: dict[str, list[str]] = {}
    for p in tests:
        parts = Path(p).parts[:-1]
        top = next((str(Path(*parts[:i])) for i in range(1, len(parts) + 1) if (root / Path(*parts[:i]) / "conftest.py").is_file()), "")
        out.setdefault(top, []).append(p)
    return out


def collect_errors(out: str) -> list[str]:
    """One line per file pytest could not collect: ``ERROR <file>: <the last line of its error>``."""
    lines = []
    for block in re.split(r"(?m)^_+ ERROR collecting ", out)[1:]:
        name = block.split(" ", 1)[0].strip("_ \n")
        why = [x[1:].strip() for x in block.splitlines() if x.startswith("E ")]
        lines.append(f"ERROR {name}: {why[-1] if why else 'no reason printed'}"[:400])
    return lines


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
        bad = []
        for files in collect_groups(root, tests).values():       # one process per test tree, as their own runs collect them: two trees' conftest modules never meet
            r = subprocess.run([pytest_py, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *files], cwd=root, capture_output=True, text=True)
            if r.returncode not in (0, 5):
                bad += collect_errors(r.stdout + r.stderr) or ["\n".join((r.stdout + r.stderr).strip().splitlines()[-20:])]
        run.add(f"pytest --collect-only of {len(tests)} changed test file(s)", "FAILED" if bad else "ok", time.time() - t, "\n".join(bad))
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


def head_sha(root: Path) -> str:
    return subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()


def metrics_line(tier: str, root: Path, run: Run, secs: float, wait: float = 0.0, build_kind: str = "none") -> None:
    quick_metrics.append(tier, root.name, head_sha(root), secs, 1 if run.failed else 0, wait, build_kind)


def cmd_commit(a) -> int:
    root = repo_root(a.repo)
    gates = load_gates(root)
    name = gates["repo"]
    parent = Path(a.parent or os.environ.get("DRISHTI_PARENT") or root.parent)
    cross = [e for e in gates.get("commit") or [] if str(e.get("run", "")).startswith("guard ") and str(e["run"]).split(None, 1)[1].strip() in CROSS_REPO_GUARDS and not slow_reason(e)]
    explicit = bool(a.parent or os.environ.get("DRISHTI_PARENT"))
    if (a.all_guards or (explicit and cross)) and len(gone := missing_repos(root, name, parent)) == len([n for n in gl.FOLDERS if n != name]):
        say(f"quick: {parent} holds none of the repositories the guards compare: {', '.join(gone)} (a guard over nothing passes for no reason; point --parent at the folder of the clones)")
        return 2
    changed = changed_paths(root, a.base)
    say(f"{name}: {len(changed)} changed path(s)")
    began, run = time.time(), Run()
    if not a.no_generators:
        step_entries(run, root, gates.get("generators") or [], changed, a.jar, "generator")
    step_changed(run, root, changed)
    step_entries(run, root, gates.get("commit") or [], changed, a.jar, "commit", parent, a.all_guards)
    secs = time.time() - began
    over = " OVER BUDGET: a selector defect" if secs > 2 * BUDGET_S else (" over the 60 s budget" if secs > BUDGET_S else "")
    say(f"{'FAILED: ' + ', '.join(run.failed) if run.failed else 'ok'} in {secs:.1f}s{over}")
    metrics_line("0", root, run, secs)
    return 1 if run.failed else 0


def changed_modules(root: Path, changed: list[str]) -> list[str]:
    """Maven modules a diff touches: the first folder under java/ (or the first folder, when the pom sits at the root) with a pom.xml."""
    mods = []
    for p in changed:
        parts = p.split("/")
        if parts[0] == "java" and len(parts) > 2 and (root / "java" / parts[1] / "pom.xml").is_file():
            mods.append(parts[1])
    return sorted(set(mods))


def fill(line: str, root: Path, changed: list[str], prefix: str | None) -> tuple[str | None, str]:
    """The run line with its placeholders filled, or (None, reason). ``-Dtest=<own tests + touched conformance>`` is dropped: the modules' own tests run."""
    if "<own tests + touched conformance>" in line:
        line = re.sub(r"\s*-Dtest=<own tests \+ touched conformance>", "", line)
    if "<changed modules>" in line:
        mods = changed_modules(root, changed)
        if not mods:
            return None, "no java module changed"
        line = line.replace("<changed modules>", ",".join(mods))
    if "<prefix>" in line:
        if not prefix:
            return None, "needs --prefix (or DRISHTI_LANE_PREFIX): the id prefix of the lane's own pages"
        line = line.replace("<prefix>", shlex.quote(prefix))
    m = re.search(r"<[a-z][^<>]*>", line)
    return (None, f"placeholder {m.group(0)} is not filled by quick.py") if m else (line, "")


def run_heavy(root: Path, line: str, kind: str, use_heavy: bool) -> tuple[int, str, float]:
    """(rc, output, seconds waited for the slot). heavy: quick = HEAVY_QUICK=1, slot = a slot, none = direct; heavy.sh is only CALLED here, never changed."""
    if not use_heavy or kind not in ("quick", "slot") or not HEAVY.is_file():
        rc, out = run_line(root, line, timeout=1800)
        return rc, out, 0.0
    env = {**os.environ, **({"HEAVY_QUICK": "1"} if kind == "quick" else {})}
    began = time.time()
    p = subprocess.Popen([str(HEAVY), "bash", "-c", python_cmd(line)], cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    taken, out = None, []
    for text in p.stdout:
        out.append(text)
        if taken is None and re.match(r"\[heavy\.sh\] (quick )?slot", text):
            taken = time.time()
    rc = p.wait()
    return rc, "".join(out).strip(), (taken or began) - began


def build_kind_of(entry: dict, line: str) -> str:
    if re.search(r"\bverify\b|\s-am\b", line):
        return "reactor"
    return "incremental" if ("java" in str(entry.get("needs") or "") or re.search(r"mvnw|app\.py build|drill\.sh --gate|-Dtest=", line)) else "none"


def cmd_merge(a) -> int:
    root = repo_root(a.repo)
    gates = load_gates(root)
    name = gates["repo"]
    base = a.base or (BASE_DEFAULT if subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "-q", BASE_DEFAULT], capture_output=True).returncode == 0 else None)
    changed = changed_paths(root, base)
    prefix = a.prefix or os.environ.get("DRISHTI_LANE_PREFIX")
    entries = gates.get("merge") or []
    say(f"{name}: {len(changed)} changed path(s) against {base or 'the working tree only'}; {len(entries)} merge entr{'y' if len(entries) == 1 else 'ies'}")
    if not a.no_doctor and not a.dry_run and cmd_doctor(argparse.Namespace(repo=str(root))) != 0:
        say("REFUSED: a red is trusted only after a green doctor (--no-doctor to skip, for a test)")
        return 2
    run, began, waited, kinds = Run(), time.time(), 0.0, []
    before = quick_batch.envs_digest()
    for e in entries:
        t = time.time()
        paths = e.get("paths")
        if paths and not any(glob_match(g, p) for g in (paths if isinstance(paths, list) else [paths]) for p in changed):
            continue
        line, why = fill(str(e["run"]).strip(), root, changed, prefix)
        if line is None:
            state = "skipped" if why == "no java module changed" else "REFUSED"
            run.add(f"merge {e['name']}", "skipped" if state == "skipped" else "FAILED", 0, why)
            continue
        why = runnable(e, True, root, "merge")
        if why:
            run.add(f"merge {e['name']}", "FAILED", 0, "REFUSED: " + why)
            continue
        if a.dry_run:
            run.add(f"merge {e['name']}", "planned", 0, f"[{e.get('heavy') or 'direct'}] {line}")
            continue
        rc, out, wait = run_heavy(root, line, str(e.get("heavy") or ""), not a.no_heavy)
        waited += wait
        kinds.append(build_kind_of(e, line))
        run.add(f"merge {e['name']}", "ok" if rc == 0 else "FAILED", time.time() - t - wait, ("" if rc == 0 else "\n" + "\n".join(out.splitlines()[-25:])) + (f" (waited {wait:.0f}s for a slot)" if wait >= 1 else ""))
    after = quick_batch.envs_digest()
    if after != before:
        changed_files = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        run.add("owner envs unchanged", "FAILED", 0, "the run changed the owner's settings folder: " + ", ".join(changed_files[:10]))
    secs = time.time() - began - waited
    over = f" OVER the {MERGE_BUDGET_S} s budget" if secs > MERGE_BUDGET_S else ""
    say(f"merge tier {secs:.0f} s of {MERGE_BUDGET_S} s budget{over}" + (f" (+{waited:.0f} s waiting for slots)" if waited >= 1 else ""))
    say(f"{'FAILED: ' + ', '.join(run.failed) if run.failed else 'ok'}")
    if not a.dry_run:
        kind = "reactor" if "reactor" in kinds else ("incremental" if "incremental" in kinds else "none")
        metrics_line("1", root, run, secs, waited, kind)
    return 1 if run.failed else 0


def batch_plan(set_dir: Path, only: list[str] | None = None) -> list[dict]:
    """Every ``batch`` entry of every clone of the set: {repo, folder, name, run, heavy, timeout, refuse}. An entry whose ``needs`` are unmet is planned with ``refuse``
    (the run records it as FAILED: a batch that did not run its suite is not a pass). The set's own environment (env.sh) holds the jar and the homes."""
    plan: list[dict] = []
    src = set_dir / "src"
    added = [v for v in quick_batch.HOMES if v not in os.environ]      # env.sh exports every home of the set: a `needs: env:DRISHTI_*_HOME` is met in the run
    os.environ.update({v: str(src) for v in added})
    for folder in sorted(p for p in src.iterdir() if (p / "tools" / "gates.yaml").is_file()) if src.is_dir() else []:
        if only and folder.name not in only:
            continue
        gates = load_gates(folder)
        for e in gates.get("batch") or []:
            why = runnable(e, True, folder, "merge")
            plan.append({"repo": gates["repo"], "folder": folder.name, "name": e["name"], "run": str(e["run"]).strip(), "heavy": str(e.get("heavy") or "slot"),
                         "timeout": os.environ.get("DRISHTI_BATCH_TIMEOUT") or str(e.get("timeout") or "90m"), "refuse": why})
    for v in added:
        os.environ.pop(v, None)
    return plan


def cmd_batch(a) -> int:
    index = HERE
    if a.run:
        set_dir = Path(a.set or os.environ.get("BATCH") or quick_batch.BATCH_ROOT / "current").resolve()
        if not (set_dir / "BATCH.json").is_file():
            raise SystemExit(f"quick: {set_dir} is not a batch set (no BATCH.json): run `quick.py batch --build` first")
        plan = batch_plan(set_dir, [x for x in (a.only or "").split(",") if x])
        if not plan:
            raise SystemExit(f"quick: no repository of {set_dir} lists a batch entry")
        return quick_batch.run_set(index, set_dir, plan, Path(a.logs) if a.logs else None, not a.no_heavy, a.foreground, a.dry_run, os.environ.get("DRISHTI_PYTHON"))
    if not a.build:
        raise SystemExit("quick: batch needs --build (make the set) or --run (run the repositories' batch entries on it)")
    parent = Path(a.parent or os.environ.get("DRISHTI_PARENT") or index.parent)
    refs = ([a.ref] if a.ref else []) + ["origin/i11/develop", "origin/i10/develop", "origin/main"]
    began = time.time()
    rc = quick_batch.build_set(index, parent, Path(a.root) if a.root else None, refs, a.skip_build, not a.no_heavy, a.dry_run, os.environ.get("DRISHTI_PYTHON"))
    if not a.dry_run:
        quick_metrics.append("2", "batch-set", head_sha(index), time.time() - began, rc, 0.0, "chain" if not a.skip_build else "none")
    return rc


def cmd_report(a) -> int:
    rows = quick_metrics.read(Path(a.file) if a.file else None, a.since, a.lane, a.repository)
    if a.json:
        print(json.dumps({"summary": quick_metrics.summary(rows), "runs": len(rows)}, indent=1))
    else:
        print(quick_metrics.table(rows))
        batch = Path(a.batch or os.environ.get("BATCH") or quick_batch.BATCH_ROOT / "current")
        if (batch / "BATCH.json").is_file():
            print("\n".join(quick_batch.describe(batch)))
    return 0


def cmd_metric(a) -> int:
    line = quick_metrics.append(a.tier, a.repository, a.sha or "", a.run_s, a.rc, a.wait_s, a.build_kind, a.lane)
    print(json.dumps(line) if line else "quick: no metrics folder, nothing written")
    return 0


def cmd_skips(a) -> int:
    root = repo_root(a.repo)
    logs = [Path(x) for x in a.logs]
    missing_files = [str(x) for x in logs if not (x.is_file() or x.is_dir())]
    if missing_files:
        raise SystemExit("quick: no such log: " + ", ".join(missing_files))
    skips = quick_skips.collect(logs)
    known = quick_skips.load_known(root / "tools" / "skips-known.txt")
    unknown, missing = quick_skips.judge(skips, known)
    say(f"{len(skips)} distinct skip(s); {len(known)} known entr{'y' if len(known) == 1 else 'ies'} in {root.name}/tools/skips-known.txt")
    for u in unknown:
        say("UNKNOWN SKIP (a red): " + u)
    for m in missing:
        say("SKIP FOR A MISSING ARTEFACT (a red in a batch or release run): " + m)
    say("ok" if not unknown and not missing else f"FAILED: {len(unknown)} unknown, {len(missing)} for a missing artefact")
    return 1 if unknown or missing else 0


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
            jar = (info.get("jar") or {}).get("sha256") or info.get("jar_sha256")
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
    os.environ.setdefault("MAVEN_ARGS", "-o")                     # no Maven call of any entry asks a public repository (as heavy.sh, for the entries that run outside it)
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
    sk = sub.add_parser("skips", help="compare the skips of a pytest -rs log or JUnit file with tools/skips-known.txt (an unknown skip is a red)")
    sk.add_argument("logs", nargs="+")
    sk.add_argument("--repo")
    li = sub.add_parser("list", help="print the entries of a tier")
    li.add_argument("tier", choices=TIERS)
    li.add_argument("--repo")
    m = sub.add_parser("merge", help="tier 1")
    m.add_argument("--repo")
    m.add_argument("--base", help=f"count the paths changed since this ref (default {BASE_DEFAULT} when it exists)")
    m.add_argument("--prefix", help="the id prefix of the lane's own pages (census --only <prefix>); DRISHTI_LANE_PREFIX")
    m.add_argument("--no-heavy", action="store_true", help="run the entries directly, not through heavy.sh (a test, or a light entry)")
    m.add_argument("--no-doctor", action="store_true")
    m.add_argument("--dry-run", action="store_true", help="print what would run")
    b = sub.add_parser("batch", help="tier 2: build the batch set, or run the repositories' batch entries on it")
    b.add_argument("--build", action="store_true")
    b.add_argument("--run", action="store_true", help="run every repository's `batch` entries on the set, detached; logs and summary.tsv in --logs")
    b.add_argument("--set", help="the set to run on (default $BATCH, else i11-batch/current)")
    b.add_argument("--only", help="comma-separated repository folders (default: every repository of the set that lists batch entries)")
    b.add_argument("--logs", help="the run's log folder (default i11-batch/logs/<set>-<time>)")
    b.add_argument("--foreground", action="store_true", help="wait for the run (a test, or the lead's own terminal) instead of detaching")
    b.add_argument("--parent", help="the folder holding the clones the set is cloned from (default: next to the index; DRISHTI_PARENT)")
    b.add_argument("--ref", help="the first ref tried in every clone (then origin/i11/develop, origin/i10/develop, origin/main)")
    b.add_argument("--root", help="the folder of the sets (default ~/drishti-bench-scratch/i11-batch; DRISHTI_BATCH_ROOT)")
    b.add_argument("--skip-build", action="store_true", help="record what the clones already hold")
    b.add_argument("--no-heavy", action="store_true")
    b.add_argument("--dry-run", action="store_true")
    r = sub.add_parser("report", help="the measures and the batch set")
    r.add_argument("--since", type=float, help="only the last N days")
    r.add_argument("--lane")
    r.add_argument("--repository")
    r.add_argument("--file", help="a metrics file other than DRISHTI_METRICS")
    r.add_argument("--batch", help="a batch set folder (default $BATCH, else i11-batch/current)")
    r.add_argument("--json", action="store_true")
    mt = sub.add_parser("metric", help="append one line to metrics.jsonl (for a runner that is not quick.py)")
    mt.add_argument("--tier", required=True, choices=("0", "1", "2", "3"), help="0 commit, 1 merge, 2 batch, 3 release (rehearsal, drill chain)")
    mt.add_argument("--repository", required=True)
    mt.add_argument("--run-s", type=float, required=True)
    mt.add_argument("--rc", type=int, default=0)
    mt.add_argument("--wait-s", type=float, default=0.0)
    mt.add_argument("--sha")
    mt.add_argument("--lane")
    mt.add_argument("--build-kind", default="none", choices=("none", "incremental", "chain", "reactor"))
    a = ap.parse_args(argv)
    return {"commit": cmd_commit, "merge": cmd_merge, "batch": cmd_batch, "doctor": cmd_doctor, "list": cmd_list, "report": cmd_report, "metric": cmd_metric, "skips": cmd_skips}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
