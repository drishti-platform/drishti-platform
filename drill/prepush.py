#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The one command before a merge or push of a drishti tree: the framework leg's gate and the checks beside it (see README.md).

    python3 drill/prepush.py --drishti <tree> --release <label> | --base <ref> [--repos <parent>] [--only <parts>] [--logs <folder>]

Nothing here lists a check: `java` is the function gate_java of the tree's tools/drill.sh, run as the drill runs it (under heavy.sh);
`static`, `checks` and `docs` are the tree's tools/drillkit/gate_static.py (the drill's three static jobs); `tags` is tools/test_test_tags.py;
`repo` is the tree's tools/repo_checks.py; `gate0` is this kit's drill/gate0.py --tree.
A gate job in drill.sh that this script does not run stops it (exit 2). Exit 0 when every part passed, 1 when one failed."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

GATES = ("java", "static", "checks", "docs")     # the gate jobs of tools/drill.sh; java first: the others ask the jar it builds
PARTS = (*GATES, "tags", "repo", "gate0")
KIT = Path(__file__).resolve().parents[1]

# gate_java is taken out of the tree's own drill.sh and called under the shell options drill.sh has
JAVA = r"""set -euo pipefail; shopt -s nullglob
body=$(sed -n '/^gate_java() {/,/^}/p' tools/drill.sh)
[[ -n "$body" ]] || { echo "prepush: tools/drill.sh has no function gate_java" >&2; exit 3; }
eval "$body"; gate_java
"""


def drill_gates(tree: Path) -> list[str]:
    """The gate jobs the framework leg's drill starts: the `start_job gate-<name>` lines of tools/drill.sh."""
    return sorted(set(re.findall(r"\bstart_job gate-([\w-]+)", (tree / "tools" / "drill.sh").read_text(encoding="utf-8"))))


def environment(repos: Path, logs: Path, env: dict) -> dict:
    """What drill.env and drill.sh set for the gate, from the checkouts in `repos`; what the caller set wins."""
    out = dict(env)
    for var, rel in (("DRISHTI_ENGINES_HOME", "drishti-engines"), ("DRISHTI_API_HOME", "drishti-api"), ("DRISHTI_RISK_HOME", "drishti-risk"),
                     ("DRISHTI_TOOLS_HOME", "drishti-tools"), ("DRISHTI_RACHANA_HOME", "drishti-rachana"), ("DRISHTI_AI_HOME", "drishti-ai"),
                     ("DRISHTI_BANKING_MODULE", "drishti-banking/modules/banking"),
                     ("DRISHTI_LARGE_EXPOSURES_MODULE", "drishti-modules/modules/large_exposures_py")):
        if not out.get(var) and (repos / rel).is_dir():
            out[var] = str(repos / rel)
    out.setdefault("DRISHTI_PYTHON", sys.executable)
    out.setdefault("DRISHTI_PLATFORM_HOME", str(KIT))
    out.setdefault("DRILL_JAVA_HOME", "/usr/lib/jvm/java-25-openjdk-amd64")
    out["JAVA_HOME"] = out["DRILL_JAVA_HOME"]
    out["PATH"] = f"{out['JAVA_HOME']}/bin{os.pathsep}{out.get('PATH', '')}"
    out["DRISHTI_GOLDEN_REQUIRED"] = "1"               # as drill.sh: a missing golden application fails, never skips
    out["DRISHTI_HOT_STRICT_SCOPES"] = "true"
    out.setdefault("MAVEN_ARGS", "-o")
    out["LOGS"] = str(logs)
    return out


def maven_args(env: dict) -> tuple[str, str]:
    """(DRILL_MVN_ARGS, "") for the Java part, or ("", why): Maven never writes the user's own repository."""
    m2 = env.get("DRISHTI_LOCAL_MAVEN_REPO", "")
    if not m2 or Path(m2).expanduser().resolve().is_relative_to(Path.home().resolve() / ".m2"):
        return "", "set DRISHTI_LOCAL_MAVEN_REPO to a Maven repository that is not under ~/.m2"
    args = [env.get("DRILL_MVN_ARGS") or "-fae", f"-Dmaven.repo.local={m2}"]
    for var, prop in (("DRISHTI_ENGINES_HOME", "drishti.engines.home"), ("DRISHTI_API_HOME", "drishti.api.home")):
        if env.get(var):
            args.append(f"-D{prop}={env[var]}")
    return " ".join(args), ""


def heavy(env: dict) -> str:
    """The machine's gate for heavy jobs: DRISHTI_HEAVY, else the installed heavy.sh, else the kit's."""
    installed = Path.home() / ".cache" / "drishti-lanes" / "heavy.sh"
    return env.get("DRISHTI_HEAVY") or str(installed if installed.is_file() else Path(__file__).resolve().with_name("heavy.sh"))


