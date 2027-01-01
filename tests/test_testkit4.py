# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Test-kit review (i11, 2026-12-15): heavy.sh (re-entrant, fair queue, disk guard), the disk guard and clean-up of the chain (drill/clean.py), the cluster leg's
command-line ports, the chain's resume and rc recording. Pure Python and bash: no Maven, no server, no network."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEAVY = ROOT / "drill" / "heavy.sh"
CLEAN = ROOT / "drill" / "clean.py"
sys.path.insert(0, str(ROOT / "drill"))
import clean  # noqa: E402


def heavy(tmp_path, *cmd, env=None, timeout=60):
    e = {**os.environ, "HEAVY_HOME": str(tmp_path / "hv"), "HEAVY_DURING_DRILL": "1", "HEAVY_POLL": "1", "HEAVY_DISK_PATH": str(tmp_path), "HEAVY_MIN_FREE_GB": "0",
         "HEAVY_STOP_FREE_GB": "0", "HOME": str(tmp_path), **(env or {})}
    return subprocess.run(["bash", str(HEAVY), *cmd], capture_output=True, text=True, env=e, timeout=timeout)


# ------------------------------------------------------------------------------------------------------------------- heavy.sh
def test_a_heavy_job_inside_a_heavy_job_runs_under_the_slot_it_already_holds(tmp_path):
    """B03: drill.sh started inside a heavy.sh job waited for, and was refused by, its own slot (three slots, all held: the nested call must not wait)."""
    inner = f"bash {HEAVY} echo nested-ran"
    r = heavy(tmp_path, "bash", "-c", inner, env={"HEAVY_SLOTS": "1"}, timeout=30)
    assert r.returncode == 0 and "nested-ran" in r.stdout, r.stdout + r.stderr
    assert r.stderr.count("slot 1 taken") == 1                       # one slot taken, the nested call took none


def test_a_forged_slot_marker_that_is_not_an_ancestor_is_ignored(tmp_path):
    r = heavy(tmp_path, "echo", "ran", env={"HEAVY_SLOT_HELD": "1"})
    assert r.returncode == 0 and "slot 1 taken" in r.stderr


def test_heavy_refuses_to_start_under_the_free_space_floor_and_stops_a_job_under_the_stop_floor(tmp_path):
    r = heavy(tmp_path, "echo", "x", env={"HEAVY_MIN_FREE_GB": "100000000"})
    assert r.returncode == 28 and "REFUSED" in r.stderr and "x" not in r.stdout
    t0 = time.time()
    r = heavy(tmp_path, "sleep", "40", env={"HEAVY_STOP_FREE_GB": "100000000", "HEAVY_DISK_POLL": "1"})
    assert r.returncode == 28 and "DISK GUARD" in r.stderr and time.time() - t0 < 30
    assert "df at start" in r.stderr and "df at end" in r.stderr


def test_the_oldest_waiting_job_takes_the_next_free_slot(tmp_path):
    """B03: jobs polled for a free slot at random, so a batch runner starved behind lane jobs; the queue is FIFO within a priority."""
    out = tmp_path / "order.txt"
    e = {**os.environ, "HEAVY_HOME": str(tmp_path / "hv"), "HEAVY_DURING_DRILL": "1", "HEAVY_POLL": "1", "HEAVY_DISK_PATH": str(tmp_path), "HEAVY_MIN_FREE_GB": "0",
         "HEAVY_STOP_FREE_GB": "0", "HOME": str(tmp_path), "HEAVY_SLOTS": "1"}
    holder = subprocess.Popen(["bash", str(HEAVY), "sleep", "4"], env=e, stderr=subprocess.DEVNULL)
    time.sleep(1)
    waiters = []
    for name in ("first", "second", "third"):
        waiters.append(subprocess.Popen(["bash", str(HEAVY), "bash", "-c", f"echo {name} >> {out}; sleep 0.3"], env=e, stderr=subprocess.DEVNULL))
        time.sleep(0.5)
    for w in waiters + [holder]:
        w.wait(timeout=60)
    assert out.read_text().split() == ["first", "second", "third"]


