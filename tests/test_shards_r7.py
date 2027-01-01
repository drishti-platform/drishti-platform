# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Release process R7, the shard split of the index kit: stores runs in wave 2 beside the legs before app1 (and beside app1), app1 runs its Java side beside
its lake, console and browser in two out folders, and what reads app1's run reads both. Stand-in legs only: no JVM, no server; every process ends with the test."""
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "drill"), str(ROOT / "tests")]
import run_id  # noqa: E402
import stages  # noqa: E402
from test_testkit3 import chain_env  # noqa: E402

LEGS = ("libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment")


def wait_for(path: Path, what: str) -> str:
    """A bounded wait in a stand-in leg (at most 30 s, 0.1 s steps): no open-ended sleep, nothing that outlives the leg."""
    return f'for _ in $(seq 300); do [ -e "{path}" ] && break; sleep 0.1; done; [ -e "{path}" ] || {{ echo "{what} never came"; exit 1; }}\n'


def test_stores_runs_beside_app1_in_wave_2(tmp_path):
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    shutil.copy(ROOT / "evidence_check.py", d)
    up, done = tmp_path / "app1-started", tmp_path / "stores-done"
    body = {"homes": 'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n',
            # each waits for the other: the old order (app1, then stores alone) would end app1 red after 30 s
            "app1": f': > "{up}"\n' + wait_for(done, "stores"), "stores": wait_for(up, "app1") + f': > "{done}"\n'}
    for leg in LEGS:
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f"#!/usr/bin/env bash\necho {leg}\n{body.get(leg, '')}", encoding="utf-8")
    clone = tmp_path / "lanes" / "drill-t1" / "drishti"
    clone.mkdir(parents=True)
    subprocess.run(["git", "-C", str(clone), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    run = subprocess.Popen(["bash", str(d / "drill" / "parallel.sh"), "--release", "t1"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           env={**os.environ, **chain_env(tmp_path)}, start_new_session=True)
    try:
        out = run.communicate(timeout=180)[0]
    finally:                                                                                   # nothing of this test outlives it
        try:
            os.killpg(run.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    assert run.returncode == 0 and "failed=0" in out, out
    base = tmp_path / "b" / "logs" / "t1" / "drill"
    assert "\tstores\t" in (base / "stores" / "chain.journal.tsv").read_text() and "\tapp1\t" in (base / "apps" / "chain.journal.tsv").read_text()


def test_the_app1_leg_runs_its_two_sides_at_once_in_two_out_folders():
    leg = (ROOT / "drill" / "legs" / "app1.sh").read_text(encoding="utf-8")
    java, ui = leg.index("--parts start,goldens,it"), leg.index("$DU --parts console,browser")
    assert leg.index("--parts pack,install ") < java < leg.index("$DU --parts install") < ui < leg.index('wait "$PJ"') < leg.index("$D1 --parts timing")
    assert ') & PJ=$!' in leg[java:ui] and 'DU="$D0 --out $DRILL_APP1_STATE/out/ui"' in leg
    for own in ("DRISHTI_APP_HOME=$UI/app", "DRISHTI_ENVS=$UI/envs", "DRISHTI_LAKE_CACHE=$UI/lake-cache"):         # nothing written is shared between the sides
        assert own in leg[java:ui], own
    assert '"$DRILL_APP1_STATE/out/ui"' in (ROOT / "drill" / "leg_verdict.sh").read_text(encoding="utf-8")    # its skips are judged too


def test_the_judge_reads_the_console_side_of_app1_from_its_own_journal(tmp_path):
    state = tmp_path / "state"
    reports = state / stages.APP1_IT_REPORTS
    reports.mkdir(parents=True)
    (reports / "TEST-a.xml").write_text('<testsuite><testcase classname="a" name="t"/></testsuite>', encoding="utf-8")
    line = lambda part: json.dumps({"part": part, "outcome": "passed", "seconds": 1, "key": "k1", "at": "2030-01-01T10:00:00"}) + "\n"   # noqa: E731
    (state / "out" / "ui").mkdir(parents=True)
    (state / "out" / "journal.jsonl").write_text("".join(line(p) for p in ("preflight", "build", "pack", "install", "start", "goldens", "it")), encoding="utf-8")
    (state / "out" / "it.log").write_text("Tests run: 1, Failures: 0, Errors: 0, Skipped: 0\n", encoding="utf-8")
    os.utime(reports / "TEST-a.xml", (4102480800, 4102480800))                                  # written during the it part
    good, _, open_ = stages.app1_open(state)
    assert "part console: not run" in open_ and "part browser: not run" in open_
    (state / "out" / "ui" / "journal.jsonl").write_text(line("console") + line("browser"), encoding="utf-8")
    good, _, open_ = stages.app1_open(state)
    assert "part console: passed at build k1" in good and "part browser: passed at build k1" in good
    assert not any("console" in x or "browser" in x for x in open_), open_


def test_the_leg_keeps_the_integration_reports_with_their_times_where_the_judge_reads_them(tmp_path):
    leg = (ROOT / "drill" / "legs" / "app1.sh").read_text(encoding="utf-8")
    assert "keep_reports() {" in leg and "|| rc=1; keep_reports" in leg          # kept after the run, red or green
    fn = leg[leg.index("keep_reports() {"):leg.index('( echo "== app1-it start')]
    home, state = tmp_path / "banking", tmp_path / "state"
    made = home / "tests" / "it" / "target" / "surefire-reports"
    made.mkdir(parents=True)
    (made / "TEST-a.xml").write_text("<testsuite/>", encoding="utf-8")
    (made / "a.txt").write_text("not a report", encoding="utf-8")
    os.utime(made / "TEST-a.xml", (1_000_000_000, 1_000_000_000))
    env = {**os.environ, "DRILL_APP1_HOME": str(home), "DRILL_APP1_STATE": str(state)}
    subprocess.run(["bash", "-c", fn + "keep_reports"], check=True, env=env)
    kept = state / stages.APP1_IT_REPORTS
    assert [f.name for f in kept.iterdir()] == ["TEST-a.xml"] and (kept / "TEST-a.xml").stat().st_mtime == 1_000_000_000
    shutil.rmtree(home / "tests" / "it" / "target")                             # cleaned: a later call leaves the copy as it is
    subprocess.run(["bash", "-c", fn + "keep_reports"], check=True, env=env)
    assert (kept / "TEST-a.xml").is_file()


def test_app1_and_stores_peaks_add_up_now_that_they_may_overlap():
    legs = list(run_id.LEGS)
    assert run_id.need_gb(legs) == run_id.FLOOR_GB + sum(run_id.LEAVES.values()) + run_id.PEAK["app1"] + run_id.PEAK["stores"] == 155
    assert run_id.need_gb(["app1"]) == run_id.LEAST_GB


def test_a_load_that_stays_up_reds_the_leg_with_its_reason_and_never_starts_it(tmp_path):
    load = tmp_path / "load"
    load.write_text(f"{os.cpu_count() + 5}.00 1 1 1/1 1\n")
    leg = (ROOT / "drill" / "legs" / "app1.sh").read_text(encoding="utf-8")
    fn = leg[leg.index("low_load() {"):leg.index('low_load "the leg"')]
    r = subprocess.run(["bash", "-c", fn + 'low_load "the leg" && echo STARTED'], env={**os.environ, "DRILL_LOADAVG": str(load), "DRILL_APP1_LOAD_WAITS": "1"},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "STARTED" not in r.stdout and "app1 LOAD" in r.stdout and "the leg NOT started" in r.stdout, r.stdout
    load.write_text("0.10 1 1 1/1 1\n")
    r = subprocess.run(["bash", "-c", fn + 'low_load "the leg" && echo STARTED'], env={**os.environ, "DRILL_LOADAVG": str(load)}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "STARTED" in r.stdout
