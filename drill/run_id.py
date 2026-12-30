#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""Which drill run a log folder belongs to: its release, its commits at the start, the windows in which it was alive (drill/parallel.sh). Whether a leg runs again is the
key's business (drill/legkeys.py plan): a run goes on after a fix too, and only the legs whose key moved run.

  drill/run_id.py start   <logs> <root> <release>    a new run: writes <logs>/run.json (the commit of every clone, the start); rc 1 when the folder holds a run already
  drill/run_id.py restart <logs> <root> <release> [folder...]   the run goes on: the release must be the one of run.json (rc 1 otherwise). After a fix (commits moved)
                                                     no folder may hold an engine image or a hot file of before it (rc 1, named); then run.json takes the new commits
  drill/run_id.py go-on   <logs>                     its next part begins (after the preflight)
  drill/run_id.py todo    <logs>                     the legs without a green line in the journals, in order, one line (the preflight's disk estimate; the legs to run: legkeys.py plan)
  drill/run_id.py kept    <logs> <root> <folder>...  after a fix (a commit is not the one of run.json): rc 1 when a folder still holds an engine image or a hot file

While parallel.sh runs it touches <logs>/run.alive: the time between a start and the last touch is the time in which the run's own servers wrote files."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

LEGS = ("libs", "extras", "events", "framework", "homes", "rupaka", "app2", "on", "p1b", "ai", "cluster", "modules", "containment", "app1", "stores")
#: run from minute 0 beside the waves (release process R1), each by itself (chain.sh --only): the clean room, then the upgrade proof on its build
SIDE_LEGS = ("cleanroom", "upgrade")
#: GB a green leg leaves until the end of the run (i11 and the i12 smoke), and what app1 and stores take while they run (both at once since R7: the peaks add up)
LEAVES = {"libs": 5, "extras": 3, "framework": 15, "homes": 15, "rupaka": 3, "app2": 5, "on": 2, "p1b": 1, "ai": 1, "cluster": 5}
PEAK = {"app1": 25, "stores": 35, "cleanroom": 30, "upgrade": 10}      # app1: its UI side's own home and lake cache (R7); the side legs run beside them
FLOOR_GB, LEAST_GB = 40, 100       # chain.sh stops a leg under the first; no heavy job starts under the second (heavy.sh)
BEAT_S = 10                       # run.alive is touched every 5 s: a file written just after the last touch is the run's own
#: what a server keeps for its next start (engine images, hot files): it carries no name of the build that made it
KEPT = (".kept", ".hot")


def commits(root: Path) -> dict[str, str]:
    if not root.is_dir():
        sys.exit(f"run_id: {root} does not exist: make the clones of the frozen commits first")
    return {d.name: subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
            for d in sorted(root.iterdir()) if (d / ".git").exists()}


def journal(logs: Path) -> list[list[str]]:
    return sorted(x.split("\t") for f in logs.glob("*/chain.journal.tsv") for x in f.read_text(encoding="utf-8").splitlines() if x.count("\t") >= 4)


def todo(logs: Path) -> list[str]:
    last = {r[1]: r[3] for r in journal(logs)}
    return [x for x in LEGS if last.get(x) != "0"]


def need_gb(left: list[str]) -> int:
    return max(LEAST_GB, FLOOR_GB + sum(LEAVES.get(x, 0) for x in left) + sum(PEAK.get(x, 0) for x in left))


#: a test's own fixture, committed in its source and copied by its build: no server keeps it; and an application's integration-test output (the servers of
#: app1's tests/it write their hot files under tests/it/target, which the leg's own clean build removes before it starts a server again)
FIXTURES = (("src", "test"), ("target", "test-classes"), ("tests", "it", "target"))


def fixture(at: str) -> bool:
    parts = Path(at).parts
    return any(parts[i:i + len(seq)] == seq for seq in FIXTURES for i in range(len(parts) - len(seq) + 1))


def kept(folders) -> list[Path]:
    return sorted(Path(at, x) for f in folders if f and Path(f).is_dir() for at, _, files in os.walk(f) if not fixture(at) for x in files if x.endswith(KEPT))


def windows(logs: Path) -> list[tuple[float, float]]:
    """(start, last sign of life) of each part of the run; [] when the folder holds no run."""
    f = logs / "run.json"
    return [tuple(x) for x in json.loads(f.read_text(encoding="utf-8"))["parts"]] if f.is_file() else []


def foreign(files: list[Path], own: list[str], logs: Path | None) -> list[Path]:
    """The files that this run did not make: every one outside the drill's own folders, and one written while the run was not alive."""
    parts = windows(logs) if logs else []
    inside = [Path(o).resolve() for o in own]
    return [f for f in files if not (any(f.resolve().is_relative_to(o) for o in inside) and any(a <= f.stat().st_mtime <= b + BEAT_S for a, b in parts))]


def start(logs: Path, root: Path, release: str) -> int:
    if (logs / "run.json").exists() or journal(logs):
        print(f"{logs} holds a run already: go on with it (parallel.sh --resume) or move the folder away")
        return 1
    (logs / "run.json").write_text(json.dumps({"release": release, "commits": commits(root), "parts": [[time.time(), 0]]}, indent=1) + "\n", encoding="utf-8")
    return 0


def restart(logs: Path, root: Path, release: str, write: bool = True, folders: list[str] | None = None) -> int:
    f = logs / "run.json"
    if not f.is_file():
        print(f"{logs} holds no run to go on with (no run.json)")
        return 1
    run, now = json.loads(f.read_text(encoding="utf-8")), commits(root)
    if run["release"] != release:
        print(f"not the same run: release {run['release']}, not {release}")
        return 1
    moved = sorted(x for x in {*now, *run["commits"]} if now.get(x) != run["commits"].get(x))
    if moved:
        old = kept(folders or [])
        for x in old[:8]:
            print(f"made before the fix in {', '.join(moved)}, or nobody can tell: {x}")
        if old:
            print("not started: move those files away; then the legs whose key moved run (drill/legkeys.py plan)")
            return 1
        print(f"the run goes on after a fix in {', '.join(moved)}: the legs whose key moved run (drill/legkeys.py plan)")
        run.setdefault("fixes", []).append(run["commits"])
        run["commits"] = now
    if write:
        alive = logs / "run.alive"
        if not run["parts"][-1][1]:
            run["parts"][-1][1] = max(run["parts"][-1][0], alive.stat().st_mtime if alive.exists() else 0)
        f.write_text(json.dumps(run, indent=1) + "\n", encoding="utf-8")
    return 0


def go_on(logs: Path) -> None:
    """The next part of the run begins (after the preflight)."""
    f = logs / "run.json"
    run = json.loads(f.read_text(encoding="utf-8"))
    run["parts"].append([time.time(), 0])
    f.write_text(json.dumps(run, indent=1) + "\n", encoding="utf-8")


def main(a: list[str]) -> int:
    logs = Path(a[1])
    if a[0] == "start":
        return start(logs, Path(a[2]), a[3])
    if a[0] == "restart":
        return restart(logs, Path(a[2]), a[3], folders=a[4:])
    if a[0] == "go-on":
        go_on(logs)
        return 0
    if a[0] == "todo":
        print(" ".join(todo(logs)))
        return 0
    if a[0] == "kept":
        f = logs / "run.json"
        if not f.is_file() or json.loads(f.read_text(encoding="utf-8"))["commits"] == commits(Path(a[2])):
            return 0
        old = kept(a[3:])
        for x in old[:8]:
            print(f"made before the fix, or nobody can tell: {x}")
        return 1 if old else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
