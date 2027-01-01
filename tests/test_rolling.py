# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/rolling.py, the rolling proof (release process R6): when it starts, what it may touch, the order of the legs, its slots and its status file.
Stand-ins for systemctl, heavy.sh, gate0 and the legs: no Maven, no JVM, no slot of the machine."""
import fcntl
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import legkeys as L  # noqa: E402
import rolling as R  # noqa: E402
import run_id  # noqa: E402


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def put(f: Path, text: str) -> Path:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    f.chmod(0o755)
    return f


def clone_of_new_origin(tmp_path: Path, to: Path, branch="develop") -> Path:
    src = tmp_path / "origins" / to.name
    src.mkdir(parents=True)
    git(src, "init", "-q", "-b", branch)
    put(src / ".gitignore", "/lib/\n")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "x")
    subprocess.run(["git", "clone", "-q", str(src), str(to)], check=True, capture_output=True)
    return src


def units_env(tmp_path, units=""):
    put(tmp_path / "bin" / "systemctl", f"#!/usr/bin/env bash\necho -n '{units}'\n")
    return {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HEAVY_HOME": str(tmp_path / "heavy"), "ROLL_IDLE_MIN": "0", "ROLL_MAX_LOAD": "100000", "ROLL_LOAD_WAIT_MIN": "0"}



@pytest.fixture(autouse=True)
def roomy_machine(monkeypatch):
    """The leg-order tests do not depend on this machine's free memory (the memory gate has its own test)."""
    import rolling as R
    monkeypatch.setattr(R, "mem_available_gb", lambda: 1e9)


def test_busy_names_a_drill_a_hold_a_held_slot_and_a_waiting_job(tmp_path):
    env = units_env(tmp_path)
    assert R.busy(env) == ""
    assert "drishti-drill.service" in R.busy(units_env(tmp_path, "drishti-drill.service x"))
    env = units_env(tmp_path)
    lock = put(tmp_path / "heavy" / "locks" / "heavy-1.lock", "")
    with lock.open("a") as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        assert R.busy(env) == "held: heavy-1" and R.busy({**env, "ROLL_MAX_HELD": "1"}) == ""
    ticket = put(tmp_path / "heavy" / "queue" / f"5-1-{os.getpid()}", "")
    assert "waits" in R.busy(env)
    ticket.unlink()
    put(tmp_path / "heavy" / "batch-hold", "")
    assert R.busy(env) == "a batch hold"


def test_a_loaded_machine_is_not_free(tmp_path):
    env = units_env(tmp_path)
    env.pop("ROLL_MAX_LOAD")
    env["DRILL_LOADAVG"] = str(put(tmp_path / "loadavg", f"{os.cpu_count()}.0 1 1\n"))
    assert "the load is" in R.loaded(env) and "the load is" in R.settled(env) and "the load is" in R.idle(env)
    put(tmp_path / "loadavg", "0.1 1 1\n")
    assert R.loaded(env) == "" and R.settled(env) == ""


def test_a_leg_is_one_slot_and_a_leg_that_takes_its_own_is_not_wrapped(tmp_path):
    env = {"HEAVY_HOME": str(tmp_path), "HEAVY_DURING_DRILL": "1", "HEAVY_SLOT_HELD": "7"}
    cmd, child = R.leg_command("framework", "r", env, env)
    assert cmd[0] == str(tmp_path / "heavy.sh") and cmd[-2:] == ["--only", "framework"] and child["HEAVY_TIMEOUT"] == "160m" and child["HEAVY_PRIORITY"] == "9"
    assert "HEAVY_DURING_DRILL" not in child and "HEAVY_SLOT_HELD" not in child
    for leg in ("cleanroom", "upgrade", "extras"):
        cmd, child = R.leg_command(leg, "r", env, env)
        assert cmd[0] == "bash" and "HEAVY_TIMEOUT" not in child


