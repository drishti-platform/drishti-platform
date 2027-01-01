# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""gate0's release rows that look at the release as a whole: module numbers, fetched refs, the test environment's extra inputs, the Maven folders of the
legs, fail-at-end, the documentation checks and repositories without a main branch. Each function takes gate0's context (root, env, environ, heads,
release, unjudged) and returns rows (name, ok, detail). Reads only: nothing is built, fetched, started or stopped; `events-main` asks origin for its
branch list (git ls-remote) only for a clone that has no main of origin."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX = HERE.parent
NO_JAR = "and there is none"                 # drishti's words for a missing server jar (tools/resolved.py): the jar gate judges what needs it
#: drishti's words (tools/launch/modulesbuild.py) for module packages older than their folders: the framework leg packs them again, so the jar gate judges
STALE_MODULES = "the modules are not current"
#: the cap of hands-on tutorials (drishti-console/tests/test_docs_gates.py CAPS): raised only with the owner's word, and this number with it
TUTORIAL_CAP = 24
#: the fetch of a clone older than this is stale (hours; DRILL_REFS_MAX_AGE_H)
REFS_MAX_AGE_H = 12
#: the kit's files that call Maven, and the framework's own drill script (in the drill root's drishti checkout)
FAE_FILES = ("drill/legs/*.sh", "drill/chain.sh", "drill/side.sh", "drill/parallel.sh", "drill/upgrade_proof.sh", "drill/wave0.py", "drill/rolling.py")
MAVEN = re.compile(r"""(?:^|[\s"'(;&|])(?:\.{0,2}/?mvnw|mvn)(?=[\s"',)]|$)|fw\.py["',\s]+mvn\b""")
FAE = re.compile(r"(?<![\w-])(?:-fae|--fail-at-end)(?![\w-])|\$\{?DRILL_MVN_ARGS")
#: the per-leg Maven folders: each its own, fresh for a new key (its leg's `# state:`, or `# makes:` with a remove before the copy)
LEG_M2 = ("DRILL_APP1_M2", "DRILL_APP2_M2", "DRILL_RUPAKA_M2")


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None, timeout: int = 300) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} s"
    except OSError as e:
        return 127, str(e)
    return r.returncode, (r.stdout + r.stderr).strip()


def git(repo: Path, *a: str) -> str | None:
    rc, out = run(["git", "-C", str(repo), *a], timeout=60)
    return out if rc == 0 else None


def tail(text: str, n: int = 3) -> str:
    return " | ".join(x.strip() for x in text.splitlines()[-n:] if x.strip())[:500]


def env_of(c) -> dict:
    return {**(getattr(c, "environ", None) or os.environ), **(getattr(c, "env", None) or {})}


def unjudged(c, what: str) -> None:
    if isinstance(getattr(c, "unjudged", None), list):
        c.unjudged.append(what)


# ------------------------------------------------------------------------------------------------ module-versions
def version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.-]", v.strip().strip("\"'")))


def module_version(repo: Path, ref: str, mid: str) -> str:
    text = git(repo, "show", f"{ref}:modules/{mid}/module.yaml") or ""
    m = re.search(r"(?m)^version:\s*[\"']?([^\"'\s#]+)", text)
    return m.group(1) if m else ""


def last_release(cfg: dict, key: str = "modules") -> str:
    """The newest released row's ref for a repository key (platform.yaml: the first row with status released)."""
    return next((str(r.get(key) or "") for r in cfg.get("releases", {}).values() if r.get("status") == "released" and r.get(key)), "")


