#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill_ready: the one-command pre-drill check of Drishti i11 (target 15 minutes), so the release drill stops failing on things a cheap check catches.

    DRISHTI_PYTHON=/path/to/the/test/interpreter/bin/python \\
      python3 drill_ready.py --src <folder with one checkout per repository> --out <log folder> [--release] [--m2 DIR] [--m2-seed DIR]

Every check calls a tool the repositories already own (guards of the index repository, quick.py gates.yaml tiers, tools/docs/generate.py, gate_static.py,
md_to_pdf.py --check, the repositories' own pytest and JUnit guard tests); the only code here is glue plus three small checks nothing owned
(-dev/SNAPSHOT grep, Sutra level vs the Rachana level, rachana-brief in .dmod). Maven goes through ~/.cache/drishti-lanes/heavy.sh with -Dmaven.repo.local=--m2
(never ~/.m2). Prints one PASS/FAIL/SKIP table; exit 0 only when no row is FAIL. See README.md."""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import traceback
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HOME = Path.home()
HEAVY = Path(os.environ.get("HEAVY_HOME") or HOME / ".cache" / "drishti-lanes") / "heavy.sh"
SCRATCH = HOME / "drishti-bench-scratch"
REPOS = ("drishti", "drishti-tools", "drishti-rachana", "drishti-lake", "drishti-math", "drishti-api", "drishti-ai", "drishti-platform-engines", "drishti-risk",
         "drishti-rupaka", "drishti-banking", "drishti-elements", "drishti-genui-sample", "drishti-genomics", "drishti-modules", "drishti-platform")
HOMES = {"DRISHTI_FRAMEWORK": "drishti", "DRISHTI_TOOLS_HOME": "drishti-tools", "DRISHTI_AI_HOME": "drishti-ai", "DRISHTI_API_HOME": "drishti-api",
         "DRISHTI_RUPAKA_HOME": "drishti-rupaka", "DRISHTI_RISK_HOME": "drishti-risk", "DRISHTI_ENGINES_HOME": "drishti-platform-engines",
         "DRISHTI_BANKING_HOME": "drishti-banking", "DRISHTI_ELEMENTS_HOME": "drishti-elements", "DRISHTI_RACHANA_HOME": "drishti-rachana",
         "DRISHTI_RACHANA": "drishti-rachana", "DRISHTI_LAKE_HOME": "drishti-lake", "DRISHTI_ELEMENTS": "drishti-elements"}
# the framework guard tests (class names; the module is found by searching the checkout)
GUARD_TESTS = ["BrandingLiteralTest", "ArchitectureRulesTest", "MicrokernelBoundaryGuardsTest", "MicrokernelReachGuardsTest",
               "MicrokernelLauncherAndMemoryGuardsTest", "MicrokernelThreadGuardsTest", "MicrokernelDocTest", "NoBiProductInKernelGuardTest",
               "TokenScopeGuardTest", "TestPathsGuardTest", "LaunchRootsTest"]
BOOT_TESTS = ["KernelWithoutModulesTest"]      # @SpringBootTest: the bare kernel
# testing/drishti-modules-it: its tests run in the integration-test phase (`verify`, which repackages the modules and the exec jar), so they run ALONE, after every other Maven
# run in the framework checkout (the full context boot with all capabilities + market_data; the module architecture rules)
MODULES_IT_TESTS = ["ModuleHealthTest", "ModuleArchitectureRulesTest"]
GUARDS = {"sutra-levels": "sutra_levels", "pins": "pins", "vendor-refs": "vendor_refs", "pack-sha": "pack_sha", "generator-registry": "generator_registry",
          "leg-commands": "leg_commands", "parse": "parse_check"}


class Ctx:
    def __init__(self, a):
        self.a = a
        self.src = Path(a.src).expanduser().resolve()
        self.out = Path(a.out).expanduser().resolve()
        self.logs = self.out / "logs"
        self.py = a.python
        self.m2 = Path(a.m2).expanduser().resolve()
        self.fw = self.src / "drishti"
        self.index = self.src / "drishti-platform"
        self.release = a.release
        self.rows: list[dict] = []
        self.env = self.make_env()
        self.heads: dict[str, str] = {}

    def make_env(self) -> dict:
        e = dict(os.environ)
        tmp = SCRATCH / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        e.update(TMPDIR=str(tmp), DRISHTI_PYTHON=self.py, PYTHONDONTWRITEBYTECODE="1", DRISHTI_DATA_DIR=str(self.out / "data"),
                 DRISHTI_PARENT=str(self.src), DRISHTI_METRICS="/nonexistent-drill-ready-metrics/m.jsonl")
        for k, r in HOMES.items():
            e[k] = str(self.src / r)
        jdk = e.get("DRILL_JAVA_HOME") or "/usr/lib/jvm/java-25-openjdk-amd64"      # the drill's one JDK, the default of drill.env
        e["JAVA_HOME"] = e["DRISHTI_JAVA_HOME"] = e["DRILL_JAVA_HOME"] = jdk
        e.setdefault("MAVEN_ARGS", "-o -Daether.offline.protocols=file")      # no public repository (as drill.env); the SDK's repository is a folder, which a bare -o refuses
        e["PATH"] = os.path.join(jdk, "bin") + os.pathsep + e.get("PATH", "")
        e["MAVEN_OPTS"] = f"-Dmaven.repo.local={self.m2}"
        e["DRISHTI_LOCAL_MAVEN_REPO"] = str(self.m2)
        e["DRILL_PYOVERLAY"] = e.get("DRILL_PYOVERLAY") or str(SCRATCH / "i9b-pyoverlay")
        e["PLAYWRIGHT_BROWSERS_PATH"] = e.get("PLAYWRIGHT_BROWSERS_PATH") or str(HOME / ".cache" / "ms-playwright")
        e["PYTHONPATH"] = os.pathsep.join(p for p in (e["DRILL_PYOVERLAY"], e.get("PYTHONPATH", "")) if p)
        return e

    def pyline(self, line: str) -> str:
        return re.sub(r"(^|&&\s*|;\s*|\|\|\s*)python3\b", lambda m: m.group(1) + shlex.quote(self.py), line)

    def sh(self, name: str, line: str | list, cwd: Path, timeout: int = 900, env: dict | None = None, heavy: bool = False) -> tuple[int, str]:
        """Runs a command, log to logs/<name>.log; (rc, text). heavy: through heavy.sh unless --no-heavy."""
        cmd = line if isinstance(line, list) else ["bash", "-c", self.pyline(line)]
        if heavy and not self.a.no_heavy:
            cmd = [str(HEAVY), *cmd]
        log = self.logs / (re.sub(r"[^A-Za-z0-9_.-]+", "_", name) + ".log")
        try:
            r = subprocess.run(cmd, cwd=cwd, env=env or self.env, capture_output=True, text=True, timeout=timeout)
            text, rc = (r.stdout + r.stderr), r.returncode
        except subprocess.TimeoutExpired as e:
            text, rc = f"timed out after {timeout}s\n{(e.stdout or b'')[-2000:]!r}", 124
        log.write_text(f"$ {' '.join(map(str, cmd))}\n(cwd {cwd})\n{text}\nrc={rc}\n", encoding="utf-8")
        return rc, text

    def add(self, group: str, name: str, status: str, secs: float, detail: str = "") -> None:
        self.rows.append({"group": group, "check": name, "status": status, "secs": round(secs, 1), "detail": detail.strip()[:600]})
        print(f"  {status:4} {group:>2} {name} ({secs:.0f}s)" + (f": {detail.strip().splitlines()[0][:160]}" if detail.strip() else ""), flush=True)

    def check(self, group: str, name: str, fn, *args) -> None:
        t = time.time()
        try:
            status, detail = fn(*args)
        except Exception:
            status, detail = "FAIL", "check crashed: " + traceback.format_exc().splitlines()[-1]
        self.add(group, name, status, time.time() - t, detail)


def tail(text: str, n: int = 6) -> str:
    return "\n".join([l for l in text.strip().splitlines() if l.strip()][-n:])


def ok(rc: int, text: str) -> tuple[str, str]:
    return ("PASS", "") if rc == 0 else ("FAIL", f"rc={rc}: " + tail(text, 4))


# ------------------------------------------------------------------------------------------------------------------------ doctor
def doctor(c: Ctx) -> list[str]:
    problems = []
    for r in REPOS:
        if not (c.src / r).is_dir():
            problems.append(f"missing checkout {c.src / r}")
    if not Path(c.py).is_file():
        problems.append(f"DRISHTI_PYTHON {c.py} not found")
    if not c.a.no_heavy and not HEAVY.is_file():
        problems.append(f"{HEAVY} missing (use --no-heavy only inside a slot the caller holds)")
    if str(c.m2).startswith(str(HOME / ".m2")):
        problems.append("--m2 must not be ~/.m2")
    for r in REPOS:
        if (c.src / r / ".git").exists():
            c.heads[r] = subprocess.run(["git", "-C", str(c.src / r), "rev-parse", "--short=10", "HEAD"], capture_output=True, text=True).stdout.strip() or "?"
    return problems


def disk_row(c: Ctx) -> tuple[str, str]:
    """Free disk (the guards of heavy.sh and the chain refuse to start under 100 GB) and the size of the scratch folder, so a full disk is seen before a run, not during it."""
    free = shutil.disk_usage(SCRATCH).free / 2**30
    r = subprocess.run(["du", "-sk", "--max-depth=0", str(SCRATCH)], capture_output=True, text=True, timeout=300)
    used = int(r.stdout.split()[0]) / 2**20 if r.stdout.split() else 0
    detail = f"{free:.0f} GB free, scratch folder {used:.0f} GB"
    return ("FAIL", f"{detail}: under 100 GB free (heavy.sh and the chain refuse to start): run drill/clean.py batch-logs and remove merged lanes' m2 folders") if free < 100 else ("PASS", detail)


STORE_LAKES = 5          # the stores leg's lakes at 10K trades (delta, iceberg, files, postgres, aerospike), each about this many GB (measured in the T5 runs)
STORE_LAKE_GB = 6


def docker_row(c: Ctx) -> tuple[str, str]:
    """The stores leg (i12 T6b) and the libs leg's containers part need a usable Docker; free disk for the leg's five lakes beside the 100 GB the chain keeps."""
    r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=60) if shutil.which("docker") else None
    if r is None or r.returncode != 0:
        return "FAIL", "Docker is not usable (docker info failed): the stores leg and the libs leg's containers part are red without it"
    free = shutil.disk_usage(SCRATCH).free / 2**30
    need = 100 + STORE_LAKES * STORE_LAKE_GB
    return ("FAIL", f"Docker {r.stdout.strip()}; {free:.0f} GB free, the stores leg needs {need} GB (100 kept + {STORE_LAKES} lakes)") if free < need else ("PASS", f"Docker {r.stdout.strip()}; {free:.0f} GB free for the {STORE_LAKES} store lakes")


def preflight_rows(c: Ctx, built: bool = False) -> bool:
    """What the drill's legs need (preflight.py), one row each, judged on the checkouts of --src with the environment the legs get. True when every row passes."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import preflight
    if built:
        env, why = preflight.load_env(c.a.drill_release)
        got = preflight.built_rows(env, c.src) if env else [("drill environment", False, why)]
    else:
        got = preflight.rows(c.a.drill_release, c.src)
    for name, ok_, detail in got:
        c.add("B" if built else "0", ("built: " if built else "drill: ") + name, "PASS" if ok_ else "FAIL", 0, detail)
    return all(r[1] for r in got)


def dirty(c: Ctx) -> dict[str, str]:
    out = {}
    for r in REPOS:
        if (c.src / r / ".git").exists():
            p = subprocess.run(["git", "-C", str(c.src / r), "status", "--porcelain"], capture_output=True, text=True)
            if p.stdout.strip():
                out[r] = p.stdout
    return out


# ------------------------------------------------------------------------------------------------------------------------ 1 generated docs
def guard_row(c: Ctx, g: str) -> tuple[str, str]:
    cmd = [c.py, str(c.index / "guards" / (GUARDS[g] + ".py")), "--parent", str(c.src), "--repo", f"drishti-engines={c.src / 'drishti-platform-engines'}"]
    if g == "pins" and c.release:
        cmd.append("--release")
    rc, t = c.sh(f"guard-{g}", cmd, c.index)
    return ok(rc, t)


def generate_check(c: Ctx) -> None:
    t0 = time.time()
    rc, t = c.sh("docs-generate", "python3 tools/docs/generate.py --check", c.fw, 600)
    seen = False
    for m in re.finditer(r"^\s+(current|STALE|FAILED|written)\s+(.+?) \(\d", t, re.M):
        seen = True
        c.add("1", "docs generate: " + m.group(2)[:70], "PASS" if m.group(1) == "current" else "FAIL", 0, "" if m.group(1) == "current" else "stale: see logs/docs-generate.log")
    if not seen:
        c.add("1", "docs generate --check", "FAIL", time.time() - t0, tail(t, 4))


def gate_static(c: Ctx) -> None:
    rc, t = c.sh("gate-static-list", "python3 tools/drillkit/gate_static.py commands", c.fw)
    cmds = [l.strip() for l in t.splitlines() if l.strip().startswith("python3 ")]
    if rc or not cmds:
        c.add("1", "gate-static command list", "FAIL", 0, tail(t, 3))
        return
    def one(line):
        t1 = time.time()
        rc1, t2 = c.sh("gate-static-" + line.split()[1].replace("/", "_") + "-" + str(abs(hash(line)) % 1000), line, c.fw, 600)
        return line, rc1, t2, time.time() - t1
    with cf.ThreadPoolExecutor(4) as ex:
        for line, rc1, t2, secs in ex.map(one, cmds):
            s, d = ok(rc1, t2)
            c.add("1", "gate-static: " + line.replace("python3 ", "")[:70], s, secs, d)


def quick_commit(c: Ctx, repo: str) -> tuple[str, str]:
    if not (c.src / repo / "tools" / "gates.yaml").is_file():
        return "SKIP", "no tools/gates.yaml"
    cmd = [c.py, str(c.index / "quick.py"), "commit", "--repo", str(c.src / repo), "--parent", str(c.src)]
    env = dict(c.env)
    if repo in ("drishti-banking", "drishti-rupaka"):      # the applications' generators import the framework's tools (guide_data ...): the leg's overlay
        env["PYTHONPATH"] = os.pathsep.join([str(c.fw / "tools"), str(c.fw / "tools" / "docs"), env.get("PYTHONPATH", "")])
    if c.jar():
        cmd.append("--jar")
    rc, t = c.sh(f"quick-commit-{repo}", cmd, c.index, 1200, env=env)
    left = [l for l in t.splitlines() if re.match(r"quick:\s+(skipped|SKIP)", l, re.I)]
    s, d = ok(rc, t)
    failed = [l.split(":", 1)[1].strip()[:90] for l in t.splitlines() if re.match(r"quick:\s+FAIL", l)]
    return s, ("; ".join(failed[:4]) if failed else d) + (f" [{len(left)} step(s) skipped, see log]" if left else "")


def pdfs(c: Ctx) -> tuple[str, str]:
    rc, t = c.sh("md-to-pdf", "python3 tools/docs/md_to_pdf.py --check", c.fw)
    return ok(rc, t)


def docs_rot(c: Ctx, repo: str, rel: str) -> tuple[str, str]:
    if repo == "drishti-banking" and not list(c.fw.glob("modules/banking*.dmod")) and not os.environ.get("DRISHTI_ITLAKE_MODULES"):
        return "SKIP", "needs a Banking package in drishti/modules (run with --build-apps, or set DRISHTI_ITLAKE_MODULES): a gap, not a pass"
    rc, t = c.sh(f"docs-rot-{repo}", f"python3 -m pytest -q -rs -p no:cacheprovider {rel}", c.src / repo, 900)
    return ("PASS", tail(t, 1)) if rc in (0, 5) else ("FAIL", fail_lines(t))


def fail_lines(t: str) -> str:
    """The reasons of a failed pytest run: its `E ` lines and FAILED summary lines (not the warnings)."""
    ls = [l.strip() for l in t.splitlines() if l.startswith(("E  ", "FAILED ", "ERROR "))]
    return " | ".join(ls[:3]) or tail(t, 3)


_MVN_LOCKS: dict[str, threading.Lock] = {}


def mvn_lock(repo_dir: Path) -> threading.Lock:
    """One Maven run at a time in one checkout: two runs over the same modules rewrite target/ (classes, the test JVMs' tmp folder) under each other and fail at random."""
    return _MVN_LOCKS.setdefault(str(Path(repo_dir).resolve()), threading.Lock())


def api_javadoc(c: Ctx) -> tuple[str, str]:
    """api_docs.py check-java: needs the Javadoc of `-P api-docs`; built here for the modules api_docs.yaml names."""
    import yaml  # the test interpreter has it; this script itself is stdlib, so import lazily
    mods = [m["module"] for m in yaml.safe_load((c.fw / "tools" / "api_docs.yaml").read_text())["java"]]
    fw_mods = [m for m in mods if not (c.src / "drishti-api" / "java" / m).is_dir()]
    api_mods = [m for m in mods if (c.src / "drishti-api" / "java" / m).is_dir()]
    steps = []
    if fw_mods:
        steps.append((c.fw, ["./mvnw", "-B", "-o", "-q", "-P", "api-docs", "-DskipTests", "-pl", ",".join(":" + m for m in fw_mods), "-am", "process-classes"]))
    if api_mods:
        steps.append((c.src / "drishti-api" / "java", ["./mvnw", "-B", "-o", "-q", "-P", "api-docs", "-DskipTests", "-pl", ",".join(api_mods), "process-classes"]))
    for i, (cwd, cmd) in enumerate(steps):
        with mvn_lock(cwd):
            rc, t = c.sh(f"api-javadoc-build-{i}", cmd, cwd, 1500, heavy=True)
        if rc:
            return "FAIL", "javadoc build: " + tail(t, 3)
    rc, t = c.sh("api-docs-check-java", "python3 tools/api_docs.py check-java", c.fw)
    return ok(rc, t)


# ------------------------------------------------------------------------------------------------------------------------ 3 -dev grep
DEVPAT = re.compile(r"-dev(\.[0-9a-f]+)?\b|-SNAPSHOT")
DEVFILES = re.compile(r"(^|/)(pom\.xml|maven\.config|[^/]*\.pin|VENDOR\.md|VERSIONS\.json|drishti-elements\.json|pins\.yaml|platform\.yaml|requirements[^/]*\.txt|pyproject\.toml)$")
DEVSKIP = re.compile(r"(^|/)(node_modules|target|CHANGELOG[^/]*|RELEASE_NOTES[^/]*)(/|$)|(^|/)vendor/drishti-elements/[^/]+/(?!drishti-elements\.json$)|/docs/plans/")


def dev_grep(c: Ctx) -> tuple[str, str]:
    hits = []
    for r in REPOS:
        p = c.src / r
        if not (p / ".git").exists():
            continue
        files = subprocess.run(["git", "-C", str(p), "ls-files"], capture_output=True, text=True).stdout.splitlines()
        for f in files:
            if DEVFILES.search(f) and not DEVSKIP.search(f):
                try:
                    for n, line in enumerate((p / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                        if DEVPAT.search(line) and not line.lstrip().startswith(("#", "<!--")):
                            hits.append(f"{r}/{f}:{n}: {line.strip()[:110]}")
                except OSError:
                    pass
    (c.logs / "dev-grep.log").write_text("\n".join(hits) + "\n")
    if not hits:
        return "PASS", ""
    return ("FAIL" if c.release else "PASS"), f"{len(hits)} hit(s) ({'release: not allowed' if c.release else 'listed only, no --release'}); first: {hits[0]}"


# ------------------------------------------------------------------------------------------------------------------------ 4 Sutra vs Rachana level
def rachana_levels(c: Ctx) -> list[str]:
    """Grammar.LEVELS as it lists them (drill/doors.py grammar_levels: every entry resolved, or no levels at all)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import doors
    lv, bad = doors.grammar_levels(c.src / "drishti-rachana")
    return [] if bad else sorted(set(lv), key=lambda s: tuple(map(int, s.split("."))))


def sutra_vs_rachana(c: Ctx) -> tuple[str, str]:
    lv = rachana_levels(c)
    if not lv:
        return "FAIL", "could not read the Rachana language levels (Grammar.LEVELS)"
    top = tuple(map(int, lv[-1].split(".")))
    sys.path.insert(0, str(c.index / "guards"))
    import guard_lib as gl
    import sutra_levels as sl
    repos = gl.RepoSet(c.src, {"drishti-engines": str(c.src / "drishti-platform-engines")})
    bad = []
    try:
        for name, tree in repos.present().items():
            for path, (level, _t) in sl.documents(tree).items():
                v = tuple(map(int, level.split(".")))
                if v[0] == 1 and v > top:      # `rachana: 3` in a BI model is another key
                    bad.append(f"{name}/{path} declares {level}")
    finally:
        repos.close()
    return ("PASS", f"Rachana accepts up to {lv[-1]}") if not bad else ("FAIL", f"{len(bad)} Sutra(s) above Rachana {lv[-1]}: {bad[0]}")


def index_lib():
    """The index repository's platform_lib (this kit lies in it)."""
    index = str(Path(__file__).resolve().parent.parent)
    if index not in sys.path:
        sys.path.insert(0, index)
    import platform_lib
    return platform_lib


def wheel_pins(c: Ctx) -> tuple[str, str]:
    """Each wheel pin of the framework names its product's version (and, at a release, its tag)."""
    probs = []
    for product, (file, _) in index_lib().PINNED_WHEELS.items():
        repo, f = "drishti-" + product, c.fw / "lib" / file
        if not f.is_file():
            probs.append(f"lib/{file} is missing")
            continue
        pin = dict(l.split("=", 1) for l in f.read_text().splitlines() if "=" in l and not l.startswith("#"))
        ver = re.search(r"<version>([^<$]+)</version>", (c.src / repo / "java" / "pom.xml").read_text()).group(1)
        if pin.get("version") != ver:
            probs.append(f"{file}: version {pin.get('version')} != {repo} {ver}")
        head = c.heads.get(repo, "")
        if c.release and pin.get("ref", "") != "v" + str(pin.get("version", "")):
            probs.append(f"{file}: ref {pin.get('ref', '')[:10]} is not the release tag v{pin.get('version', '')}")
        if not c.release and head and pin.get("ref", "")[:7] != head[:7]:
            probs.append(f"note: {file}: ref {pin.get('ref', '')[:10]} is not {repo} HEAD {head[:10]}")
    hard = [p for p in probs if not p.startswith("note")]
    return ("FAIL", "; ".join(probs)) if hard else ("PASS", "; ".join(probs))


# ------------------------------------------------------------------------------------------------------------------------ 5 Elements packs
def elements_trees(c: Ctx) -> tuple[str, str]:
    rc, t = c.sh("pack-sha-print", [c.py, str(c.index / "guards" / "pack_sha.py"), "--parent", str(c.src), "--print"], c.index)
    rows = re.findall(r"^elements (\S+) (\S+) files=(\d+) tree_sha256=(\S+)", t, re.M)
    want = {"drishti", "drishti-rachana", "drishti-rupaka", "drishti-genui-sample"}
    have = {r[0] for r in rows}
    probs = [f"vendor tree missing in {m}" for m in sorted(want - have)]
    labels = {Path(r[1]).name for r in rows}
    if len(labels) > 1:
        probs.append("pack labels differ: " + ", ".join(f"{r[0]}={Path(r[1]).name}" for r in rows))
    if c.release and any(re.search(r"-dev|SNAPSHOT", l) for l in labels):
        probs.append("dev label in a release")
    return ("FAIL", "; ".join(probs)) if probs else ("PASS", f"{len(rows)} trees, label {sorted(labels)[0]}")


def genui_lockstep(c: Ctx) -> tuple[str, str]:
    rc, t = c.sh("genui-lockstep", "python3 -m pytest -q -rs -p no:cacheprovider tests/test_latest_level.py tests/test_guard.py", c.src / "drishti-genui-sample", 600)
    return ("PASS", tail(t, 1)) if rc in (0, 5) else ("FAIL", fail_lines(t))


# ------------------------------------------------------------------------------------------------------------------------ Maven
def find_module(c: Ctx, repo_dir: Path, cls: str) -> Path | None:
    for p in repo_dir.rglob(cls + ".java"):
        if "src/test/java" in p.as_posix() and "node_modules" not in p.parts:
            return p
    return None


def module_of(repo_dir: Path, test_file: Path) -> str:
    return str(test_file.relative_to(repo_dir)).split("/src/test/java")[0]


def surefire(repo_dir: Path, module: str, cls: str) -> tuple[str, str]:
    xs = list((repo_dir / module / "target" / "surefire-reports").glob(f"TEST-*.{cls}.xml"))
    if not xs:
        return "FAIL", "no report: the test did not run"
    r = ET.parse(xs[0]).getroot()
    n, f, e, s = (int(r.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
    if f or e:
        return "FAIL", f"{f} failure(s), {e} error(s) of {n}"
    if n == 0 or n == s:
        return "FAIL", f"{n} tests, {s} skipped"
    return "PASS", f"{n} tests"


def mvn_tests(c: Ctx, group: str, label: str, repo_dir: Path, classes: list[str]) -> None:
    """One Maven run (one heavy slot) for classes of one repository; one row per class from the surefire reports."""
    mods: dict[str, str] = {}
    for cl in classes:
        f = find_module(c, repo_dir, cl)
        if f is None:
            c.add(group, f"{label}: {cl}", "FAIL", 0, "test class not found in the checkout (renamed or moved: update drill_ready.py)")
        else:
            mods[cl] = module_of(repo_dir, f)
    if not mods:
        return
    for m in set(mods.values()):
        for old in (repo_dir / m / "target" / "surefire-reports").glob("TEST-*.xml"):
            old.unlink()
    t0 = time.time()
    mvnw = "./mvnw" if (repo_dir / "mvnw").is_file() else "../mvnw"
    # testing/drishti-modules-it runs its tests in the integration-test phase (its pom: they need the packaged modules and the exec jar): `test` runs none of them
    goal = "verify" if any(m.endswith("drishti-modules-it") for m in mods.values()) else "test"
    cmd = [mvnw, "-B", "-o", "-q", "-pl", ",".join(sorted(set(mods.values()))), "-am", f"-Dtest={','.join(mods)}", "-Dsurefire.failIfNoSpecifiedTests=false",
           "-Dspotless.check.skip=true", goal]
    with mvn_lock(repo_dir):
        rc, t = c.sh(f"mvn-{label}", cmd, repo_dir, 1800, heavy=True)
    for cl, m in mods.items():
        s, d = surefire(repo_dir, m, cl)
        if s == "FAIL" and rc and "no report" in d:
            d += "; mvn: " + tail(t, 2)
        c.add(group, f"{label}: {cl}", s, (time.time() - t0) / len(mods), d)


def api_surface(c: Ctx) -> None:
    for r in ("drishti-api", "drishti-lake", "drishti-tools", "drishti-rachana"):
        rd = c.src / r / "java"
        if not rd.is_dir():
            c.add("6", f"{r}: ApiSurfaceTest", "FAIL", 0, "no java/ folder")
            continue
        mods = {}
        for p in rd.rglob("ApiSurfaceTest.java"):
            if "src/test/java" in p.as_posix():
                mods[module_of(rd, p)] = p
        if not mods:
            c.add("6", f"{r}: ApiSurfaceTest", "FAIL", 0, "test not found")
            continue
        for m in mods:
            for old in (rd / m / "target" / "surefire-reports").glob("TEST-*.xml"):
                old.unlink()
        t0 = time.time()
        rc, t = c.sh(f"mvn-apisurface-{r}", ["./mvnw", "-B", "-o", "-q", "-pl", ",".join(mods), "-Dtest=ApiSurfaceTest", "-Dsurefire.failIfNoSpecifiedTests=false",
                                             "-Dspotless.check.skip=true", "test"], rd, 1200, heavy=True)
        for m in mods:
            xs = list((rd / m / "target" / "surefire-reports").glob("TEST-*ApiSurfaceTest.xml"))
            if not xs:
                c.add("6", f"{r}/{m}: ApiSurfaceTest", "FAIL", time.time() - t0, "no report; " + tail(t, 2))
            else:
                root = ET.parse(xs[0]).getroot()
                bad = int(root.get("failures", 0)) + int(root.get("errors", 0))
                c.add("6", f"{r}/{m}: ApiSurfaceTest", "FAIL" if bad else "PASS", time.time() - t0, f"{bad} failing" if bad else f"{root.get('tests')} tests")


# ------------------------------------------------------------------------------------------------------------------------ 7 artefacts
def dmods(c: Ctx) -> tuple[str, str]:
    found = []
    for r in REPOS:
        for p in (c.src / r).rglob("*.dmod"):
            if any(x in p.parts for x in ("node_modules", "dmod-verify", "modules-home")):
                continue
            found.append(p)
    if not found:
        return "SKIP", "no .dmod built (build the apps with --build-apps)"
    pinned = ""
    m = re.search(r"<revision>([^<]+)</revision>|<version>([^<$]+)</version>", (c.src / "drishti-rachana" / "java" / "pom.xml").read_text())
    pinned = (m.group(1) or m.group(2)) if m else ""
    bad = []
    for p in found:
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            brief = [n for n in names if re.search(r"(^|/)rachana-brief-[^/]*\.jar$", n)]
            needs = p.name.startswith("rupaka-") or any("rachana-brief" in z.read(n).decode("utf-8", "replace") for n in names if n == "module.yaml")
        if needs and not brief:
            bad.append(f"{p.relative_to(c.src)}: no lib/rachana-brief-*.jar")
        elif brief and pinned and pinned not in brief[0]:
            bad.append(f"{p.relative_to(c.src)}: {brief[0]} but Rachana is {pinned}")
    jar = c.src / "drishti" / "lib" / "drishti-server-exec.jar"
    if jar.is_file():
        if str(c.index) not in sys.path:
            sys.path.insert(0, str(c.index))
        import check_packages                          # a package of another jar (also of the same commit) is refused by the server
        bad += check_packages.foreign(jar, found)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import doors                                       # a .dmod carries the stamp of the jar it was packed against: packed after the jar that stays
    _, old = doors.stale_dmods(c.src)
    bad += [f"{p.relative_to(c.src)}: packed before the server jar" for p in old]
    return ("FAIL", "; ".join(bad[:3])) if bad else ("PASS", f"{len(found)} .dmod checked")


def sdk_absent(c: Ctx) -> tuple[str, str]:
    bad = [str(p.relative_to(c.src)) for r in REPOS for p in [c.src / r / "sdk"] if p.exists()]
    return ("FAIL", "generated sdk/ present: " + ", ".join(bad) + " (test_no_relative_paths scans it; remove it)") if bad else ("PASS", "")


def git_clean(c: Ctx, before: dict) -> tuple[str, str]:
    after = dirty(c)
    if not after:
        return "PASS", ""
    return "FAIL", "; ".join(f"{r}: {len(v.splitlines())} path(s) e.g. {v.splitlines()[0].strip()}" for r, v in after.items())


# ------------------------------------------------------------------------------------------------------------------------ build
def app_steps(c: Ctx) -> list[tuple[str, Path, str]]:
    """The --build-apps steps, in order: sdk, risk, rupaka (its build installs its jar into --m2, where Banking resolves it), banking."""
    return [("sdk", c.fw, "python3 tools/drishti.py build sdk --framework"),
            ("risk", c.src / "drishti-risk" / "java", f"./mvnw -B -o install -DskipTests -Dmaven.repo.local={c.m2}"),
            ("rupaka", c.src / "drishti-rupaka", "python3 tools/app.py build && python3 tools/app.py pack"),
            ("banking", c.src / "drishti-banking", "python3 tools/app.py build && python3 tools/app.py pack")]


def build(c: Ctx) -> bool:
    a = c.a
    jar = c.jar()
    if a.skip_build:
        c.add("B", "build (--skip-build)", "PASS" if jar else "FAIL", 0, "using " + (jar.name if jar else "no server jar in drishti/lib"))
        return bool(jar)
    t0 = time.time()
    c.m2.mkdir(parents=True, exist_ok=True)
    seed = Path(a.m2_seed).expanduser() if a.m2_seed else SCRATCH / "i11-batch" / "current" / "m2"
    if seed.is_dir() and not any(c.m2.iterdir()):
        subprocess.run(["rsync", "-a", "--chmod=Du+w,Fu+w", "--exclude", "/com/ash/drishtiplatform/framework/", f"{seed.resolve()}/", f"{c.m2}/"], check=True)
    try:                                # both pinned wheels, built from the checkouts and checked against their pins
        pl = index_lib()
        pl.build_pinned_wheels(pl.load(c.index / "platform.yaml"), {"drishti": "HEAD"}, c.src, c.fw / "lib" / "wheels")
    except Exception as e:
        c.add("B", "pinned wheels", "FAIL", time.time() - t0, str(e)[:200])
    ws = sorted((c.fw / "lib" / "wheels").glob("drishti_lake-*.whl"))
    if ws:
        c.env["DRISHTI_LAKE_WHEEL"] = str(ws[-1])
        c.env["PYTHONPATH"] = os.pathsep.join([str(ws[-1]), c.env["PYTHONPATH"]])
    t1 = time.time()
    rc, t = c.sh("build-chain", f"python3 {shlex.quote(str(c.index / 'build_all.py'))} --develop --parent {shlex.quote(str(c.src))} --skip-tests", c.src, 3600, heavy=True)
    jar = c.jar()
    s = "PASS" if rc == 0 and jar else "FAIL"
    c.add("B", "chain build (build_all.py --develop --skip-tests)", s, time.time() - t1, "" if s == "PASS" else tail(t, 4) if rc else "build made no server jar in drishti/lib")
    if s == "PASS":                    # a seed jar that this build did not rebuild, in a group it did, at a version it made, masks the checkout's (item 8)
        sys.path.insert(0, str(c.index))
        try:
            import quick_batch
            stale = quick_batch.stale_seed(c.m2, t1)
            c.add("B", "Maven seed holds no stale same-version jar", "FAIL" if stale else "PASS", 0, f"{len(stale)} stale, e.g. {stale[0]}" if stale else "")
        except Exception as e:
            c.add("B", "Maven seed stale check", "FAIL", 0, str(e)[:200])
    return s == "PASS"


def build_apps(c: Ctx) -> None:
    """--build-apps: the SDK and the applications, packed AFTER every Maven run of the framework (a run with -am that reaches the server module
    writes the jar in drishti/lib again, and a .dmod must carry the stamp of the jar that stays)."""
    for n, cwd, line in app_steps(c):
        t2 = time.time()
        rc2, tt = c.sh("build-app-" + n, line, cwd, 1800, env={**c.env, "DRISHTI_RUPAKA_HOME": str(c.src / "drishti-rupaka")}, heavy=True)
        c.add("B", f"build {n}", "PASS" if rc2 == 0 else "FAIL", time.time() - t2, "" if rc2 == 0 else tail(tt, 3))
    c.check("2", "test_docs_rot (banking)", docs_rot, c, "drishti-banking", "tests/console/test_docs_rot.py")
    if c.a.drill_release:
        preflight_rows(c, built=True)


# ------------------------------------------------------------------------------------------------------------------------ main
def jar_of(self: Ctx):
    js = sorted((self.fw / "lib").glob("drishti-server-*-exec.jar"))
    return js[-1] if js else None


Ctx.jar = jar_of


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", required=True, help="folder holding one checkout per repository (layout of i11-batch/B<nn>/src)")
    ap.add_argument("--out", required=True, help="log folder (created)")
    ap.add_argument("--release", action="store_true", help="strict: no -dev/SNAPSHOT label, pins checked as a release")
    ap.add_argument("--drill-release", default="", help="the release the drill names its folders after (i12): judges the environment its legs get (DRILL_SITE_ENV, drill.env) first, one row each, and stops before any build when one fails. Required with --release")
    ap.add_argument("--m2", default=str(SCRATCH / "drill-ready-m2"), help="Maven repository of the run (never ~/.m2)")
    ap.add_argument("--m2-seed", help="read-only Maven repository copied into an empty --m2 (default: i11-batch/current/m2 when it exists)")
    ap.add_argument("--python", default=os.environ.get("DRISHTI_PYTHON", ""), help="the test interpreter (default DRISHTI_PYTHON)")
    ap.add_argument("--skip-build", action="store_true", help="use the server jar already in drishti/lib and the m2 as it is")
    ap.add_argument("--build-apps", action="store_true", help="also build sdk + Rupaka + Banking .dmod (+5 min) so rachana-brief is checked in them; installs rupaka into --m2; keeps the sdk/ it made (no sdk-absent check then)")
    ap.add_argument("--no-heavy", action="store_true", help="call Maven directly (only when the caller already holds a heavy.sh slot)")
    ap.add_argument("--no-maven", action="store_true", help="static subset only (about 3 min): no build, no JUnit; those rows are SKIP. Needs a server jar in drishti/lib (--skip-build semantics)")
    ap.add_argument("--only-api-javadoc", action="store_true", help="run only the Javadoc build + api_docs.py check-java (the framework leg on --resume, where the gate that makes the Javadoc is skipped)")
    ap.add_argument("--skip-api-javadoc", action="store_true", help="skip the Javadoc build + api_docs.py check-java")
    a = ap.parse_args()
    if a.build_apps and (a.skip_build or a.no_maven):
        print("drill_ready: --build-apps packs the applications after a build of the framework; with --skip-build or --no-maven their .dmod would carry the stamp "
              "of a jar that is not the one that stays: build (drop --skip-build) or leave --build-apps out", file=sys.stderr)
        return 2
    if not a.python:
        print("drill_ready: set DRISHTI_PYTHON or --python", file=sys.stderr)
        return 2
    if a.release and not a.drill_release and not a.only_api_javadoc:
        print("drill_ready: --release needs --drill-release <name> (and DRILL_SITE_ENV): the drill's own environment is checked first", file=sys.stderr)
        return 2
    c = Ctx(a)
    c.logs.mkdir(parents=True, exist_ok=True)
    began = time.time()
    if a.only_api_javadoc:
        c.check("1", "API reference: Javadoc build + api_docs.py check-java", api_javadoc, c)
        return finish(c, began)
    print(f"drill_ready {time.strftime('%Y-%m-%d %H:%M:%S')} src={c.src} out={c.out} mode={'RELEASE' if a.release else 'develop'}")
    probs = doctor(c)
    if probs:
        for p in probs:
            c.add("0", "preconditions", "FAIL", 0, p)
        return finish(c, began)
    print("heads: " + " ".join(f"{k.replace('drishti-', '')}={v}" for k, v in c.heads.items()))
    before = dirty(c)
    c.check("0", "disk: free space and scratch size", disk_row, c)
    c.check("0", "docker usable and disk for the stores leg's lakes", docker_row, c)
    if a.drill_release and not preflight_rows(c):
        print("drill_ready: STOP: the drill could not run with this environment; nothing was built")
        return finish(c, began)
    c.add("0", "worktrees clean at start", "FAIL" if before else "PASS", 0, "; ".join(f"{r}: {v.splitlines()[0].strip()}" for r, v in before.items()))

    # static phase: nothing here needs a build
    with cf.ThreadPoolExecutor(4) as ex:
        fs = [ex.submit(c.check, "3", "pins guard" + (" --release" if a.release else ""), guard_row, c, "pins"),
              ex.submit(c.check, "4", "guard sutra-levels (RCH-2008 levels)", guard_row, c, "sutra-levels"),
              ex.submit(c.check, "5", "guard vendor-refs", guard_row, c, "vendor-refs"),
              ex.submit(c.check, "5", "guard pack-sha (pack sha256 per consumer)", guard_row, c, "pack-sha"),
              ex.submit(c.check, "7", "guard generator-registry", guard_row, c, "generator-registry"),
              ex.submit(c.check, "7", "guard leg-commands", guard_row, c, "leg-commands"),
              ex.submit(c.check, "7", "guard parse", guard_row, c, "parse"),
              ex.submit(c.check, "3", "-dev/SNAPSHOT grep (poms, pins, VENDOR, VERSIONS)", dev_grep, c),
              ex.submit(c.check, "4", "Sutra levels <= Rachana's accepted level", sutra_vs_rachana, c),
              ex.submit(c.check, "4", "the wheel pins = the versions of Lake and the Drishti API", wheel_pins, c),
              ex.submit(c.check, "5", "Elements vendor tree + label in 4 consumers", elements_trees, c),
              ex.submit(c.check, "5", "GenUI sample lockstep tests", genui_lockstep, c),
              ex.submit(c.check, "1", "PDFs current (md_to_pdf --check)", pdfs, c),
              ex.submit(c.check, "2", "test_docs_rot (framework)", docs_rot, c, "drishti", "drishti-console/tests/test_docs_rot.py")]
        if not a.build_apps:             # with --build-apps it runs once the Banking package is made (build_apps)
            fs.append(ex.submit(c.check, "2", "test_docs_rot (banking)", docs_rot, c, "drishti-banking", "tests/console/test_docs_rot.py"))
        for f in fs:
            f.result()

    if a.no_maven:
        a.skip_build, a.skip_api_javadoc = True, True
    built = build(c)
    if not built:
        c.add("B", "jar-dependent checks", "FAIL", 0, "not run: no server jar")
    else:
        c.env["DRISHTI_BATCH_JAR"] = str(c.jar())
        c.env["DRISHTI_FRAMEWORK_VERSION"] = re.sub(r"^drishti-server-|-exec\.jar$", "", c.jar().name)
        fw = c.src / "drishti"
        with cf.ThreadPoolExecutor(3) as ex:
            fs = [ex.submit(generate_check, c), ex.submit(gate_static, c)]
            for r in ("drishti", "drishti-banking", "drishti-rupaka", "drishti-rachana", "drishti-elements", "drishti-platform"):
                fs.append(ex.submit(c.check, "1", f"quick.py commit tier (generators + guards): {r}", quick_commit, c, r))
            if a.no_maven:
                c.add("6", "framework guard + spring boot + ApiSurface tests (Maven)", "SKIP", 0, "--no-maven: not run, a gap in this run")
            if not a.skip_api_javadoc:
                fs.append(ex.submit(c.check, "1", "API reference: Javadoc build + api_docs.py check-java", api_javadoc, c))
            if not a.no_maven:
                fs.append(ex.submit(mvn_tests, c, "6", "framework guard", fw, [t for t in GUARD_TESTS]))
                fs.append(ex.submit(mvn_tests, c, "6", "spring context boot", fw, BOOT_TESTS))
                fs.append(ex.submit(mvn_tests, c, "6", "lake guard", c.src / "drishti-lake" / "java", ["LakePathsGuardTest"]))
                fs.append(ex.submit(api_surface, c))
            for f in fs:
                f.result()
        if not a.no_maven:
            mvn_tests(c, "6", "framework modules-it", fw, MODULES_IT_TESTS)
        if a.build_apps and not a.skip_build:
            build_apps(c)
    c.check("7", ".dmod carries lib/rachana-brief (if built)", dmods, c)
    if not a.build_apps:             # --build-apps leaves the framework's sdk/ in place on purpose (the next steps of the batch build against it)
        c.check("7", "no generated sdk/ in a worktree", sdk_absent, c)
    c.check("7", "git status --porcelain clean after the run", git_clean, c, before)
    return finish(c, began)


def finish(c: Ctx, began: float) -> int:
    secs = time.time() - began
    names = {"0": "pre", "1": "1 generated docs", "2": "2 docs rot", "3": "3 -dev/SNAPSHOT", "4": "4 levels + lake pin", "5": "5 Elements packs", "6": "6 boot + guard tests", "7": "7 artefacts", "B": "build"}
    lines = [f"{'STATUS':6} {'GROUP':20} CHECK"]
    for r in sorted(c.rows, key=lambda r: r["group"]):
        lines.append(f"{r['status']:6} {names.get(r['group'], r['group']):20} {r['check']}" + (f"  -- {r['detail'].splitlines()[0][:150]}" if r["detail"] and r["status"] != "PASS" else ""))
    n = {s: sum(1 for r in c.rows if r["status"] == s) for s in ("PASS", "FAIL", "SKIP")}
    lines.append(f"drill_ready: {n['PASS']} PASS, {n['FAIL']} FAIL, {n['SKIP']} SKIP in {secs:.0f}s ({secs / 60:.1f} min){' [over the 15 min target]' if secs > 900 else ''}; logs {c.logs}")
    text = "\n".join(lines)
    print("\n" + text)
    (c.out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    (c.out / "results.json").write_text(json.dumps({"heads": c.heads, "release": c.release, "seconds": round(secs), "rows": c.rows}, indent=1), encoding="utf-8")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