def test_it_refuses_a_worktree_a_changed_clone_and_another_releases_scratch(tmp_path):
    root, bench = tmp_path / "root", tmp_path / "b"
    src = clone_of_new_origin(tmp_path, root / "drishti")
    bench.mkdir()
    env = {"DRILL_ROOT": str(root), "DRILL_BENCH_ROOT": str(bench), "DRILL_RELEASE": "s15roll"}
    R.guard(env)
    (bench / "drill-s14-m2").mkdir()
    with pytest.raises(R.Stop, match="another release"):
        R.guard(env)
    (bench / "drill-s14-m2").rmdir()
    put(root / "drishti" / ".gitignore", "changed\n")
    with pytest.raises(R.Stop, match="changed files"):
        R.guard(env)
    git(root / "drishti", "checkout", "-q", ".gitignore")
    git(src, "worktree", "add", "-q", "--detach", str(root / "drishti-lake"))
    with pytest.raises(R.Stop, match="linked worktree"):
        R.guard(env)


def test_the_clones_go_to_develops_head_on_origin_else_main(tmp_path):
    root = tmp_path / "root"
    a = clone_of_new_origin(tmp_path, root / "drishti")
    clone_of_new_origin(tmp_path, root / "drishti-lake", "main")
    git(a, "commit", "-q", "--allow-empty", "-m", "more")
    heads = [x.split() for x in R.update({"DRILL_ROOT": str(root)}).splitlines()]
    assert [(x[0], x[2]) for x in heads] == [("drishti", "develop"), ("drishti-lake", "main")] and heads[0][3] == git(a, "rev-parse", "HEAD")


def test_the_longest_unproven_leg_runs_first_and_a_producer_before_its_readers(tmp_path):
    env = {"DRILL_EVIDENCE": str(tmp_path / "legs.tsv")}
    host = __import__("socket").gethostname()
    put(tmp_path / "legs.tsv", "".join(f"2027-01-0{d}\t{host}\t{leg}\tk\td\t0\t1\tl\tr\n" for leg, d in (("extras", 1), ("cleanroom", 3), ("app1", 2))))
    assert R.order(["app1", "extras", "cleanroom"], env) == ["extras", "app1", "cleanroom"]
    assert R.order(["upgrade", "cleanroom"], env) == ["cleanroom", "upgrade"]          # never proven, yet its producer is first


def rolling_world(tmp_path):
    """A copy of the kit with stand-in legs, one clone of a local origin, a site file and stand-ins for heavy.sh, systemctl and gate0."""
    kit = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", kit / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    put(kit / "quick.py", "import sys\n")
    ran, slots = tmp_path / "ran", tmp_path / "slots"
    for leg in (*run_id.LEGS, *run_id.SIDE_LEGS):
        more = 'mkdir -p "$DRILL_ROOM_DIR"\n' if leg == "cleanroom" else ""
        head = "# makes: DRILL_ROOM_DIR\n" if leg == "cleanroom" else ': "$DRILL_ROOM_DIR"\n' if leg == "upgrade" else ""
        put(kit / "drill" / "legs" / f"{leg}.sh", f'#!/usr/bin/env bash\n{head}{more}echo {leg} >> "{ran}"\n[ ! -e "{tmp_path}/red-{leg}" ]\n')
    put(kit / "drill" / "gate0.py", f"import os, sys\nsys.exit(1 if os.path.exists({str(tmp_path / 'red-gate')!r}) and not print('gate0: FAIL row: why') else 0)\n")
    src = clone_of_new_origin(tmp_path, tmp_path / "lanes" / "drill-t1" / "drishti")
    put(tmp_path / "heavy" / "heavy.sh", f'#!/usr/bin/env bash\necho "${{@: -1}} $HEAVY_PRIORITY ${{HEAVY_DURING_DRILL:-unset}}" >> "{slots}"\nexec "$@"\n')
    site = put(tmp_path / "site.env", f"DRILL_BENCH_ROOT={tmp_path}/b\nDRILL_LANES_ROOT={tmp_path}/lanes\nDRILL_PLATFORM_ROOT={tmp_path}/p\nDRISHTI_PYTHON={sys.executable}\n"
                                      f"DRILL_APP1_HOME={tmp_path}/lanes/drill-t1/drishti-banking\nDRILL_APP2_HOME=/x/a2\nDRILL_APP2_ENGINE_BUILD=/x/t\nDRILL_API_VERSION=0.0.0\n"
                                      "export HEAVY_DURING_DRILL=1\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_", "HEAVY_", "ROLL_"))}
    env.update(units_env(tmp_path), DRILL_SITE_ENV=str(site), TMPDIR=str(tmp_path), HOME=str(tmp_path), DRILL_STOP_FREE_GB="0", DRILL_START_MIN_FREE_GB="0", DRILL_CLEAN="0",
               DRILL_JAVA_HOME=os.environ.get("DRILL_JAVA_HOME", "/usr/lib/jvm/java-25-openjdk-amd64"),
               **{f"DRILL_LEG_FREE_GB_{x}": "0" for x in (*run_id.LEGS, *run_id.SIDE_LEGS)})
    run = lambda *args, **more: subprocess.run([sys.executable, "-B", str(kit / "drill" / "rolling.py"), "--release", "t1", *args], capture_output=True, text=True, env={**env, **more}, timeout=180)
    return src, run, ran, slots, tmp_path / "b" / "rolling"


