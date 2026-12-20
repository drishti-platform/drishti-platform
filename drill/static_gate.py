#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The static gate on the drill's clones, before the first leg: a generated file that is stale shows in minutes, not in the framework leg an hour later.

    python3 drill/static_gate.py --root DRILL_ROOT --work DIR --jar SERVER_JAR [--workers 4] [--only files|static]

    files    every repository with a tools/gates.yaml: quick.py commit on its clone (each generator's --check, the commit checks, the guards; for the framework
             drishti.py docs generate --check is one of them); what a clone cannot run is counted
             and named in the log ; an application's checks that need a framework get the copy below
    static   every other repository whose gates.yaml has a commit entry static-tests: that entry; and the framework: drishti.py gate static (headers, contracts, every pack generator, every test marked static, the docs and help tests)

static and the framework's files ask the server jar where everything is, and the drill's clones have none before the framework leg builds it. They run in a copy of the framework's clone under
--work (the other clones linked beside it) with --jar, the server jar built from the same commit: the file that the build writes beside it must say so: the drill's clones stay untouched. One line per part; the log of
each under --work/logs; a red prints its last lines and the run goes on, so one run names everything that is stale. rc 0 only when every part ran and is green: no jar, or one that is not proved to be this commit's, is a red and not a skip."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

INDEX = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(INDEX / "drill"), str(INDEX)]
import jar_stamp  # noqa: E402
import quick  # noqa: E402


def world(root: Path, work: Path, jar: Path) -> Path:
    """A copy of the framework's clone with the server jar in its lib, the other clones linked beside it."""
    top = work / "world"
    shutil.rmtree(top, ignore_errors=True)
    top.mkdir(parents=True)
    for p in sorted(root.iterdir()):
        if p.name != "drishti" and (p / ".git").exists():
            (top / p.name).symlink_to(p)
    home = top / "drishti"
    subprocess.run(["git", "clone", "-q", "--local", "--no-checkout", str(root / "drishti"), str(home)], check=True)
    sha = subprocess.run(["git", "-C", str(root / "drishti"), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "-C", str(home), "checkout", "-q", "--detach", sha], check=True)
    version = re.search(r"-Drevision=(\S+)", (home / ".mvn" / "maven.config").read_text(encoding="utf-8")).group(1)
    (home / "lib").mkdir(exist_ok=True)
    shutil.copy2(jar, home / "lib" / f"drishti-server-{version}-exec.jar")
    wheels = root / "drishti" / "lib" / "wheels"
    if wheels.is_dir():                                             # the pinned wheels, which wave 0 put there
        shutil.copytree(wheels, home / "lib" / "wheels", dirs_exist_ok=True)
    return home


def parts(root: Path, home: Path | None, py: str, only: str | None, workers: int) -> list[tuple[str, list[str], Path]]:
    out = []
    if only in (None, "files"):
        for p in sorted(root.glob("*/tools/gates.yaml")):
            at, jar = (home, ["--jar"]) if home is not None and p.parent.parent.name == "drishti" else (p.parent.parent, [])
            out.append((f"files {at.name}", [py, str(INDEX / "quick.py"), "commit", "--repo", str(at), "--parent", str(at.parent if jar else root), *jar], at))
    if only in (None, "static"):                                    # quick.py commit runs this entry only for changed paths, and a clone has none
        for p in sorted(root.glob("*/tools/gates.yaml")):
            at = p.parent.parent
            for e in quick.load_gates(at).get("commit") or []:
                if e["name"] == "static-tests" and at.name != "drishti" and not (home is None and "framework" in str(e.get("needs"))):
                    out.append((f"static {at.name}", ["bash", "-c", re.sub(r"\bpython3\b", shlex.quote(py), e["run"])], at))
    if home is not None and only in (None, "static"):
        out.append(("static drishti", [py, "tools/drishti.py", "gate", "static", "--workers", str(workers), "--logs", str(home.parent.parent / "logs" / "gate-static")], home))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--jar", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", choices=("files", "static"))
    a = ap.parse_args(argv)
    py = os.environ.get("DRISHTI_PYTHON") or sys.executable
    logs = a.work.resolve() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    red, home = 0, None
    sha = subprocess.run(["git", "-C", str(a.root / "drishti"), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    why = jar_stamp.judge(a.jar, sha) if a.jar else "no server jar: give --jar"
    if not why:
        home = world(a.root.resolve(), a.work.resolve(), a.jar.resolve())
    else:
        red = 1
        print(f"static gate: FAILED: {why}; the framework's checks need the jar of this commit")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "DRISHTI_PYTHON": py, "DRISHTI_ENVS": str(a.work.resolve() / "envs")}      # no settings file of this machine
    env.pop("DRISHTI_HOME", None)                                   # the copy is the home its tools find from their own place
    if home is not None:                                            # an application's checks that need a framework: the same copy, its tools on the path
        env |= {"DRISHTI_FRAMEWORK": str(home), "PYTHONPATH": os.pathsep.join([str(home / "tools"), str(home / "tools" / "docs")])}

    def run(part):
        label, cmd, cwd = part
        log, t0 = logs / (label.replace(" ", "-") + ".log"), time.time()
        with log.open("wb") as f:
            rc = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT).returncode
        return label, rc, time.time() - t0, log
    todo = parts(a.root.resolve(), home, py, a.only, a.workers)
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        done = list(pool.map(run, todo))
    for label, rc, secs, log in done:
        print(f"static gate: {'ok    ' if rc == 0 else 'FAILED'} {secs:5.0f} s  {label}")
        left = log.read_text(encoding="utf-8", errors="replace").count("quick: skipped ") if label.startswith("files") else 0
        if left:
            print(f"    {left} check(s) not run here, see {log}")
        if rc:
            red = 1
            print("\n".join("    " + x for x in log.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]))
    print(f"static gate: {'RED' if red else 'green'}, {sum(1 for d in done if d[1] == 0)} of {len(done)} part(s) passed (logs in {logs})")
    return red


if __name__ == "__main__":
    sys.exit(main())
