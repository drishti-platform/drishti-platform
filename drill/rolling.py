#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The rolling proof (release process R6): runs by itself on develop's heads, so that at code-complete most keys are already green.

    DRILL_SITE_ENV=<the rolling root's site file> python3 drill/rolling.py --release s15roll
    DRILL_SITE_ENV=<...> python3 drill/rolling.py --release s15roll --plan     one tick by hand: the clones to the heads, the plan by key, gate0; no leg, no wave0

One run: the clones of ITS OWN drill root go to the heads on origin; gate0; the legs without a green line for their key (drill/legkeys.py plan), the longest
unproven first, a producer before its readers, ROLL_PARALLEL at a time (one by default); the evidence file (drill/evidence.py); a short status file. drill/rolling/README.md installs it. When the update moves the kit's own files, the run starts again on them (once).

With ROLL_PARALLEL over 1, a leg starts only once each of its producers is green (in this run, or already for its key), never beside a leg parallel.sh
keeps it apart from (APART), and the free-machine question, asked before each start, does not count the slots the run's own legs hold; a red libs or homes
stops further starts and the run waits for the legs in flight.

It starts only when the machine is free for ROLL_IDLE_MIN minutes: no drill or rehearsal unit, no batch hold, no heavy slot held, no ticket queued, the load under
half the cores; it asks again before every leg (waiting up to ROLL_LOAD_WAIT_MIN for its own load to fall) and gives way. Leg upgrade, which starts a copy of the
owner's stack, runs only with --with-upgrade. A leg that takes no heavy slot itself runs under one (heavy.sh, lowest priority, so it also waits for a drill); a leg that takes its
own (extras, cleanroom, upgrade) is not wrapped. It never sets HEAVY_DURING_DRILL for a slot it takes.
It never touches a lane or another release: every clone of its root must be a clone of its own (no linked worktree) without changed files, and its bench scratch
must hold no other release's copies (chain.sh deletes those). It starts at most ROLL_MAX_PER_DAY times a day; a run with nothing to do is not a start.