def test_a_run_proves_the_stale_legs_one_slot_each_and_the_next_has_nothing_to_do(tmp_path):
    src, run, ran, slots, folder = rolling_world(tmp_path)
    r = run()
    status = (folder / "status.txt").read_text()
    assert r.returncode == 0 and "rolling proof: green" in status, r.stdout + r.stderr
    legs = ran.read_text().split()
    assert sorted(legs) == sorted((*run_id.LEGS, "cleanroom"))          # never the copy of the owner's stack unasked
    taken = [x.split() for x in slots.read_text().splitlines()]
    assert {x[0] for x in taken} == set(run_id.LEGS) - {"extras"} and {(x[1], x[2]) for x in taken} == {("9", "unset")}
    assert list(folder.glob("t1-rolling-*.md")) and len(status.splitlines()) <= 8
    ran.unlink()
    r = run()
    assert r.returncode == 0 and not ran.exists() and "nothing run" in r.stdout and len((folder / "starts").read_text().splitlines()) == 1, r.stdout + r.stderr
    r = run("--with-upgrade")
    assert r.returncode == 0 and ran.read_text().split() == ["upgrade"], r.stdout + r.stderr


def test_it_starts_at_most_twice_a_day_not_before_its_date_and_not_on_a_busy_machine(tmp_path):
    _, run, ran, _, folder = rolling_world(tmp_path)
    assert run(ROLL_NOT_BEFORE="2999-01-01").returncode == 0 and not ran.exists()
    put(tmp_path / "heavy" / "batch-hold", "")
    r = run()
    assert r.returncode == 0 and "not now: a batch hold" in r.stdout and not ran.exists()
    (tmp_path / "heavy" / "batch-hold").unlink()
    put(folder / "starts", f"{time.strftime('%F')} 00:01\n{time.strftime('%F')} 00:02\n")
    assert run().returncode == 0 and not ran.exists()


def test_a_red_gate_runs_no_leg_and_a_red_libs_stops_the_run(tmp_path):
    _, run, ran, _, folder = rolling_world(tmp_path)
    put(tmp_path / "red-gate", "")
    r = run()
    assert r.returncode == 1 and "gate0 RED" in (folder / "status.txt").read_text() and not ran.exists(), r.stdout + r.stderr
    (tmp_path / "red-gate").unlink()
    put(tmp_path / "red-libs", "")
    r = run()
    status = (folder / "status.txt").read_text()
    assert r.returncode == 1 and "rolling proof: RED" in status and "red: libs" in status, r.stdout + r.stderr
    after = ran.read_text().split()
    assert after[-1] == "libs" and "framework" not in after