def test_a_higher_priority_job_goes_before_older_waiting_ones(tmp_path):
    out = tmp_path / "order.txt"
    e = {**os.environ, "HEAVY_HOME": str(tmp_path / "hv"), "HEAVY_DURING_DRILL": "1", "HEAVY_POLL": "1", "HEAVY_DISK_PATH": str(tmp_path), "HEAVY_MIN_FREE_GB": "0",
         "HEAVY_STOP_FREE_GB": "0", "HOME": str(tmp_path), "HEAVY_SLOTS": "1"}
    holder = subprocess.Popen(["bash", str(HEAVY), "sleep", "4"], env=e, stderr=subprocess.DEVNULL)
    time.sleep(1)
    lane = subprocess.Popen(["bash", str(HEAVY), "bash", "-c", f"echo lane >> {out}"], env=e, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    batch = subprocess.Popen(["bash", str(HEAVY), "bash", "-c", f"echo batch >> {out}"], env={**e, "HEAVY_PRIORITY": "1"}, stderr=subprocess.DEVNULL)
    for w in (lane, batch, holder):
        w.wait(timeout=60)
    assert out.read_text().split() == ["batch", "lane"]


def test_a_dead_waiters_ticket_does_not_block_the_queue(tmp_path):
    q = tmp_path / "hv" / "queue"
    q.mkdir(parents=True)
    (q / "1-0000000000000000001-999999").write_text("999999 ghost\n")
    r = heavy(tmp_path, "echo", "ran", timeout=30)
    assert r.returncode == 0 and "ran" in r.stdout


def test_the_slot_owner_file_names_the_holder_while_the_job_runs(tmp_path):
    r = heavy(tmp_path, "bash", "-c", f"cat {tmp_path}/hv/locks/heavy-1.owner")
    assert r.returncode == 0 and r.stdout.split()[0].isdigit()
    assert not (tmp_path / "hv" / "locks" / "heavy-1.owner").exists()          # removed with the slot


# ------------------------------------------------------------------------------------------------------------------- clean.py
def test_clean_removes_a_read_only_tree_inside_the_roots_and_refuses_anything_else(tmp_path, monkeypatch):
    root = tmp_path / "scratch" / "bench"
    home = root / "drill-t1-home-app1"
    (home / "sdk" / "lib").mkdir(parents=True)
    (home / "sdk" / "lib" / "a.jar").write_text("x")
    os.chmod(home / "sdk" / "lib" / "a.jar", 0o444)
    os.chmod(home / "sdk" / "lib", 0o555)
    roots = [root.resolve()]
    assert clean.remove(home, roots) >= 0 and not home.exists()
    outside = tmp_path / "elsewhere" / "keep"
    outside.mkdir(parents=True)
    assert clean.remove(outside, roots) == 0 and outside.exists()
    assert clean.remove(root, roots) == 0 and root.exists()                    # a root itself is never deleted
    assert not clean.safe(Path.home(), [Path.home().parent])


def test_clean_leg_deletes_what_the_leg_made_when_the_chain_environment_names_it(tmp_path):
    b = tmp_path / "scratch" / "bench"
    for n in ("drill-t1-home-app1", "drill-t1-state/app1", "drill-t1-state/m2/app1", "drill-t1-home-proof", "drill-t1-state/envs-p1b", "lake-cache-app1/abc",
              "../../lanes/d/drishti-banking/tests/it/target"):
        (b / n).mkdir(parents=True)
        (b / n / "f").write_text("x")
    (b / "drill-t1-state" / "app1" / "x.log").write_text("log")
    env = {**os.environ, "DRILL_BENCH_ROOT": str(b), "DRILL_LANES_ROOT": str(tmp_path / "lanes"), "DRILL_STATE": str(b / "drill-t1-state"), "DRILL_ROOT": str(tmp_path / "lanes" / "d"),
           "DRILL_FW_HOME_APP1": str(b / "drill-t1-home-app1"), "DRILL_APP1_STATE": str(b / "drill-t1-state" / "app1"), "DRILL_APP1_M2": str(b / "drill-t1-state" / "m2" / "app1"),
           "DRILL_APP1_LAKE_CACHE": str(b / "lake-cache-app1"), "DRILL_APP1_HOME": str(tmp_path / "lanes" / "d" / "drishti-banking"),
           "DRILL_FW_HOME_PROOF": str(b / "drill-t1-home-proof")}
    r = subprocess.run([sys.executable, str(CLEAN), "leg", "app1"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert not (b / "drill-t1-home-app1").exists() and not (b / "drill-t1-state" / "m2" / "app1").exists() and not (b / "drill-t1-state" / "app1").exists()
    assert not (b / "lake-cache-app1").exists()                                # the home's lake cache goes with its home: no entry outlives it
    assert (b / "drill-t1-home-proof").exists() and (b / "drill-t1-state" / "envs-p1b").exists()      # another leg's, not this one's
    it = tmp_path / "lanes" / "d" / "drishti-banking" / "tests" / "it"
    assert it.is_dir() and not (it / "target").exists(), r.stdout             # what the build of tests/it left goes; its sources stay
    r = subprocess.run([sys.executable, str(CLEAN), "leg", "cluster"], capture_output=True, text=True, env={**env, "DRILL_CLEAN": "0"})
    assert "nothing deleted" in r.stdout and (b / "drill-t1-home-proof").exists()


def test_clean_others_keeps_only_the_named_release(tmp_path):
    b = tmp_path / "scratch" / "bench"
    for n in ("drill-t1-home-app1", "drill-t1-m2", "drill-t2-home-app1", "drill-t2-m2", "drill-t2-state", "lake-cache"):
        (b / n).mkdir(parents=True)
    env = {**os.environ, "DRILL_BENCH_ROOT": str(b)}
    subprocess.run([sys.executable, str(CLEAN), "others", "--release", "t2"], check=True, capture_output=True, env=env)
    assert sorted(p.name for p in b.iterdir()) == ["drill-t2-home-app1", "drill-t2-m2", "drill-t2-state", "lake-cache"]


def test_clean_batch_logs_keeps_the_text_logs_and_the_newest_batch_whole(tmp_path):
    logs = tmp_path / "scratch" / "logs"
    for b in ("B07", "B08"):
        d = logs / f"{b}-apps"
        (d / "drishti-rupaka" / "target").mkdir(parents=True)
        (d / "drishti-rupaka" / "target" / "a.jar").write_text("jar")
        (d / "m2").mkdir()
        (d / "m2" / "x.pom").write_text("pom")
        (logs / f"{b}-fw" / "drishti" / "data" / "drill").mkdir(parents=True)
        (logs / f"{b}-fw" / "drishti" / "data" / "drill" / "part-N.log").write_text("red")
        (logs / f"{b}-state.log").write_text("text")
    subprocess.run([sys.executable, str(CLEAN), "batch-logs", "--root", str(logs), "--keep", "1"], check=True, capture_output=True)
    assert (logs / "B07-state.log").exists() and not (logs / "B07-apps" / "m2").exists() and not (logs / "B07-fw" / "drishti").exists()
    assert list((logs / "B07-fw" / "kept-logs").iterdir())[0].read_text() == "red"      # the framework drill's text log was copied out first
    assert (logs / "B08-apps" / "m2" / "x.pom").exists() and (logs / "B08-fw" / "drishti").exists()      # the newest batch is whole


# ------------------------------------------------------------------------------------------------------------------- the chain
def chain_setup(tmp_path, legs_rc=None, clean_on=False):
    import shutil
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    legs_rc = legs_rc or {}
    for leg in ("libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment"):
        mk = 'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n' if leg == "homes" else ""
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f"#!/usr/bin/env bash\necho {leg}\n{mk}exit {legs_rc.get(leg, 0)}\n", encoding="utf-8")
    clone = tmp_path / "lanes" / "drill-t1" / "drishti"
    clone.mkdir(parents=True)
    subprocess.run(["git", "-C", str(clone), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    site = tmp_path / "site.env"
    site.write_text(f"DRILL_BENCH_ROOT={tmp_path}/b\nDRILL_LANES_ROOT={tmp_path}/lanes\nDRILL_PLATFORM_ROOT={tmp_path}/p\nDRISHTI_PYTHON={sys.executable}\n"
                    f"DRILL_APP1_HOME=/x/a1\nDRILL_APP2_HOME=/x/a2\nDRILL_APP2_ENGINE_BUILD=/x/t\nDRILL_API_VERSION=0.0.0\n", encoding="utf-8")
    env = {**os.environ, "DRILL_SITE_ENV": str(site), "TMPDIR": str(tmp_path), "HOME": str(tmp_path), "DRILL_NO_INDEXER_MASK": "1", "DRILL_START_MIN_FREE_GB": "0"}
    if not clean_on:
        env["DRILL_CLEAN"] = "0"
    return d, env


def run_chain(d, env, *args):
    return subprocess.run(["bash", str(d / "drill" / "chain.sh"), "--release", "t1", *args], capture_output=True, text=True, env=env, timeout=120)


def test_the_chain_refuses_to_start_under_the_free_space_floor_and_logs_df_per_leg(tmp_path):
    d, env = chain_setup(tmp_path)
    r = run_chain(d, {**env, "DRILL_START_MIN_FREE_GB": "100000000"})
    assert r.returncode == 28 and "REFUSED" in r.stderr
    r = run_chain(d, env, "--keep-going", "--to", "libs")
    assert r.returncode == 0, r.stdout + r.stderr
    log = (tmp_path / "b" / "logs" / "t1" / "drill" / "disk.log").read_text()
    assert "leg libs start free=" in log and "leg libs end rc=0 free=" in log and "chain end free=" in log


def test_a_leg_without_the_room_it_needs_is_not_started_is_red_on_the_journal_and_the_next_leg_is_judged_by_its_own_need(tmp_path):
    d, env = chain_setup(tmp_path)
    r = run_chain(d, {**env, "DRILL_LEG_FREE_GB_rupaka": "100000000"}, "--keep-going", "--to", "on")
    rows = {l.split("\t")[1]: l.split("\t")[3] for l in (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text().splitlines()}
    assert r.returncode == 1 and rows["rupaka"] == "28" and rows["on"] == "0", r.stdout + r.stderr
    log = tmp_path / "b" / "logs" / "t1" / "drill"
    assert "leg rupaka refused free=" in (log / "disk.log").read_text() and "it needs 100000000 GB" in (log / "leg-rupaka.log").read_text()


def test_the_chain_stops_a_leg_under_the_stop_floor_by_pid_and_records_rc_28(tmp_path):
    d, env = chain_setup(tmp_path)
    (d / "drill" / "legs" / "framework.sh").write_text("#!/usr/bin/env bash\nsleep 40 &\nwait\n", encoding="utf-8")
    t0 = time.time()
    r = run_chain(d, {**env, "DRILL_STOP_FREE_GB": "100000000", "DRILL_LEG_FREE_GB_framework": "0", "DRILL_DISK_POLL": "1"}, "--keep-going", "--only", "framework")
    assert "DISK GUARD" in r.stdout and time.time() - t0 < 30, r.stdout + r.stderr
    rows = [l.split("\t") for l in (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text().splitlines()]
    assert rows[-1][1] == "framework" and rows[-1][3] == "28"                    # the rc is in the journal
    time.sleep(0.5)
    assert subprocess.run(["pgrep", "-f", "sleep 40"], capture_output=True).returncode != 0      # the leg's own children were stopped too


def test_an_unknown_or_missing_file_skip_turns_a_green_strict_leg_red_and_the_framework_leg_is_advisory(tmp_path):
    import shutil
    d, env = chain_setup(tmp_path)
    for f in ROOT.glob("quick*.py"):
        shutil.copy(f, d / f.name)
    shutil.copytree(ROOT / "guards", d / "guards", ignore=shutil.ignore_patterns("__pycache__"))
    skip = "echo 'SKIPPED [1] tests/test_w.py:9: the sample is not found (stale path)'\n"
    for leg in ("on", "framework"):
        (d / "drill" / "legs" / f"{leg}.sh").write_text("#!/usr/bin/env bash\n" + skip, encoding="utf-8")
    r = run_chain(d, env, "--keep-going", "--to", "on")
    rows = {l.split("\t")[1]: l.split("\t")[3] for l in (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text().splitlines()}
    assert rows["on"] == "1" and rows["framework"] == "0", r.stdout + r.stderr
    assert "stale path" in (tmp_path / "b" / "logs" / "t1" / "drill" / "skips-on.txt").read_text()
    r = run_chain(d, {**env, "DRILL_SKIPS": "off"}, "--keep-going", "--only", "on")
    assert r.returncode == 0


def test_a_legs_nonzero_rc_is_what_the_journal_and_the_exit_code_record(tmp_path):
    d, env = chain_setup(tmp_path, {"framework": 7})
    r = run_chain(d, env, "--keep-going", "--to", "homes")
    rows = {l.split("\t")[1]: l.split("\t")[3] for l in (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text().splitlines()}
    assert r.returncode == 1 and rows["framework"] == "7" and rows["homes"] == "0" and "rc=7" in r.stdout


def test_resume_with_nothing_left_to_run_exits_zero(tmp_path):
    """The chain's own rc on a resume that skips every leg is 0 (the framework drill's 'nothing left to run' is rc 0 too: test_drill_resume_nothing_left.py)."""
    d, env = chain_setup(tmp_path)
    assert run_chain(d, env, "--keep-going", "--to", "ai").returncode == 0
    r = run_chain(d, env, "--keep-going", "--resume", "--to", "ai")
    assert r.returncode == 0 and r.stdout.count("skipped") == 10, r.stdout + r.stderr


def test_a_green_leg_deletes_its_homes_a_red_one_keeps_them_and_resume_remakes_the_homes(tmp_path):
    d, env = chain_setup(tmp_path, {"app2": 1}, clean_on=True)
    (d / "drill" / "legs" / "homes.sh").write_text("#!/usr/bin/env bash\n# makes: DRILL_FW_HOME_RUPAKA DRILL_FW_HOME_APP1 DRILL_FW_HOME_APP2 DRILL_FW_HOME_PROOF\n"
                                                    'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n')
    for leg, home in (("app1", "APP1"), ("app2", "APP2")):
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f'#!/usr/bin/env bash\necho "$DRILL_FW_HOME_{home}"\nexit {int(leg == "app2")}\n')
    b = tmp_path / "b"
    r = run_chain(d, env, "--keep-going", "--to", "app2")
    assert r.returncode == 1, r.stdout + r.stderr
    assert not (b / "drill-t1-home-rupaka").exists() and not (b / "drill-t1-home-app1").exists()       # deleted after their green legs
    assert (b / "drill-t1-home-app2").exists()                                                          # the red leg's home is kept
    (d / "drill" / "legs" / "app1.sh").write_text((d / "drill" / "legs" / "app1.sh").read_text() + "# changed\n")
    r = run_chain(d, env, "--keep-going", "--from", "app1", "--to", "app1")
    assert r.returncode == 1 and "NOT run" in r.stderr and "homes" in r.stderr                         # a later leg alone cannot find its home (homes' stamp went with it)
    r = run_chain(d, env, "--keep-going", "--resume", "--to", "app1")
    assert r.returncode == 0 and "leg homes start" in r.stdout and "leg app1 start" in r.stdout and "leg libs skipped" in r.stdout, r.stdout + r.stderr


# ------------------------------------------------------------------------------------------------------------------- the cluster leg
def test_the_cluster_leg_gives_its_ports_on_the_command_line_and_renumbers_no_file():
    s = (ROOT / "drill" / "legs" / "cluster.sh").read_text(encoding="utf-8")
    assert "sed -i" not in s and "--port drishti-main=18950" in s and "--console-port 17950" in s
    for verb in ("start cluster", "status --cluster", "stop cluster"):
        line = next(l for l in s.splitlines() if verb in l and "tools/drishti.py" in l)
        assert '"${PORTS[@]}"' in line, verb
    assert "DRISHTI_STACK_(PORT" in s            # the caller's port overrides are removed from the leg's environment (command line > environment > file)


# ------------------------------------------------------------------------------------------------------------------- the batch set
def test_a_stale_same_version_jar_of_the_seed_in_a_rebuilt_group_is_found_and_a_group_not_built_here_is_left_alone(tmp_path):
    sys.path.insert(0, str(ROOT))
    import quick_batch
    m2 = tmp_path / "m2"
    base = m2 / "com" / "ash" / "drishtiplatform"
    for rel in ("engines/engine-a/1.0/engine-a-1.0.jar", "engines/engine-b/1.0/engine-b-1.0.jar", "engines/engine-c/0.9/engine-c-0.9.jar", "rupaka/rupaka-x/1.0/rupaka-x-1.0.jar"):
        f = base / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"jar")
        os.utime(f, (1000, 1000))                                # the seed's age
    os.utime(base / "engines/engine-a/1.0/engine-a-1.0.jar", None)   # the build rebuilt engine-a
    stale = quick_batch.stale_seed(m2, time.time() - 60)
    assert stale == ["com/ash/drishtiplatform/engines/engine-b/1.0/engine-b-1.0.jar"]      # same group, same version, not rebuilt; engine-c is another version, rupaka was not built


def test_the_rupaka_on_leg_refuses_a_home_without_what_the_group_reads_and_says_which(tmp_path):
    """i10b attempt 4: the ON home lacked config/tables/bi (a copy made before the tables existed); the leg now checks the home first."""
    home, rup = tmp_path / "home", tmp_path / "rupaka"
    (home / "modules").mkdir(parents=True)
    (rup / "target" / "dmod").mkdir(parents=True)
    (rup / "target" / "dmod" / "rupaka-1.0.0.dmod").write_bytes(b"x")
    env = {**os.environ, "DRILL_BENCH_ROOT": str(tmp_path), "DRILL_ROOT": str(tmp_path / "root"), "DRILL_FW_M2": str(tmp_path / "m2"), "DRILL_LOG_DIR": str(tmp_path / "log"),
           "DRILL_STATE": str(tmp_path / "state"), "TMPDIR": str(tmp_path), "DRILL_FW_HOME_RUPAKA": str(home), "DRILL_RUPAKA_HOME": str(rup), "DRISHTI_PYTHON": sys.executable,
           "DRILL_RUPAKA_DMOD": str(rup / "target" / "dmod")}
    r = subprocess.run(["bash", str(ROOT / "drill" / "legs" / "on.sh")], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 1 and "lacks config/tables/bi/region-economics.model.yaml" in r.stdout, r.stdout + r.stderr


def test_drill_ready_is_versioned_here_and_reports_the_disk():
    r = subprocess.run([sys.executable, str(ROOT / "drill" / "drill_ready.py"), "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "--src" in r.stdout
    text = (ROOT / "drill" / "drill_ready.py").read_text(encoding="utf-8")
    assert "def disk_row" in text and '"disk: free space and scratch size"' in text


# ------------------------------------------------------------------------------------------------------------------- legs in separate invocations (--only)
def test_a_leg_run_alone_checks_only_its_own_home_and_the_framework_leg_starts_without_the_framework_group(tmp_path):
    d, env = chain_setup(tmp_path, clean_on=True)
    b = tmp_path / "b"
    m2 = b / "m2"
    fw = m2 / "com" / "ash" / "drishtiplatform" / "framework" / "drishti-engine-host"
    lib = m2 / "com" / "ash" / "drishtiplatform" / "api" / "x"
    fw.mkdir(parents=True)
    lib.mkdir(parents=True)
    env = {**env, "DRISHTI_LOCAL_MAVEN_REPO": str(m2)}
    r = run_chain(d, env, "--keep-going", "--only", "framework")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not fw.exists() and lib.exists()                                    # the framework group went, the libraries stayed
    r = run_chain(d, env, "--keep-going", "--from", "homes", "--to", "app1")
    assert r.returncode == 0, r.stdout + r.stderr                              # app1 ran with its home; the earlier legs' clean-up took the others'
    assert not (b / "drill-t1-home-app1").exists() and (b / "drill-t1-home-app2").exists()
    r = run_chain(d, env, "--keep-going", "--only", "app2")                    # a separate invocation: app2's home is there, app1's is gone, and that is fine
    assert r.returncode == 0 and "NOT run" not in r.stderr, r.stdout + r.stderr


# ------------------------------------------------------------------------------------------------------------------- drill_ready --build-apps
def _ctx(tmp_path):
    sys.path.insert(0, str(ROOT / "drill"))
    sys.path.insert(0, str(ROOT))
    import types
    import drill_ready
    c = types.SimpleNamespace(src=tmp_path / "src", m2=tmp_path / "m2", index=ROOT)
    c.fw = c.src / "drishti"
    return drill_ready, c


def test_no_kit_helps_a_build_with_a_step_that_no_guide_names(tmp_path):
    """Rupaka's own build puts its jar where Banking's build finds it. When the batch, the readiness check and the drill's leg did it in its place, no run showed that a customer's could not."""
    dr, c = _ctx(tmp_path)
    assert [n for n, _, _ in dr.app_steps(c)] == ["sdk", "risk", "rupaka", "banking"]
    legs = {f: (ROOT / "drill" / "legs" / f"{f}.sh").read_text(encoding="utf-8") for f in ("rupaka", "app1", "app2")}
    for name, text in legs.items():
        code = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("#"))
        assert not re.search(r"\bmvnw?\b[^\n]* install\b", code), name                                 # no jar of the framework or of Rupaka by a side door


def test_build_apps_keeps_the_framework_sdk_and_does_not_check_for_its_absence():
    text = (ROOT / "drill" / "drill_ready.py").read_text(encoding="utf-8")
    assert 'rmtree(c.fw / "sdk"' not in text and "rmtree" not in text.split("def main")[1]
    assert "if not a.build_apps:" in text and "sdk_absent, c)" in text


# ------------------------------------------------------------------------------------------------------------------- i12 kit gaps
def test_the_extras_smoke_runs_its_mvn_and_pytest_through_heavy_sh():
    # i11 drill: the extras smoke built beside a sibling heavy job without a slot, so it never saw that job refuse the framework
    smoke = (ROOT / "drill" / "legs" / "extras.sh").read_text(encoding="utf-8").split("if smoke; then")[1].split("\nfi\n")[0]
    assert '"$HS" ./mvnw' in smoke and '"$HS" "$DRISHTI_PYTHON" -m pytest' in smoke


def test_the_framework_leg_builds_the_api_javadoc_with_drill_readys_code_on_resume_only():
    leg = (ROOT / "drill" / "legs" / "framework.sh").read_text(encoding="utf-8")
    assert "drill_ready.py" in leg and "--only-api-javadoc" in leg and leg.index("--only-api-javadoc") < leg.index("tools/drill.sh \"${MODE[@]}\"")
    assert "--only-api-javadoc" in (ROOT / "drill" / "drill_ready.py").read_text(encoding="utf-8")     # the flag exists in the CLI