Settings (environment): ROLL_PARALLEL 1 (legs in flight at most), ROLL_MAX_WEIGHT 3 (the legs in flight weigh at most this: framework, app1 and the clean room 2, every other leg 1), ROLL_MIN_MEM_GB 12 and ROLL_YOUNG_MIN 10 (a leg starts beside others only when MemAvailable covers its peak, the peaks of legs started in the last minutes and this much more), ROLL_MAX_PER_DAY 2, ROLL_IDLE_MIN 10, ROLL_MAX_HELD 0, ROLL_MAX_LOAD (half the cores), ROLL_LOAD_WAIT_MIN 20, ROLL_NOT_BEFORE (YYYY-MM-DD), ROLL_BRANCHES ("folder=branch ...", else develop,
else main), ROLL_M2_SEED (a third-party Maven folder: wave0 runs again when Tools or Rachana moved), ROLL_WHEELS. Files under <DRILL_BENCH_ROOT>/rolling: lock,
starts, status.txt, heads.txt, gate0.txt, s15-rolling-<date>.md. rc 0 = nothing red (also: nothing to do, or not now). Standard library only."""
from __future__ import annotations

import argparse
import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def kit_digest(here: Path = HERE) -> str:
    """The kit's own Python files as one fingerprint: a run that moved its clone to a newer kit starts again on it (the loaded code is the old one)."""
    import hashlib
    h = hashlib.sha256()
    for f in sorted(here.glob("*.py")):
        h.update(f.name.encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


LOADED = kit_digest()
#: set in the environment of the run that starts again on the newer kit, so it does so at most once
REEXEC = "ROLL_REEXECED"


class Again(Exception):
    """The update moved this kit's own files: the run starts again on them (main execs itself once the lock is let go)."""
sys.path.insert(0, str(HERE))
import clean  # noqa: E402
import clones_lock  # noqa: E402
import legkeys  # noqa: E402
import modules_time  # noqa: E402
import run_id  # noqa: E402

SELF_SLOT = ("extras", "cleanroom", "upgrade")       # these take their own heavy slot
#: never unattended without --with-upgrade: it starts a three-node copy of the owner's stack
ASKED = ("upgrade",)
LEGS = tuple(x for x in (*run_id.LEGS, *run_id.SIDE_LEGS) if x not in ASKED)
#: legs that never run side by side, as parallel.sh orders them: extras ends before framework, two browser legs never at once, p1b, ai and cluster one after another,
#: app1 after on, containment, the proof legs and app2. app1 beside stores is allowed there (run_id.PEAK: the peaks add up)
APART = frozenset(frozenset(p) for p in (("extras", "framework"), ("on", "containment"), ("p1b", "ai"), ("p1b", "cluster"), ("ai", "cluster"),
                                         *(("app1", x) for x in ("on", "containment", "p1b", "ai", "cluster", "app2"))))
UNITS = "drishti-drill* drishti-rehearsal* i[0-9]*-drill* i[0-9]*-rehearsal*"       # as heavy.sh
#: minutes a leg's slot lasts: above its kill time in chain.sh
SLOT_MIN = {"libs": 80, "framework": 160, "homes": 45, "rupaka": 50, "app2": 60, "on": 75, "p1b": 40, "ai": 40, "cluster": 60, "app1": 180, "stores": 210}      # modules: slot_min


def slot_min(leg: str, env: dict) -> int:
    """The minutes of a leg's slot: SLOT_MIN, but for modules, whose limits follow the catalogue (modules_time.py)."""
    if leg == "modules":
        return modules_time.slot(Path(env["DRILL_ROOT"]) / "drishti-modules")
    return SLOT_MIN.get(leg, 180)


#: a leg's share of the machine's cores (24 threads): framework alone takes them all, app1 nearly so, and the clean room builds from its first
#: minute to its last (the dry run, then fresh_start's own builds of the zip, the module quickstart and each application); every other leg 1.
#: At most ROLL_MAX_WEIGHT (default 3) in flight: on 01-01 three heavy legs side by side gave load 20 to 29 and six false reds.
WEIGHT = {"framework": 2, "app1": 2, "cleanroom": 2}


def weight(leg: str, env: dict) -> int:
    """The leg's weight (WEIGHT, else 1). Fixed for the whole leg: no phase of a leg is trusted to be light (the clean room builds to its end)."""
    return WEIGHT.get(leg, 1)


class Stop(Exception):
    pass


def heavy_home(env: dict) -> Path:
    return Path(env.get("HEAVY_HOME") or Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "drishti-lanes")


def loaded(env: dict) -> str:
    """'' when the 1-minute load is under ROLL_MAX_LOAD (half the cores), else why not."""
    top = float(env.get("ROLL_MAX_LOAD") or (os.cpu_count() or 2) / 2)
    load = float(Path(env.get("DRILL_LOADAVG") or "/proc/loadavg").read_text().split()[0])
    return "" if load < top else f"the load is {load:.1f}, not under {top:g}"


def settled(env: dict, own: int = 0, ended=lambda: False) -> str:
    """own: the legs of this run in flight; ended: true once one of them is over, which ends the wait. Between two legs the load of the leg before is still there: wait up to ROLL_LOAD_WAIT_MIN for it to fall; then the machine is someone else's."""
    until = time.monotonic() + 60 * float(env.get("ROLL_LOAD_WAIT_MIN", "20"))
    while True:
        why = busy(env, own)
        if why:
            return why
        why = loaded(env)
        if not why or ended() or time.monotonic() >= until:
            return why
        nap = time.monotonic() + min(30, max(0.1, until - time.monotonic()))
        while time.monotonic() < nap and not ended():
            time.sleep(min(1, max(0.05, nap - time.monotonic())))


def ours(pid: str) -> bool:
    """Is the process this run, or a child of it (a ticket of one of its own legs)?"""
    while pid.isdigit() and int(pid) > 1:
        if int(pid) == os.getpid():
            return True
        try:
            pid = Path("/proc", pid, "stat").read_text().rsplit(")", 1)[1].split()[1]
        except (OSError, IndexError):
            return False
    return False


def busy(env: dict, own: int = 0) -> str:
    """Why the machine is not free now, or '' (drills, holds, heavy slots, the queue; the load is judged apart: loaded). own: the legs of this run in flight, each of which may hold a slot."""
    home = heavy_home(env)
    if (home / "batch-hold").exists():
        return "a batch hold"
    r = subprocess.run(["systemctl", "--user", "list-units", "--state=active", "--plain", "--no-legend", *(env.get("DRILL_UNITS") or UNITS).split()],
                       capture_output=True, text=True, timeout=30, env=env)
    if r.stdout.strip():
        return f"a drill runs ({r.stdout.split()[0]})"
    held = []
    for f in sorted((home / "locks").glob("heavy-*.lock")):
        with f.open("a") as h:
            try:
                fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                held.append(f.stem)
    if len(held) > int(env.get("ROLL_MAX_HELD", "0")) + own:
        return f"held: {', '.join(held)}"
    for t in (home / "queue").glob("*-*-*"):
        pid = t.name.rsplit("-", 1)[-1]
        if Path("/proc", pid).exists() and not (own and ours(pid)):
            return "a heavy job waits for a slot"
    return ""


def idle(env: dict) -> str:
    """Free for ROLL_IDLE_MIN minutes: '' or why not."""
    until = time.monotonic() + 60 * float(env.get("ROLL_IDLE_MIN", "10"))
    while True:
        why = busy(env) or loaded(env)
        if why or time.monotonic() >= until:
            return why
        time.sleep(min(30, max(0.1, until - time.monotonic())))


def git(repo: Path, *a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=600)


def clones(root: Path) -> list[Path]:
    return [d for d in sorted(root.iterdir()) if (d / ".git").exists() and not d.is_symlink()] if root.is_dir() else []


def guard(env: dict) -> None:
    """Nothing of a lane or of another release is in reach."""
    root = Path(env["DRILL_ROOT"])
    found = clones(root)
    if not found:
        raise Stop(f"{root} holds no clone (drill/rolling/README.md)")
    for d in found:
        if not (d / ".git").is_dir():
            raise Stop(f"{d} is a linked worktree: the rolling proof takes clones of its own only")
        if git(d, "status", "--porcelain", "--untracked-files=no").stdout.strip():
            raise Stop(f"{d} holds changed files: not touched")
    was = os.environ.get("DRILL_BENCH_ROOT")
    os.environ["DRILL_BENCH_ROOT"] = env["DRILL_BENCH_ROOT"]
    try:
        others = clean.other_release_paths(env["DRILL_RELEASE"])
    finally:
        os.environ.pop("DRILL_BENCH_ROOT") if was is None else os.environ.__setitem__("DRILL_BENCH_ROOT", was)
    if others:
        raise Stop(f"DRILL_BENCH_ROOT {env['DRILL_BENCH_ROOT']} holds another release's copies ({others[0].name}): the chain would delete them; give the rolling proof a scratch of its own")


def update(env: dict) -> str:
    """Every clone to its branch's head on origin, detached. Returns the lines of heads.txt (folder repository branch commit)."""
    wanted = dict(b.split("=", 1) for b in env.get("ROLL_BRANCHES", "").split())
    lines, root = [], Path(env["DRILL_ROOT"])
    try:
        held = clones_lock.hold(root, "the rolling proof") if (root / clones_lock.NAME).is_file() else None      # never under a running leg
    except clones_lock.Busy as e:
        raise Stop(str(e)) from None
    try:
        return _update(root, wanted, lines)
    finally:
        if held:
            held.close()


def _update(root: Path, wanted: dict, lines: list) -> str:
    for d in clones(root):
        r = git(d, "fetch", "-q", "--prune", "origin")
        if r.returncode:
            raise Stop(f"{d.name}: fetch failed: {r.stderr.strip()[-160:]}")
        names = [wanted[d.name]] if d.name in wanted else ["develop", "main"]
        branch = next((b for b in names if git(d, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{b}").returncode == 0), None)
        if not branch:
            raise Stop(f"{d.name}: origin has no branch {' or '.join(names)}")
        r = git(d, "checkout", "-q", "--detach", f"refs/remotes/origin/{branch}")
        if r.returncode:
            raise Stop(f"{d.name}: checkout of origin/{branch} failed: {r.stderr.strip()[-160:]}")
        lines.append(f"{d.name} {d.name} {branch} {git(d, 'rev-parse', 'HEAD').stdout.strip()}")
    return "\n".join(lines) + "\n"


def drop_kept(env: dict) -> None:
    """The heads moved: engine images and hot files of the build before are not read again (only in this proof's own folders)."""
    own = [Path(env[n]) for n in ("DRILL_ROOT", "DRILL_STATE", "DRILL_FW_HOME_RUPAKA", "DRILL_FW_HOME_APP1", "DRILL_FW_HOME_APP2", "DRILL_FW_HOME_PROOF") if env.get(n)]
    for f in run_id.kept(own):
        Path(f).unlink(missing_ok=True)


def order(stale: list[str], env: dict) -> list[str]:
    """The longest unproven first (never proven before all), but a producer before the legs that read what it makes."""
    last = {r["leg"]: r["time"] for r in legkeys.rows(env)}
    todo, out = sorted(stale, key=lambda leg: (last.get(leg, ""), legkeys.ORDER.index(leg))), []

    def put(leg):
        if leg not in out:
            for p in legkeys.upstream(leg):
                if p in todo:
                    put(p)
            out.append(leg)

    for leg in todo:
        put(leg)
    return out


def own_slot(raw: dict) -> dict:
    return {k: v for k, v in raw.items() if k not in ("HEAVY_DURING_DRILL", "HEAVY_SLOT_HELD", "HEAVY_SLOT")}


def leg_command(leg: str, release: str, env: dict, raw: dict) -> tuple[list[str], dict]:
    """``env`` is the legs' environment (read from), ``raw`` the run's own, which the child gets: chain.sh sources drill.env itself, and a second sourcing over a
    loaded environment would repeat MAVEN_OPTS and PYTHONPATH, so its keys would match no other run's."""
    chain = ["bash", str(HERE / "chain.sh"), "--release", release, "--keep-going", "--only", leg]
    child = own_slot(raw)
    if leg in SELF_SLOT:
        return chain, child
    return [str(heavy_home(env) / "heavy.sh"), *chain], {**child, "HEAVY_PRIORITY": "9", "HEAVY_TIMEOUT": f"{slot_min(leg, env)}m"}


def wave0(env: dict, raw: dict, release: str, heads: Path) -> None:
    seed = env.get("ROLL_M2_SEED")
    if not seed:
        raise Stop("wave0 must run (Tools or Rachana moved) and ROLL_M2_SEED is not set")
    m2, bench = Path(env["DRISHTI_LOCAL_MAVEN_REPO"]), Path(env["DRILL_BENCH_ROOT"])
    if bench.resolve() not in m2.resolve().parents:
        raise Stop(f"the Maven repository {m2} is not inside {bench}: not removed")
    clean.remove_tree(m2)                           # wave0 refuses a repository that holds our libraries already
    cmd = [str(heavy_home(env) / "heavy.sh"), env["DRISHTI_PYTHON"], str(HERE / "wave0.py"), "--release", release, "--shas", str(heads),
           "--from", env["DRILL_ROOT"], "--m2-seed", seed, "--gate-later", *(["--wheels", env["ROLL_WHEELS"]] if env.get("ROLL_WHEELS") else [])]
    if subprocess.run(cmd, env={**own_slot(raw), "HEAVY_PRIORITY": "9", "HEAVY_TIMEOUT": "40m"}).returncode:
        raise Stop("wave0 is red")


def starts_today(folder: Path) -> int:
    f, today = folder / "starts", time.strftime("%F")
    return sum(1 for x in f.read_text(encoding="utf-8").splitlines() if x.startswith(today)) if f.is_file() else 0


def status(folder: Path, verdict: str, lines: list[str]) -> None:
    text = "\n".join([f"{time.strftime('%F %T')} rolling proof: {verdict}", *lines]) + "\n"
    (folder / "status.txt").write_text(text, encoding="utf-8")
    print(text, end="", flush=True)


def startable(leg: str, stale: set, ran: list, running: dict) -> bool:
    """Beside other legs: every producer green (in this run, or not stale: green for its key), and no leg in flight it must be kept apart from."""
    return all(p in ran or p not in stale for p in legkeys.upstream(leg)) and not any(frozenset((leg, x)) in APART for x in running)


def read_mem_gb(meminfo: str) -> float:
    """MemAvailable in GB (the kernel's estimate of what a new process can take without swapping); a large number when it cannot be read."""
    try:
        for line in Path(meminfo).read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576
    except (OSError, ValueError, IndexError):
        pass
    return 1e9


def mem_available_gb() -> float:
    return read_mem_gb("/proc/meminfo")


#: GB of memory (RAM, not disk: run_id.PEAK and LEAVES are disk) a leg's processes hold at their peak: its servers' heaps, browsers and build JVMs.
#: Estimates; the drill ran app1, stores, the clean room and the upgrade proof at once on a 61 GB machine, so they stay well under that sum.
RAM_GB = {"app1": 16, "stores": 12, "cleanroom": 8, "upgrade": 12, "framework": 10, "cluster": 10, "homes": 6, "app2": 8}


def peak_gb(leg: str) -> int:
    """The memory a leg holds at its peak (RAM_GB), else 4."""
    return RAM_GB.get(leg, 4)


def roomy(leg: str, env: dict, young: list[str], avail: float | None = None) -> bool:
    """Beside other legs only: the memory free now covers this leg's peak, the peaks of the legs started in the last ROLL_YOUNG_MIN minutes (they have
    not taken theirs yet) and ROLL_MIN_MEM_GB left over for the machine (default 12)."""
    avail = mem_available_gb() if avail is None else avail
    return avail >= float(env.get("ROLL_MIN_MEM_GB") or 12) + peak_gb(leg) + sum(peak_gb(x) for x in young)


def run_legs(left: list[str], release: str, env: dict, raw: dict, folder: Path, logs: Path) -> tuple[list, list, list, str]:
    """The legs of ``left``, in its order, at most ROLL_PARALLEL in flight and their weights (weight) at most ROLL_MAX_WEIGHT: (green, red, not run, why it gave way)."""
    most = max(1, int(env.get("ROLL_PARALLEL") or 1))
    heavy_most = max(1, int(env.get("ROLL_MAX_WEIGHT") or 3))
    stale, left, ran, red, running, gave, halted = set(left), list(left), [], [], {}, "", False
    started: dict[str, float] = {}
    young_s = 60 * float(env.get("ROLL_YOUNG_MIN") or 10)

    def over() -> bool:
        return any(p.poll() is not None for p in running.values())

    def show() -> None:
        status(folder, f"running {', '.join(running)}", [f"green this run: {' '.join(ran) or 'none'}", f"red: {' '.join(red) or 'none'}", f"waiting: {' '.join(left) or 'none'}"])

    def reap(wait: bool) -> None:
        nonlocal halted
        while wait and running and not over():
            time.sleep(0.1)
        before = len(running)
        for leg, p in list(running.items()):
            if p.poll() is not None:
                del running[leg]
                (ran if p.returncode == 0 else red).append(leg)
                halted = halted or (p.returncode != 0 and leg in ("libs", "homes"))
        if 0 < len(running) < before:
            show()

    try:
        while True:
            reap(False)
            leg = None
            if not halted and len(running) < most:
                young = [x for x in running if time.time() - started.get(x, 0) < young_s]
                load = sum(weight(x, env) for x in running)
                leg = next((x for x in left if most == 1 or (startable(x, stale, ran, running)
                                                             and (not running or (load + weight(x, env) <= heavy_most and roomy(x, env, young))))), None)
            if leg:
                gave = settled(env, len(running), over)
                if not gave:
                    reap(False)
                    if halted:
                        continue
                    left.remove(leg)
                    cmd, child = leg_command(leg, release, env, raw)
                    child.update(DRILL_LOG_DIR=str(logs / "roll"), DRILL_NO_INDEXER_MASK="1")
                    running[leg] = subprocess.Popen(cmd, env=child)
                    started[leg] = time.time()
                    show()
                    continue
            if not running:
                return ran, red, left, gave
            reap(True)
    finally:
        for p in running.values():       # an error here: the legs in flight end by themselves first
            p.wait()


def proof(release: str, env: dict, raw: dict, folder: Path, legs: tuple) -> int:
    root = Path(env["DRILL_ROOT"])
    guard(env)
    why = idle(env)
    if why:
        print(f"rolling: not now: {why}")
        return 0
    before = (folder / "heads.txt").read_text(encoding="utf-8") if (folder / "heads.txt").is_file() else ""
    heads = update(env)
    if kit_digest() != LOADED and not os.environ.get(REEXEC):
        raise Again()
    (folder / "heads.txt").write_text(heads, encoding="utf-8")
    if heads != before:
        drop_kept(env)
    legkeys.reset()
    env["DRILL_TOOLS_PRINT"] = "\n".join(legkeys.tools(env))
    try:
        stale = legkeys.plan(list(legs), env)
        need0 = False
    except legkeys.KeyError_ as e:
        if "wave0" not in str(e):
            raise Stop(f"no plan: {e}") from e
        need0, stale = True, []
    if not need0 and not stale:
        status(folder, "all legs green for their keys, nothing run", [])
        return 0
    with (folder / "starts").open("a", encoding="utf-8") as f:
        f.write(time.strftime("%F %H:%M") + "\n")
    if need0:
        wave0(env, raw, release, folder / "heads.txt")
        legkeys.reset()
        stale = legkeys.plan(list(legs), env)
    r = subprocess.run([env["DRISHTI_PYTHON"], str(HERE / "gate0.py"), "--release", release, "--heads", str(folder / "heads.txt"), "--rolling", *(["--with-upgrade"] if "upgrade" in legs else [])], env=raw, capture_output=True, text=True, timeout=1800)
    (folder / "gate0.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        red = [x for x in r.stdout.splitlines() if x.startswith("gate0: FAIL")]
        status(folder, f"gate0 RED, no leg run ({len(red)} line(s), {folder / 'gate0.txt'})", red[:8])
        return 1
    logs = Path(env["DRILL_BENCH_ROOT"]) / "logs" / release / "drill"
    ran, red, left, gave = run_legs(order(stale, env), release, env, raw, folder, logs)
    out = folder / f"{env.get('DRILL_ROOM_RELEASE') or release}-rolling-{time.strftime('%F')}.md"
    ev = subprocess.run([env["DRISHTI_PYTHON"], str(HERE / "evidence.py"), "--logs", str(logs), "--root", str(root), "--store", str(legkeys.store(env)),
                         "--release", release, "--out", str(out)], env=raw, capture_output=True, text=True, timeout=600)
    verdict = "RED" if red else f"gave way ({gave})" if gave else "green"
    status(folder, verdict, [f"green this run: {' '.join(ran) or 'none'}", f"red: {' '.join(red) or 'none'} (logs {logs / 'roll'})",
                             f"not run: {' '.join(left) or 'none'}", f"evidence: {out if ev.returncode == 0 else 'not written: ' + ev.stderr.strip()[-160:]}"])
    return 1 if red else 0


def plan_only(release: str, env: dict, raw: dict, folder: Path, legs: tuple) -> int:
    """One tick without legs (by hand, to prove the set-up): the guard, the clones to the heads on origin, the legs the next run would take in its order,
    then gate0. It does not wait for an idle machine, runs no leg and no wave0, and is not counted as a start. rc 1 when gate0 is red."""
    guard(env)
    heads = update(env)
    if kit_digest() != LOADED and not os.environ.get(REEXEC):
        raise Again()
    (folder / "heads.txt").write_text(heads, encoding="utf-8")
    legkeys.reset()
    env["DRILL_TOOLS_PRINT"] = "\n".join(legkeys.tools(env))
    try:
        todo, first = order(legkeys.plan(list(legs), env), env), ""
    except legkeys.KeyError_ as e:
        if "wave0" not in str(e):
            raise Stop(f"no plan: {e}") from e
        todo, first = [], "wave0 first (Tools or Rachana moved), then the plan by key"
    r = subprocess.run([env["DRISHTI_PYTHON"], str(HERE / "gate0.py"), "--release", release, "--heads", str(folder / "heads.txt"), "--rolling", *(["--with-upgrade"] if "upgrade" in legs else [])], env=raw, capture_output=True, text=True, timeout=1800)
    (folder / "gate0.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    red = [x for x in r.stdout.splitlines() if x.startswith("gate0: FAIL")]
    status(folder, f"plan only (no leg run): gate0 {'RED, ' + str(len(red)) + ' line(s)' if r.returncode else 'green'}",
           [f"heads: {len(heads.splitlines())} clone(s) ({folder / 'heads.txt'})", f"next run: {first or ' '.join(todo) or 'nothing: every leg green for its key'}",
            f"gate0: {folder / 'gate0.txt'}", *red[:8]])
    return 1 if r.returncode else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--release", required=True, help="the label of the rolling folders, e.g. s15roll")
    ap.add_argument("--with-upgrade", action="store_true", help="also leg upgrade: a copy of the owner's stack is started (never by the timer's unit)")
    ap.add_argument("--plan", action="store_true", help="one tick by hand: clones to the heads, the plan by key and gate0; no leg is run")
    a = ap.parse_args(argv)
    try:
        env = legkeys.load_env(a.release, dict(os.environ))
    except legkeys.KeyError_ as e:
        print(f"rolling: {e}", file=sys.stderr)
        return 3
    owner = env.get("DRILL_OWNER_DIR", "")
    if owner not in ("", "none") and os.path.isdir(owner) and os.access(owner, os.R_OK | os.X_OK):
        print(f"rolling: the owner's folder {owner} is open to this run: start it with InaccessiblePaths (drill/rolling/README.md)", file=sys.stderr)
        return 3
    if time.strftime("%F") < env.get("ROLL_NOT_BEFORE", "") and not a.plan:
        return 0
    folder = Path(env["DRILL_BENCH_ROOT"]) / "rolling"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        return locked(a, env, folder)
    except Again:
        os.environ[REEXEC] = "1"                 # the lock is let go here; the new code takes it again
        os.execv(sys.executable, [sys.executable, "-B", str(Path(__file__).resolve()), *argv])


def locked(a, env: dict, folder: Path) -> int:
    with (folder / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("rolling: a run is going on")
            return 0
        if a.plan:
            try:
                return plan_only(a.release, env, dict(os.environ), folder, (*LEGS, *ASKED) if a.with_upgrade else LEGS)
            except (Stop, legkeys.KeyError_, OSError, KeyError, subprocess.TimeoutExpired) as e:
                status(folder, f"STOPPED: {e}", [])
                return 1
        if starts_today(folder) >= int(env.get("ROLL_MAX_PER_DAY", "2")):
            return 0
        try:
            return proof(a.release, env, dict(os.environ), folder, (*LEGS, *ASKED) if a.with_upgrade else LEGS)
        except (Stop, legkeys.KeyError_, OSError, KeyError, subprocess.TimeoutExpired) as e:
            status(folder, f"STOPPED: {e}", [])
            return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