def test_a_tick_by_hand_plans_and_gates_but_runs_no_leg_and_counts_no_start(tmp_path):
    _, run, ran, _, folder = rolling_world(tmp_path)
    put(folder / "starts", f"{time.strftime('%F')} 00:01\n{time.strftime('%F')} 00:02\n")      # the day's starts are spent: a tick by hand still runs
    put(tmp_path / "heavy" / "batch-hold", "")                                                 # and does not wait for a free machine
    r = run("--plan", ROLL_NOT_BEFORE="2999-01-01")
    status = (folder / "status.txt").read_text()
    assert r.returncode == 0 and "plan only (no leg run): gate0 green" in status and "next run: " in status and not ran.exists(), r.stdout + r.stderr
    assert "libs" in status.split("next run: ")[1].splitlines()[0] and (folder / "heads.txt").read_text().startswith("drishti drishti develop ")
    assert len((folder / "starts").read_text().splitlines()) == 2
    put(tmp_path / "red-gate", "")
    r = run("--plan")
    assert r.returncode == 1 and "gate0 RED, 1 line(s)" in (folder / "status.txt").read_text() and not ran.exists()


def side_by_side(tmp_path, monkeypatch, legs, n, red=(), seconds=0.6, **env):
    """run_legs with fake leg commands: (result, the (start|end, leg) events in the order they happened)."""
    events = tmp_path / "events"
    events.write_text("")

    def command(leg, release, env, raw):
        return ["bash", "-c", f"echo start {leg} >> '{events}'; sleep {seconds}; echo end {leg} >> '{events}'; exit {int(leg in red)}"], {"PATH": os.environ["PATH"]}

    monkeypatch.setattr(R, "leg_command", command)
    env = {**units_env(tmp_path), "ROLL_PARALLEL": str(n), **env}
    out = R.run_legs(list(legs), "r", env, {}, tmp_path, tmp_path / "logs")
    return out, [tuple(x.split()) for x in events.read_text().splitlines()]


def most_at_once(events):
    now = top = 0
    for what, _ in events:
        now += 1 if what == "start" else -1
        top = max(top, now)
    return top


def test_one_leg_at_a_time_is_the_default_and_a_red_reader_does_not_hold_the_others(tmp_path, monkeypatch):
    legs = ["libs", "events", "framework", "stores"]
    (ran, red, left, gave), ev = side_by_side(tmp_path, monkeypatch, legs, 1, red=("events",), seconds=0.05)
    assert ev == [(w, x) for x in legs for w in ("start", "end")] and (ran, red, left, gave) == (["libs", "framework", "stores"], ["events"], [], "")


def test_two_legs_at_most_and_a_leg_only_after_its_producers(tmp_path, monkeypatch):
    legs = ["libs", "extras", "events", "framework", "homes", "stores"]
    (ran, red, left, _), ev = side_by_side(tmp_path, monkeypatch, legs, 2)
    assert most_at_once(ev) == 2 and sorted(ran) == sorted(legs) and not red and not left
    at = {e: i for i, e in enumerate(ev)}
    for reader, producer in (("events", "libs"), ("framework", "libs"), ("homes", "framework"), ("stores", "framework")):
        assert at["end", producer] < at["start", reader]
    assert at["end", "extras"] < at["start", "framework"]          # kept apart


def test_a_producer_green_for_its_key_holds_nothing_and_a_red_one_keeps_its_readers_back(tmp_path, monkeypatch):
    (ran, red, left, _), ev = side_by_side(tmp_path, monkeypatch, ["events", "stores"], 2, seconds=0.3)
    assert most_at_once(ev) == 2 and sorted(ran) == ["events", "stores"]
    (ran, red, left, _), ev = side_by_side(tmp_path, monkeypatch, ["framework", "stores", "events"], 2, red=("framework",), seconds=0.1)
    assert (ran, red, left) == (["events"], ["framework"], ["stores"]) and ("start", "stores") not in ev