def module_versions(c) -> list[tuple[str, bool, str]]:
    """Every catalogue module (drishti-modules modules/<id>) whose files differ from the last release tag carries a number above the tagged one, in its
    module.yaml and its pom.xml alike; a module the tag lacks is new. The rule of the cut: two packages never share a number."""
    name, mods = "module numbers", c.root / "drishti-modules"
    if not (mods / "catalogue.yaml").is_file():
        return [(name, False, f"no drishti-modules clone in {c.root}")]
    sys.path.insert(0, str(INDEX))
    import platform_lib as pl
    tag = last_release(pl.load(INDEX / "platform.yaml"))
    if not tag or git(mods, "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}") is None:
        return [(name, False, f"the last release tag of drishti-modules ({tag or 'none in platform.yaml'}) is not in the clone: fetch its tags")]
    bad, moved, new = [], [], []
    for d in sorted(p for p in (mods / "modules").iterdir() if (p / "module.yaml").is_file()):
        mid = d.name
        now, then = git(mods, "rev-parse", f"HEAD:modules/{mid}"), git(mods, "rev-parse", "-q", "--verify", f"{tag}:modules/{mid}")
        v = module_version(mods, "HEAD", mid)
        pom = (d / "pom.xml").read_text(encoding="utf-8") if (d / "pom.xml").is_file() else ""
        pv = re.search(r"<artifactId>[^<]+-module</artifactId>\s*<version>([^<]+)</version>", pom)
        if pv and pv.group(1).strip() != v:
            bad.append(f"{mid}: module.yaml says {v}, pom.xml {pv.group(1).strip()}")
        if then is None:
            new.append(f"{mid} {v}")
            continue
        if now == then:
            continue
        old = module_version(mods, tag, mid)
        if not v or version_key(v) <= version_key(old):
            bad.append(f"{mid} changed since {tag} but is still {v or 'unnumbered'} (tagged {old})")
        else:
            moved.append(f"{mid} {old}->{v}")
    detail = (f"{len(moved)} changed module(s) renumbered since {tag}" + (f", {len(new)} new" if new else "") if not bad else
              f"{len(bad)}: {'; '.join(bad[:6])}{' ...' if len(bad) > 6 else ''} (a patch number for each, in one commit)")
    return [(name, not bad, detail)]


