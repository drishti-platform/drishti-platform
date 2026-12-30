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
  server jar            lib/drishti-server-*-exec.jar in the checkout: tools/test_schemapack.py and the console tests start it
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
            "DRISHTI_API_HOME": (("drishti-api",), Path("java/drishti-api"), "the drishti-api checkout")}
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


def resolve(repo: Path, bench: Path, env: dict) -> tuple[dict, list[str]]:
    """(values, missing): the settings and one line per missing item."""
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
        hit = next((p for p in cands if (p / inside).is_dir()), None)
        if hit:
            vals[var] = str(hit)
        else:
            missing.append(f"{var}: {what} not found ({', '.join(str(p) for p in cands)}; it must hold {inside}): clone it beside {repo.name} or set {var}")
    jars = sorted((repo / "lib").glob(JAR))
    if not jars:
        missing.append(f"server jar: no lib/{JAR} in {repo} (--fix --jar FILE, or --fix to build it)")
    return vals, missing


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
    cmd = [vals["DRISHTI_PYTHON"], "tools/drishti.py", "build", "jar", "--offline", "--maven-repo", str(bench / f"{lane}-m2")]
    heavy = heavy if heavy is not None else str(Path.home() / ".cache" / "drishti-lanes" / "heavy.sh")
    if heavy and Path(heavy).is_file():
        cmd = ["bash", heavy, *cmd]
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
    a = ap.parse_args(argv)
    repo, bench = Path(a.repo).expanduser().resolve(), Path(a.bench).expanduser()
    if not (repo / "tools" / "drishti.py").is_file():
        print(f"lane-env: {repo} is not a drishti checkout (no tools/drishti.py)", file=sys.stderr)
        return 2
    vals, missing = resolve(repo, bench, dict(os.environ))
    Path(vals["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    if a.fix:
        problem = fix(repo, bench, a.lane or repo.name, vals, a.jar, a.heavy)
        vals, missing = resolve(repo, bench, dict(os.environ))
        missing += [problem] if problem and not any(x.startswith("server jar") for x in missing) else []
    if a.print_env:
        for k, v in vals.items():
            print(f"export {k}={shlex.quote(v)}")
    for line in missing:
        print(f"lane-env: MISSING {line}", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
