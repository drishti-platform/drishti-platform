# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The environment a drishti checkout's console and tools tests need (standard library only).

  python -m release lane-env --repo DIR [--bench DIR] [--lane NAME] [--print-env | --check | --fix [--jar FILE]] [--heavy SCRIPT]
  python3 release/lane_env.py ...                                       the same, without the package

  --print-env  `export NAME=value` lines for a shell (eval "$(python -m release lane-env --repo DIR --print-env)"); exit 1 when an item is missing
  --check      (default) one line per missing item, exit 1; nothing printed and exit 0 when all are there
  --fix        the server jar: copied from --jar FILE, or built (tools/drishti.py build jar --offline --maven-repo <bench>/<lane>-m2, through
               --heavy, default ~/.cache/drishti-lanes/heavy.sh when it exists); then --check

The items:
  JAVA_HOME             a JDK 25 (JAVA_HOME, DRILL_JAVA_HOME, else /usr/lib/jvm/java-25-openjdk-amd64)
  DRISHTI_PYTHON        an executable interpreter (the variable must be set: never a guess)
  TMPDIR                <bench>/tmp (created); a TMPDIR under /tmp is refused (RAM)
  DRISHTI_ENGINES_HOME  the drishti-platform-engines checkout (python/worker/src): the variable, else beside the checkout (or its main checkout)
  DRISHTI_API_HOME      the drishti-api checkout (java/drishti-api): read by tools/test_api_docs.py and tools/test_sdkbuild_folder.py (tools/api_home.py)
  DRISHTI_RACHANA_HOME  the drishti-rachana checkout (spec/1/rachana.lang.json): tools/realdata/tests/test_pipeline.py
  DRISHTI_TOOLS_HOME    the drishti-tools checkout (java/tools-net): tools/settings_catalogue.py reads the shared tls.* and proxy.* settings there
  DRISHTI_AI_HOME       the drishti-ai checkout (config/ai): tools/settings_catalogue.py reads its provider and MCP examples
  APP_TEST_RUPAKA       the drishti-rupaka checkout (console-plugin/rupaka): the console tests serve its console part (DRS-9141 and the Rupaka pages)
  DRISHTI_LOCAL_MAVEN_REPO  the variable, else <bench>/<lane>-m2, never ~/.m2; it holds drishti-kernel-api at drishti.api.version of the checkout's pom
  drishti-api built     <api>/java/drishti-kernel-api/target/drishti-kernel-api-<drishti.api.version>.jar: the SDK test (tools/test_sdkbuild_folder.py) copies the
                        kernel API from that build (lenient: a missing jar leaves a pom without its jar, and Maven then "cannot access drishti-kernel-api")
  server jar            lib/drishti-server-*-exec.jar in the checkout: tools/test_schemapack.py and the console tests start it (a jar older than the
                        checkout's HEAD commit is a WARNING line, not a missing item)
  platform engines built  engine-capacity, engine-indicators (java/*/target) and engines-python (python/engine/target) at drishti.engines.version
  module packages       modules/<id>-*.dmod for every modules/*/module.yaml (sutra design, tools/test_schemapack.py WithJar)
--fix builds the jar first, then the module packages (tools/drishti.py build modules, which needs the engines built). It never builds in the host
folder (--host, default DRILL_PLATFORM_ROOT; --fix without either is refused): name a checkout and an engines build of your own (--engines-home).
Exit 0 = every item there; 1 = an item missing (one line each); 2 = wrong arguments."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

JDK = "/usr/lib/jvm/java-25-openjdk-amd64"
SIBLINGS = {"DRISHTI_ENGINES_HOME": (("drishti-platform-engines", "drishti-engines"), Path("python/worker/src"), "the drishti-platform-engines checkout"),
            "DRISHTI_API_HOME": (("drishti-api",), Path("java/drishti-api"), "the drishti-api checkout"),
            "DRISHTI_RACHANA_HOME": (("drishti-rachana",), Path("spec/1/rachana.lang.json"), "the drishti-rachana checkout"),
            "DRISHTI_TOOLS_HOME": (("drishti-tools",), Path("java/tools-net"), "the drishti-tools checkout"),
            "DRISHTI_AI_HOME": (("drishti-ai",), Path("config/ai"), "the drishti-ai checkout"),
            "APP_TEST_RUPAKA": (("drishti-rupaka",), Path("console-plugin/rupaka/plugin.yaml"), "the drishti-rupaka checkout")}
KERNEL_API = ("com", "ash", "drishtiplatform", "api", "drishti-kernel-api")


def pom_pin(repo: Path, prop: str) -> str:
    """A version the checkout's root pom pins (<drishti.api.version>, <drishti.engines.version>); '' when it names none."""
    pom = repo / "pom.xml"
    m = re.search(rf"<{re.escape(prop)}>\s*([^<\s]+)\s*<", pom.read_text(encoding="utf-8")) if pom.is_file() else None
    return m.group(1) if m else ""


def engine_jars(engines: Path, v: str) -> list[Path]:
    return [engines / "java" / "engine-capacity" / "target" / f"engine-capacity-{v}.jar", engines / "java" / "engine-indicators" / "target" / f"engine-indicators-{v}.jar",
            engines / "python" / "engine" / "target" / f"engines-python-{v}.jar"]


def missing_packages(repo: Path) -> list[str]:
    ids = []
    for y in sorted((repo / "modules").glob("*/module.yaml")):
        m = re.search(r"^id:\s*(\S+)", y.read_text(encoding="utf-8"), re.M)
        ids.append(m.group(1) if m else y.parent.name)
    return [i for i in ids if not list((repo / "modules").glob(f"{i}-*.dmod"))]
JAR = "drishti-server-*-exec.jar"


def java_major(home: str) -> str:
    try:
        t = subprocess.run([str(Path(home) / "bin" / "java"), "-version"], capture_output=True, text=True, timeout=30).stderr
    except OSError:
        return ""
    m = re.search(r'version "(\d+)', t)
    return m.group(1) if m else ""


def homes(repo: Path) -> list[Path]:
    """Where siblings are looked for: beside the checkout, then beside its main checkout (a worktree in a lanes folder)."""
    out = [repo.parent]
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        main = Path(r.stdout.strip()).parent.parent
        if main != repo.parent:
            out.append(main)
    return out


def resolve(repo: Path, bench: Path, env: dict, lane: str | None = None, warnings: list | None = None) -> tuple[dict, list[str]]:
    """(values, missing): the settings and one line per missing item. warnings (when given) gets the lines that do not fail the check."""
    vals, missing = {}, []
    java = next((h for h in (env.get("JAVA_HOME"), env.get("DRILL_JAVA_HOME"), JDK) if h and java_major(h) == "25"), None)
    if java:
        vals["JAVA_HOME"] = java
    else:
        missing.append(f"JAVA_HOME: no JDK 25 (tried {', '.join(x for x in (env.get('JAVA_HOME'), env.get('DRILL_JAVA_HOME'), JDK) if x)}): set JAVA_HOME")
    py = env.get("DRISHTI_PYTHON", "")
    if py and os.access(py, os.X_OK):
        vals["DRISHTI_PYTHON"] = py
    else:
        missing.append(f"DRISHTI_PYTHON: {'not executable: ' + py if py else 'not set'} (the test interpreter)")
    tmp = Path(env.get("TMPDIR") or bench / "tmp")
    if tmp.resolve().is_relative_to(Path("/tmp").resolve()):
        tmp = bench / "tmp"
    vals["TMPDIR"] = str(tmp)
    for var, (names, inside, what) in SIBLINGS.items():
        given = env.get(var, "").strip()
        cands = [Path(given).expanduser()] if given else [h / n for h in homes(repo) for n in names]
        hit = next((p for p in cands if (p / inside).exists()), None)
        if hit:
            vals[var] = str(hit)
        else:
            missing.append(f"{var}: {what} not found ({', '.join(str(p) for p in cands)}; it must hold {inside}): clone it beside {repo.name} or set {var}")
    m2 = Path(env.get("DRISHTI_LOCAL_MAVEN_REPO") or bench / f"{lane or repo.name}-m2").expanduser()
    if m2.resolve().is_relative_to((Path(env.get("HOME") or Path.home()) / ".m2").resolve()):
        missing.append(f"DRISHTI_LOCAL_MAVEN_REPO: {m2} is under ~/.m2 (never read or written): name the checkout's own, {bench / (lane or repo.name)}-m2")
    else:
        vals["DRISHTI_LOCAL_MAVEN_REPO"] = str(m2)
        api_v = pom_pin(repo, "drishti.api.version")
        if api_v and not m2.joinpath(*KERNEL_API, api_v).is_dir():
            missing.append(f"DRISHTI_LOCAL_MAVEN_REPO: {m2} holds no drishti-kernel-api {api_v} (the version pom.xml pins): install drishti-api {api_v} there "
                           f"(cd <drishti-api>/java; ./mvnw -o install -DskipTests -Dmaven.repo.local={m2})")
    api_v = pom_pin(repo, "drishti.api.version")
    if "DRISHTI_API_HOME" in vals and api_v:
        built = Path(vals["DRISHTI_API_HOME"]) / "java" / "drishti-kernel-api" / "target" / f"drishti-kernel-api-{api_v}.jar"
        if not built.is_file():
            missing.append(f"drishti-api built: no {built} (the SDK test copies the kernel API from that build): build drishti-api {api_v} (./mvnw -o package -DskipTests)")
    jars = sorted((repo / "lib").glob(JAR))
    if not jars:
        missing.append(f"server jar: no lib/{JAR} in {repo} (--fix --jar FILE, or --fix to build it)")
    elif warnings is not None:
        head = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%ct"], capture_output=True, text=True).stdout.strip()
        if head.isdigit() and jars[-1].stat().st_mtime < int(head):
            warnings.append(f"server jar: {jars[-1].name} is older than the checkout's HEAD commit (a stale jar): --fix after removing it, or build it again")
    eng_v = pom_pin(repo, "drishti.engines.version")
    if "DRISHTI_ENGINES_HOME" in vals and eng_v:
        absent = [p for p in engine_jars(Path(vals["DRISHTI_ENGINES_HOME"]), eng_v) if not p.is_file()]
        if absent:
            missing.append(f"platform engines built: {eng_v} is not built at {vals['DRISHTI_ENGINES_HOME']} (no {', '.join(p.name for p in absent)}): build an engines "
                           f"checkout of your own at {eng_v} (cd java; ./mvnw package -DskipTests) and name it (--engines-home or DRISHTI_ENGINES_HOME)")
    gone = missing_packages(repo)
    if gone:
        missing.append(f"module packages: no modules/<id>-*.dmod for {', '.join(gone)} (--fix builds them: tools/drishti.py build modules)")
    return vals, missing


def slot(cmd: list[str], heavy: str | None) -> list[str]:
    heavy = heavy if heavy is not None else str(Path.home() / ".cache" / "drishti-lanes" / "heavy.sh")
    return ["bash", heavy, *cmd] if heavy and Path(heavy).is_file() else cmd


def fix_modules(repo: Path, vals: dict, missing: list[str], heavy: str | None) -> str | None:
    """The module packages, stamped for the jar in lib/: tools/drishti.py build modules, once the jar and the engines build are there."""
    if not missing_packages(repo):
        return None
    if any(x.startswith(("server jar", "platform engines built", "DRISHTI_ENGINES_HOME", "DRISHTI_LOCAL_MAVEN_REPO")) for x in missing):
        return "module packages: not built (the server jar, the engines build and the Maven repository first)"
    r = subprocess.run(slot([vals["DRISHTI_PYTHON"], "tools/drishti.py", "build", "modules"], heavy), cwd=repo, env={**os.environ, **vals}, capture_output=True, text=True)
    if r.returncode or missing_packages(repo):
        return f"module packages: the build failed (rc {r.returncode}): {((r.stdout + r.stderr).strip().splitlines() or ['no output'])[-1]}"
    return None


def fix(repo: Path, bench: Path, lane: str, vals: dict, jar: str | None, heavy: str | None) -> str | None:
    """The server jar into lib/: the named one copied, or built offline on the lane's Maven repository. Returns a problem line or None."""
    if sorted((repo / "lib").glob(JAR)):
        return None
    if jar:
        src = Path(jar)
        if not src.is_file() or not re.fullmatch(JAR.replace("*", ".+"), src.name):
            return f"server jar: {jar} is not a {JAR}"
        (repo / "lib").mkdir(exist_ok=True)
        shutil.copy2(src, repo / "lib" / src.name)
        return None
    if "DRISHTI_PYTHON" not in vals or "JAVA_HOME" not in vals:
        return "server jar: not built (DRISHTI_PYTHON and a JDK 25 first)"
    cmd = slot([vals["DRISHTI_PYTHON"], "tools/drishti.py", "build", "jar", "--offline", "--maven-repo", vals.get("DRISHTI_LOCAL_MAVEN_REPO") or str(bench / f"{lane}-m2")], heavy)
    r = subprocess.run(cmd, cwd=repo, env={**os.environ, **vals}, capture_output=True, text=True)
    if r.returncode or not sorted((repo / "lib").glob(JAR)):
        return f"server jar: the build failed (rc {r.returncode}): {(r.stdout + r.stderr).strip().splitlines()[-1:] or ['no output']}"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m release lane-env", description=__doc__.split("\n")[0])
    ap.add_argument("--repo", required=True, help="the drishti checkout (a worktree is fine)")
    ap.add_argument("--bench", default=os.environ.get("DRILL_BENCH_ROOT") or str(Path.home() / "drishti-bench-scratch"))
    ap.add_argument("--lane", help="names the Maven repository <bench>/<lane>-m2 (default: the checkout's folder name)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--print-env", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--fix", action="store_true")
    ap.add_argument("--jar", help="--fix: copy this server jar into lib/ instead of building one")
    ap.add_argument("--heavy", help="--fix: the slot script the build runs under ('' for none)")
    ap.add_argument("--engines-home", help="the built drishti-platform-engines checkout (sets DRISHTI_ENGINES_HOME)")
    ap.add_argument("--host", default=os.environ.get("DRILL_PLATFORM_ROOT"),
                    help="the host folder --fix never builds in or reads an engines build from")
    a = ap.parse_args(argv)
    repo, bench = Path(a.repo).expanduser().resolve(), Path(a.bench).expanduser()
    if not (repo / "tools" / "drishti.py").is_file():
        print(f"lane-env: {repo} is not a drishti checkout (no tools/drishti.py)", file=sys.stderr)
        return 2
    env = {**os.environ, **({"DRISHTI_ENGINES_HOME": a.engines_home} if a.engines_home else {})}
    lane, warnings = a.lane or repo.name, []
    vals, missing = resolve(repo, bench, env, lane)
    Path(vals["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    if a.fix and not a.host:
        print("lane-env: REFUSED --fix: name the host folder it must never build in (--host or DRILL_PLATFORM_ROOT)", file=sys.stderr)
        return 1
    if a.fix:
        host = Path(a.host).expanduser().resolve()
        inside = [f"{k} {v}" for k, v in (("the checkout", str(repo)), ("the engines build", env.get("DRISHTI_ENGINES_HOME") or vals.get("DRISHTI_ENGINES_HOME", ""))) if v and Path(v).resolve().is_relative_to(host)]
        if inside:
            for x in inside:
                print(f"lane-env: REFUSED --fix: {x} is in the host folder {host}: name a checkout and an engines build of your own (--engines-home)", file=sys.stderr)
            return 1
        problem = fix(repo, bench, lane, vals, a.jar, a.heavy)
        vals, missing = resolve(repo, bench, env, lane)
        problem = problem or fix_modules(repo, vals, missing, a.heavy)
        vals, missing = resolve(repo, bench, env, lane)
        missing += [problem] if problem and not any(x.split(":")[0] == problem.split(":")[0] for x in missing) else []
    resolve(repo, bench, env, lane, warnings)
    if a.print_env:
        for k, v in vals.items():
            print(f"export {k}={shlex.quote(v)}")
    for line in missing:
        print(f"lane-env: MISSING {line}", file=sys.stderr)
    for line in warnings:
        print(f"lane-env: WARNING {line}", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
