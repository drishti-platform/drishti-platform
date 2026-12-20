# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The Lake's containers part and the parity kit on PostgreSQL and Aerospike (i12 B5) are a side part: counted or run alone, never silently left out of a green drill."""
import os
import subprocess
from pathlib import Path

DRILL = Path(__file__).resolve().parent.parent / "drill"
LIBS, SIDE, PARALLEL = ((DRILL / f).read_text() for f in ("legs/libs.sh", "side.sh", "parallel.sh"))


def test_the_side_part_runs_both_container_steps_with_time_enough():
    part = SIDE.partition("  lake-containers)")[2].partition(";;")[0]
    assert "tools/ci/check.py --skip-build --containers" in part and "tools/tck/tck.py --containers --stores postgres,aerospike" in part and "|| true" not in part
    assert "export HEAVY_TIMEOUT=100m" in SIDE and SIDE.count("HEAVY_TIMEOUT=") == 1


def test_leg_libs_says_counted_or_owed_and_the_drills_verdict_needs_the_count():
    assert "== lake containers counted" in LIBS and "== lake containers OWED" in LIBS and "check.py" not in LIBS
    assert "side part lake-containers" in PARALLEL and "rc=1" in PARALLEL.partition("side part lake-containers")[2].splitlines()[0]


def test_the_scripts_are_valid_shell():
    for f in ("legs/libs.sh", "side.sh", "parallel.sh", "legs/extras.sh"):
        assert subprocess.run(["bash", "-n", str(DRILL / f)]).returncode == 0, f


def test_an_earlier_commits_run_counts_only_when_git_names_exactly_the_file_of_the_record(tmp_path):
    repo = tmp_path / "drishti-lake"
    repo.mkdir()

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()

    def commit(name, text):
        (repo / name).write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", name)
        return git("rev-parse", "HEAD")
    git("init", "-q")
    ran = commit("code.java", "1")
    head = commit("released.txt", "1")
    log, tsv = tmp_path / "kit.log", tmp_path / "counted.tsv"
    log.write_text("green")

    def counted(*fields):
        tsv.write_text("\t".join(("lake-containers", *fields)) + "\n")
        r = subprocess.run(["bash", str(DRILL / "side.sh"), "--counted", "lake-containers"], capture_output=True, text=True, env={**os.environ, "DRILL_COUNTED": str(tsv), "DRILL_ROOT": str(tmp_path)})
        return r.returncode == 0 and r.stdout
    assert "differs from it in released.txt alone" in counted(head, "0", str(log), ran, "released.txt")
    assert not counted(ran, "0", str(log)) and not counted(head, "1", str(log), ran, "released.txt") and not counted(head, "0", str(log), ran, "code.java") and not counted(head, "0", str(log), ran)
    later = commit("code.java", "2")
    assert not counted(later, "0", str(log), ran, "released.txt")                              # code moved too: the run says nothing about it