def test_the_legs_parallel_sh_keeps_apart_never_overlap_and_app1_may_run_beside_stores(tmp_path, monkeypatch):
    for pair in (("on", "containment"), ("p1b", "ai"), ("app1", "app2")):
        _, ev = side_by_side(tmp_path, monkeypatch, pair, 2, seconds=0.2)
        assert most_at_once(ev) == 1, pair
    _, ev = side_by_side(tmp_path, monkeypatch, ["app1", "stores"], 2, seconds=0.3)
    assert most_at_once(ev) == 2


def most_weight_at_once(events, weight):
    now = top = 0
    for what, leg in events:
        now += weight(leg) if what == "start" else -weight(leg)
        top = max(top, now)
    return top


def test_framework_app1_and_the_clean_rooms_build_weigh_two_and_no_more_than_three_are_in_flight(tmp_path, monkeypatch):
    room = tmp_path / "room"
    room.mkdir()
    assert [R.weight(x, {"DRILL_ROOM_DIR": str(room)}) for x in ("framework", "app1", "cleanroom", "stores", "events")] == [2, 2, 2, 1, 1]
    legs = ["app1", "stores", "cleanroom", "events"]
    _, ev = side_by_side(tmp_path, monkeypatch, legs, 3, seconds=0.3, DRILL_ROOM_DIR=str(room))
    assert most_weight_at_once(ev, lambda x: R.weight(x, {"DRILL_ROOM_DIR": str(room)})) <= 3 and len(ev) == 8
    at = {e: i for i, e in enumerate(ev)}
    assert at["end", "app1"] < at["start", "cleanroom"], "app1 and the clean room's build never at once (2 + 2)"
    _, ev = side_by_side(tmp_path, monkeypatch, ["stores", "events", "modules", "rupaka"], 3, seconds=0.3, ROLL_MAX_WEIGHT="2")
    assert most_at_once(ev) == 2, "ROLL_MAX_WEIGHT sets the sum"


def test_a_phase_file_left_by_an_earlier_run_never_lightens_the_clean_room(tmp_path, monkeypatch):
    room = tmp_path / "room"
    room.mkdir()
    (room / "rehearse.phase").write_text("install\n")     # the last run's, before room.py empties the room
    assert R.weight("cleanroom", {"DRILL_ROOM_DIR": str(room)}) == 2
    _, ev = side_by_side(tmp_path, monkeypatch, ["app1", "cleanroom"], 3, seconds=0.3, DRILL_ROOM_DIR=str(room))
    assert most_at_once(ev) == 1, "app1 and the clean room never at once (2 + 2)"


def test_the_clean_room_weighs_two_through_after_publish_whose_fresh_start_builds_again(tmp_path, monkeypatch):
    import types
    from release import after_publish, rehearse, steps
    seen = []
    env = {"DRILL_ROOM_DIR": str(tmp_path)}
    monkeypatch.setattr(steps, "dry_run", lambda *a, **k: seen.append(R.weight("cleanroom", env)) or 0)
    monkeypatch.setattr(after_publish, "run", lambda *a, **k: seen.append(R.weight("cleanroom", env)) or 0)
    monkeypatch.setattr(steps, "journal", lambda *a, **k: None)
    assert rehearse.rehearse(types.SimpleNamespace(work_dir=tmp_path), "shas", None, "r", say=lambda *_: None) == 0
    assert seen == [2, 2]


def test_a_red_libs_stops_further_starts_and_the_leg_in_flight_is_waited_for(tmp_path, monkeypatch):
    (ran, red, left, _), ev = side_by_side(tmp_path, monkeypatch, ["libs", "cleanroom", "extras", "upgrade"], 2, red=("libs",), seconds=0.4)
    assert red == ["libs"] and ran == ["cleanroom"] and left == ["extras", "upgrade"] and ("end", "cleanroom") in ev and len(ev) == 4