def repo_command(tree: Path, env: dict, asked: list[str], base: list[str]) -> tuple[list[str] | None, dict, str]:
    """The tree's own checks, less what another part already does: its test tags (`tags`), its kit rows (`gate0`) and,
    when `java` runs, its format check (the gate's build has spotless:check)."""
    script = tree / "tools" / "repo_checks.py"
    if not script.is_file():
        return None, env, "the tree has no tools/repo_checks.py"
    skip = ["tags", "kit", *(["format"] if "java" in asked else [])]
    why = "" if "java" in asked else maven_args(env)[1]
    argv = [env["DRISHTI_PYTHON"], str(script), "--repo", str(tree), *base, *[a for s in skip for a in ("--skip", s)]]
    return (None, env, why) if why else (argv, env, "")


def command(part: str, tree: Path, logs: Path, env: dict, repos: Path, asked: list[str], base: list[str]) -> tuple[list[str] | None, dict, str]:
    """(argv, environment, "") or (None, environment, why it cannot run)."""
    py = env["DRISHTI_PYTHON"]
    if part == "repo":
        return repo_command(tree, env, asked, base)
    if part == "gate0":
        return [py, str(KIT / "drill" / "gate0.py"), "--tree", "--root", str(repos), "--repo", str(tree)], env, ""
    if part == "java":
        args, why = maven_args(env)
        return (None, env, why) if why else ([heavy(env), "bash", "-c", JAVA], {**env, "DRILL_MVN_ARGS": args}, "")
    if part == "tags":
        script, argv = tree / "tools" / "test_test_tags.py", [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tools/test_test_tags.py"]
    else:
        script = tree / "tools" / "drillkit" / "gate_static.py"
        argv = [py, str(script), "run", "--only", part, "--logs", str(logs / f"gate-{part}")]
    return (argv, env, "") if script.is_file() else (None, env, f"the tree has no {script.relative_to(tree)}")


def run(part: str, tree: Path, logs: Path, env: dict, repos: Path, asked: list[str], base: list[str]) -> tuple[bool, float, Path]:
    log = logs / f"{part}.log"
    argv, e, why = command(part, tree, logs, env, repos, asked, base)
    began = time.time()
    with log.open("w", encoding="utf-8") as out:
        if argv is None:
            out.write(why + "\n")
            return False, 0.0, log
        try:
            rc = subprocess.run(argv, cwd=tree, env={**e, "PYTHONDONTWRITEBYTECODE": "1"}, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT).returncode
        except OSError as err:
            out.write(f"{err}\n")
            rc = 1
    return rc == 0, time.time() - began, log


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--drishti", type=Path, required=True, help="the drishti tree to check")
    ap.add_argument("--repos", type=Path, help="the folder of the other checkouts (default: the tree's parent)")
    ap.add_argument("--release", help="part repo: the base is origin/<release>/develop")
    ap.add_argument("--base", help="part repo: what the branch is judged against")
    ap.add_argument("--only", help=f"parts, comma separated: {','.join(PARTS)} (default: all)")
    ap.add_argument("--logs", type=Path, help="default: a new folder under $TMPDIR")
    a = ap.parse_args(argv)
    tree = a.drishti.resolve()
    if not (tree / "tools" / "drill.sh").is_file():
        ap.error(f"{tree} is no drishti tree: no tools/drill.sh")
    asked = [p.strip() for p in a.only.split(",") if p.strip()] if a.only is not None else list(PARTS)
    unknown = [p for p in asked if p not in PARTS]
    if unknown or not asked:
        ap.error(f"--only takes {','.join(PARTS)}")
    base = ["--base", a.base] if a.base else ["--release", a.release] if a.release else []
    if "repo" in asked and not base:
        ap.error("part repo needs --release <label> or --base <ref>")
    theirs = drill_gates(tree)
    if theirs != sorted(GATES):
        print(f"prepush: STOP: the drill's gate is {', '.join(theirs) or 'not found'} and this script runs {', '.join(sorted(GATES))}: "
              "bring drill/prepush.py up to tools/drill.sh", file=sys.stderr)
        return 2
    scratch = Path(os.environ.get("TMPDIR") or Path.home() / "drishti-bench-scratch" / "tmp")
    logs = (a.logs or scratch / f"prepush-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}").resolve()
    logs.mkdir(parents=True, exist_ok=True)
    repos = (a.repos or tree.parent).resolve()
    env = environment(repos, logs, dict(os.environ))
    if "java" not in asked and {"static", "checks", "docs"} & set(asked):
        print("prepush: note: java is not run now, so the checks ask the server jar already in the tree's lib/")
    bad = []
    for part in [p for p in PARTS if p in asked]:
        if "java" in bad and part in GATES:
            ok, secs, log = False, 0.0, logs / "java.log"      # no jar of this tree: never judged on a stale one
        else:
            ok, secs, log = run(part, tree, logs, env, repos, asked, base)
        print(f"prepush: {'PASS' if ok else 'FAIL'} {part:<6} {secs:5.0f}s  {log}", flush=True)
        if not ok:
            bad.append(part)
    left = [p for p in PARTS if p not in asked]
    note = f" (not run: {', '.join(left)})" if left else ""
    print(f"prepush: STOP: {', '.join(bad)}{note}" if bad else f"prepush: passed{note}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