# ------------------------------------------------------------------------------------------------ refs
def cut_rows(c) -> tuple[Path, list[list[str]]]:
    f = Path(getattr(c, "heads", None) or env_of(c).get("DRILL_CUT_SHAS") or "/nonexistent")
    rows = [x.split() for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")] if f.is_file() else []
    return f, rows


def refs(c) -> list[tuple[str, bool, str]]:
    """Every clone of the list was fetched lately and the fetch landed: FETCH_HEAD is there, younger than DRILL_REFS_MAX_AGE_H hours, names the listed
    branch at the commit origin/<branch> now holds, and that commit is the listed one. A fetch that failed half way (a merge then reads a stale ref)
    leaves one of them behind."""
    name = "fetched refs"
    f, rows = cut_rows(c)
    if not rows:
        return [(name, False, f"no cut list ({f}): give --heads or DRILL_CUT_SHAS (lines: folder repository branch commit)")]
    hours = float(env_of(c).get("DRILL_REFS_MAX_AGE_H") or REFS_MAX_AGE_H)
    bad = []
    for row in rows:
        if len(row) < 4:
            bad.append(f"not a row: {' '.join(row)[:60]}")
            continue
        folder, branch, want = row[0], row[2], row[3]
        repo = c.root / folder
        fh = git(repo, "rev-parse", "--path-format=absolute", "--git-path", "FETCH_HEAD") if repo.is_dir() else None
        if not fh or not Path(fh).is_file():
            bad.append(f"{folder}: never fetched (no FETCH_HEAD)")
            continue
        age = (time.time() - Path(fh).stat().st_mtime) / 3600
        if age > hours:
            bad.append(f"{folder}: the last fetch is {age:.0f} h old (over {hours:g} h): fetch again")
            continue
        theirs = git(repo, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{branch}^{{commit}}")
        fetched = [x.split()[0] for x in Path(fh).read_text(encoding="utf-8", errors="replace").splitlines()
                   if re.search(rf"\tbranch '{re.escape(branch)}' of ", x)]
        if not fetched:
            bad.append(f"{folder}: the last fetch did not fetch {branch} (a failed or partial fetch)")
        elif theirs is None or fetched[0] != theirs:
            bad.append(f"{folder}: the last fetch printed {fetched[0][:10]} for {branch}, origin/{branch} is {(theirs or 'missing')[:10]}")
        elif not theirs.startswith(want):
            bad.append(f"{folder}: origin/{branch} is {theirs[:10]}, the list says {want[:10]} (stale list or a moved head)")
    return [(name, not bad, f"{len(rows)} clone(s) fetched within {hours:g} h, at the listed commits" if not bad else "; ".join(bad[:8]))]


# ------------------------------------------------------------------------------------------------ env+
def server_holds(jar_dir: Path) -> list[str]:
    """The processes whose command line names a server jar of the folder (a running server holds it while `build modules` replaces it)."""
    out, want = [], str(jar_dir.resolve()) + "/drishti-server"
    for p in Path("/proc").glob("[0-9]*"):
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if want in cmd:
            out.append(p.name)
    return out


def sdk_readme_always(src: str) -> bool:
    """Whether the SDK builder writes sdk/README.md on every build: a README write at the same depth as the write of sdk/settings.xml (which every
    build makes), not under a condition such as `if framework:` alone."""
    depth = lambda line: len(line) - len(line.lstrip())        # noqa: E731
    settings = [depth(x) for x in src.splitlines() if re.search(r'\(sdk / "settings\.xml"\)\.write_', x)]
    readme = [depth(x) for x in src.splitlines() if re.search(r'\(sdk / "README[^"]*"\)\.write_', x)]
    return bool(settings and readme) and min(readme) <= min(settings)


def env_more(c) -> list[tuple[str, bool, str]]:
    """The inputs of the drishti tests that the test environment row leaves to the legs, read before them: the platform engines outside the host folder
    (and built at the pom's version when they are not the drill's own clone, which the libs leg builds); an SDK folder of a home holds its README (Rupaka
    refuses one without) and the SDK builder writes it; no server runs on the drill root's jar."""
    env, rows = env_of(c), []
    fw = c.root / "drishti"
    host = Path(env.get("DRILL_PLATFORM_ROOT") or "/nonexistent").resolve()
    eng = Path(env.get("DRISHTI_ENGINES_HOME") or c.root / "drishti-engines")
    sys.path.insert(0, str(INDEX / "release"))
    import lane_env
    v = lane_env.pom_pin(fw, "drishti.engines.version")
    if eng.resolve().is_relative_to(host):
        rows.append(("engines home", False, f"{eng} is in the host folder {host}: name the drill's clone or a build of your own"))
    elif eng.resolve() in {(c.root / "drishti-engines").resolve(), (c.root / "drishti-platform-engines").resolve()}:
        rows.append(("engines home", True, f"{eng}: the drill's clone (the libs leg builds it at {v or 'the pom version'})"))
    else:
        absent = [p.name for p in lane_env.engine_jars(eng, v) if not p.is_file()] if v else ["(drishti's pom names no drishti.engines.version)"]
        rows.append(("engines home", not absent, f"{eng} built at {v}" if not absent else f"{eng} is not built at {v or 'the pom version'}: no {', '.join(absent)}"))
    builder = fw / "tools" / "launch" / "sdkbuild.py"
    writes = builder.is_file() and sdk_readme_always(builder.read_text(encoding="utf-8"))
    homes = [fw, *(Path(env[k]) for k in ("DRILL_FW_HOME_APP1", "DRILL_FW_HOME_APP2", "DRILL_FW_HOME_RUPAKA") if env.get(k))]
    lacking = [str(h / "sdk") for h in homes if (h / "sdk").is_dir() and not any((h / "sdk").glob("README*"))]
    ok = writes and not lacking
    rows.append(("SDK README", ok, "the SDK builder writes sdk/README and every built sdk/ holds one" if ok else
                 "; ".join([*([] if writes else [f"{builder.relative_to(c.root) if builder.is_file() else builder} writes sdk/README.md only for a --framework SDK; every build must (Rupaka refuses an SDK without it)"]),
                            *(f"{x} has no README" for x in lacking)])))
    held = server_holds(fw / "lib")
    rows.append(("no server on the drill's jar", not held, "none" if not held else f"process(es) {', '.join(held[:5])} run {fw / 'lib'}: stop them before build modules"))
    return rows


# ------------------------------------------------------------------------------------------------ m2
def leg_headers(var: str) -> list[tuple[str, str, str]]:
    """(leg, kind, script text) for every leg script whose `# makes:` or `# state:` names the variable."""
    out = []
    for f in sorted((HERE / "legs").glob("*.sh")):
        text = f.read_text(encoding="utf-8")
        for kind in ("makes", "state"):
            m = re.search(rf"(?m)^# {kind}:(.*)$", text)
            if m and var in m.group(1).split():
                out.append((f.stem, kind, text))
    return out


def m2(c) -> list[tuple[str, bool, str]]:
    """Each leg's Maven folder is its own (none shared, none the framework's, none under ~/.m2, no link) and starts fresh for a new key: a state folder
    of its leg (moved aside when the inputs move) or made by its leg after a remove. No kit Maven call names ~/.m2."""
    env, bad = env_of(c), []
    home_m2 = (Path(env.get("HOME") or Path.home()) / ".m2").resolve()
    fw = env.get("DRILL_FW_M2") or env.get("DRISHTI_LOCAL_MAVEN_REPO") or ""
    seen: dict[str, str] = {}
    for var in ("DRISHTI_LOCAL_MAVEN_REPO", *LEG_M2):
        val = env.get(var, "")
        if not val:
            bad.append(f"{var} is not set")
            continue
        p = Path(val)
        if p.is_symlink():
            bad.append(f"{var}: {p} is a link")
        if p.resolve().is_relative_to(home_m2):
            bad.append(f"{var}: {p} is under ~/.m2")
        if var in LEG_M2:
            r = str(p.resolve())
            if fw and r == str(Path(fw).resolve()):
                bad.append(f"{var} is the framework's Maven folder {fw}: a leg writes its own")
            if r in seen:
                bad.append(f"{var} and {seen[r]} share {p}")
            seen[r] = var
            heads = leg_headers(var)
            if not heads:
                bad.append(f"{var}: no leg names it in `# state:` or `# makes:` (it would be reused across keys)")
            for leg, kind, text in heads:
                if kind == "makes" and not re.search(rf'rm -rf "?\$\{{?{var}\}}?"?', text):
                    bad.append(f"{var}: leg {leg} makes it without removing the old one first")
    for pattern in FAE_FILES:
        for f in sorted(INDEX.glob(pattern)):
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"maven\.repo\.local=[\"']?(?:\$HOME|~|\$\{HOME\})/\.m2", line):
                    bad.append(f"{f.relative_to(INDEX)}:{i} names ~/.m2")
    return [("leg Maven folders", not bad, f"{len(LEG_M2)} leg folders of their own, fresh per key; none under ~/.m2" if not bad else "; ".join(bad[:8]))]


# ------------------------------------------------------------------------------------------------ fae
def logical_lines(text: str, python: bool) -> list[tuple[int, str]]:
    """The lines of a script with shell continuations joined; comments, and lines that only print, left out."""
    out, buf, start = [], "", 0
    for i, line in enumerate(text.splitlines(), 1):
        if not buf:
            start = i
        buf += line.rstrip("\\") + " " if not python and line.rstrip().endswith("\\") else line
        if not python and line.rstrip().endswith("\\"):
            continue
        s = buf.strip()
        buf = ""
        if not s or s.startswith("#") or re.match(r"(echo|printf|say)\b", s) or (python and re.match(r"(print\(|\"\"\"|''')", s)):
            continue
        out.append((start, s))
    return out


def maven_calls(path: Path) -> list[tuple[int, str, bool]]:
    python = path.suffix == ".py"
    return [(i, s, bool(FAE.search(s))) for i, s in logical_lines(path.read_text(encoding="utf-8"), python) if MAVEN.search(s)]


def fae(c) -> list[tuple[str, bool, str]]:
    """Every Maven call of the kit and of the framework's tools/drill.sh goes to the end (--fail-at-end, -fae, or $DRILL_MVN_ARGS, which drill.env starts
    with -fae): one red test must not hide the rest of a module (S14: 5,747 tests). The framework's timing classes stay in their own part
    (DRILL_JAVA_CORE_ARGS skips them)."""
    files = [f for p in FAE_FILES for f in sorted(INDEX.glob(p))]
    drill_sh = c.root / "drishti" / "tools" / "drill.sh"
    if drill_sh.is_file():
        files.append(drill_sh)
    bad, n = [], 0
    for f in files:
        for i, s, ok in maven_calls(f):
            n += 1
            if not ok:
                bad.append(f"{f.relative_to(c.root) if f.is_relative_to(c.root) else f.relative_to(INDEX)}:{i}")
    envtext = (HERE / "drill.env").read_text(encoding="utf-8")
    if not re.search(r'DRILL_MVN_ARGS="\$\{DRILL_MVN_ARGS:--fae\}', envtext):
        bad.append("drill.env: DRILL_MVN_ARGS does not start with -fae")
    if "-Ddrishti.timing.skip=true" not in (re.search(r"DRILL_JAVA_CORE_ARGS:=([^}]*)", envtext) or [""])[0]:
        bad.append("drill.env: DRILL_JAVA_CORE_ARGS does not skip the timing classes")
    if not drill_sh.is_file():
        bad.append(f"no {drill_sh}")
    return [("Maven to the end", not bad, f"{n} Maven call(s) with --fail-at-end; timing classes in their own part" if not bad else
             f"without --fail-at-end: {', '.join(bad[:10])}{' ...' if len(bad) > 10 else ''}")]


# ------------------------------------------------------------------------------------------------ docs-checks
DOCS_CHECKS = (("settings catalogue", ["tools/settings_catalogue.py", "--check"], False),
               ("documentation corpus", ["tools/docs/corpus.py", "--check"], False),
               ("bring your data pages", ["tools/docs/byd.py", "--check"], False),
               ("documentation consolidation", ["-m", "pytest", "-q", "-p", "no:cacheprovider", "tools/test_docs_consolidation.py"], True),
               ("domain boundary (G1-G20)", ["tools/domain_boundary.py"], False),
               ("documentation caps", ["-m", "pytest", "-q", "-p", "no:cacheprovider", "drishti-console/tests/test_docs_gates.py"], True))


def docs_checks(c) -> list[tuple[str, bool, str]]:
    """The documentation checks a docs merge must keep green, in the drill root's drishti checkout: the settings catalogue (CONFIGURATION.md), the corpus
    manifest, the bring-your-data pages, the consolidation test, the domain boundary (G20 ceilings) and the caps (tutorials at TUTORIAL_CAP). A check
    that needs the server jar is NOT judged here: the jar gate judges it."""
    fw, env = c.root / "drishti", env_of(c)
    if not (fw / "tools" / "drishti.py").is_file():
        return [("docs checks", False, f"no drishti checkout in {c.root}")]
    py = env.get("DRISHTI_PYTHON") or sys.executable
    e = {**env, "PYTHONDONTWRITEBYTECODE": "1"}
    e.pop("DRISHTI_HOME", None)
    rows = []
    for name, args, is_pytest in DOCS_CHECKS:
        if not (fw / next(a for a in args if a.endswith(".py"))).is_file():
            rows.append((name, False, f"no {next(a for a in args if a.endswith('.py'))} in {fw}"))
            continue
        rc, out = run([py, *args], cwd=fw, env=e, timeout=600)
        if rc and (NO_JAR in out or STALE_MODULES in out):
            unjudged(c, "drishti")
            rows.append((name, True, "NOT judged here: it needs the server jar or module packages of these commits, which the framework leg makes (the jar gate judges it)"))
        else:
            rows.append((name, rc == 0, "green" if rc == 0 else tail(out)))
    gates = fw / "drishti-console" / "tests" / "test_docs_gates.py"
    m = re.search(r'"tutorials":\s*(\d+)', gates.read_text(encoding="utf-8")) if gates.is_file() else None
    cap = int(m.group(1)) if m else None
    rows.append(("tutorial cap", cap == TUTORIAL_CAP, f"{cap}" if cap == TUTORIAL_CAP else
                 f"the tests cap tutorials at {cap}, the kit at {TUTORIAL_CAP}: a cap moves only with the owner's word (drill/prechecks.py TUTORIAL_CAP with it)"))
    return rows


# ------------------------------------------------------------------------------------------------ events-main
def events_main(c) -> list[tuple[str, bool, str]]:
    """A repository of the release that has no main yet (Drishti Events, its first release) is planned as new by the release plan, never refused:
    release/plan.py main_state on every clone; a clone whose origin/main is merely not fetched is a finding."""
    sys.path.insert(0, str(INDEX))
    from release import plan
    news, bad = [], []
    clones = [d for d in sorted(c.root.iterdir()) if (d / ".git").exists() and not d.is_symlink()]
    for d in clones:
        label, problem = plan.main_state(d, git(d, "rev-parse", "HEAD") or "HEAD")
        if problem:
            bad.append(problem)
        elif label.startswith("new"):
            news.append(d.name)
    return [("repositories without main", not bad, (f"planned as new: {', '.join(news)}" if news else f"all {len(clones)} have a main") if not bad else "; ".join(bad[:6]))]


ROWS = {"module-versions": module_versions, "refs": refs, "env+": env_more, "m2": m2, "fae": fae, "docs-checks": docs_checks, "events-main": events_main}