def test_the_slots_and_tickets_of_its_own_legs_do_not_make_the_machine_busy(tmp_path):
    env = units_env(tmp_path)
    with put(tmp_path / "heavy" / "locks" / "heavy-1.lock", "").open("a") as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        assert R.busy(env) == "held: heavy-1" and R.busy(env, 1) == ""
    put(tmp_path / "heavy" / "queue" / f"5-1-{os.getpid()}", "")
    assert "waits" in R.busy(env) and R.busy(env, 1) == ""


def test_a_run_whose_update_moved_the_kit_starts_again_on_it_once(tmp_path, monkeypatch):
    import rolling as R
    (tmp_path / "a.py").write_text("x = 1\n")
    before = R.kit_digest(tmp_path)
    assert R.kit_digest(tmp_path) == before
    (tmp_path / "a.py").write_text("x = 2\n")
    assert R.kit_digest(tmp_path) != before
    calls = []
    monkeypatch.setattr(R, "locked", lambda a, env, folder: (_ for _ in ()).throw(R.Again()))
    monkeypatch.setattr(R.os, "execv", lambda exe, args: calls.append(args) or 0)
    monkeypatch.setattr(R.legkeys, "load_env", lambda release, env: {"DRILL_BENCH_ROOT": str(tmp_path), "DRILL_OWNER_DIR": "none"})
    monkeypatch.setenv(R.REEXEC, "")
    monkeypatch.delenv(R.REEXEC)
    R.main(["--release", "x"])
    assert calls and calls[0][-2:] == ["--release", "x"] and R.os.environ[R.REEXEC] == "1"


def test_the_clean_rooms_release_commands_share_the_clones_their_own_leg_holds(tmp_path, monkeypatch):
    import types
    import clones_lock
    import room
    from release import cli
    root = tmp_path / "drill"
    root.mkdir()
    note = clones_lock.note(root, "r")
    s = types.SimpleNamespace(sources=str(root))
    monkeypatch.delenv("DRILL_CLONES_HELD", raising=False)
    with note.open("a") as leg:
        fcntl.flock(leg, fcntl.LOCK_SH)                        # as chain.sh holds it while the leg runs
        with pytest.raises(cli.st.ReleaseError):
            cli.guard_sources(s, "lists")                      # a release from outside still refuses
        monkeypatch.setenv("DRILL_CLONES_HELD", room.clean_env({"DRILL_ROOT": str(root)})["DRILL_CLONES_HELD"])
        for command in ("lists", "rehearse"):
            cli.guard_sources(s, command).close()
        with pytest.raises(cli.st.ReleaseError):
            cli.guard_sources(s, "publish")
    with cli.guard_sources(s, "rehearse"), pytest.raises(clones_lock.Busy):
        clones_lock.hold(root, "the rolling proof")            # still no moving the clones under it


def test_the_status_file_names_every_leg_in_flight(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(R, "status", lambda folder, verdict, lines: seen.append(verdict))
    side_by_side(tmp_path, monkeypatch, ["libs", "extras"], 2, seconds=0.3)
    assert seen[:2] == ["running libs", "running libs, extras"]


def test_a_leg_starts_beside_others_only_when_memory_covers_its_peak_and_the_young_legs_peaks(tmp_path):
    import rolling as R
    (tmp_path / "meminfo").write_text("MemTotal: 64000000 kB\nMemAvailable:   41943040 kB\n")
    assert round(R.read_mem_gb(str(tmp_path / "meminfo"))) == 40
    assert R.read_mem_gb(str(tmp_path / "none")) > 1000                     # unreadable: no gate
    assert R.peak_gb("stores") == 12 and R.peak_gb("libs") == 4                  # memory, not run_id's disk figures
    env = {"ROLL_MIN_MEM_GB": "12"}
    assert R.roomy("stores", env, [], avail=40)                                    # app1 in flight for a while: 12 + 12 <= 40
    assert R.roomy("stores", env, ["app1"], avail=40)                              # app1 just started: 12 + 12 + 16 = 40
    assert not R.roomy("stores", env, ["app1", "libs"], avail=40)
    assert not R.roomy("app1", env, [], avail=20)                                  # 12 + 16 > 20
