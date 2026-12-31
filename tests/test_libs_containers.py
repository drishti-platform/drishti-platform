# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The Lake's containers part and the parity kit on PostgreSQL and Aerospike (i12 B5) are a side part: counted or run alone, never silently left out of a green drill."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

DRILL = Path(__file__).resolve().parent.parent / "drill"
sys.path[:0] = [str(DRILL), str(DRILL.parent)]
import deferred  # noqa: E402
import publish_release as pr  # noqa: E402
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


@pytest.mark.parametrize("env, word", [({"DRILL_RELEASE": "s15"}, "DEFERRED"), ({"DRILL_RELEASE": "s15roll", "DRILL_ROOM_RELEASE": "s15"}, "DEFERRED"),
                                       ({"DRILL_RELEASE": "s16"}, "DEFERRED"), ({"DRILL_RELEASE": "s17"}, "OWED"), ({"DRILL_RELEASE": "s14", "DRILL_ROOM_RELEASE": "s14"}, "OWED")])
def test_leg_libs_says_deferred_for_the_releases_of_the_table_and_owed_for_any_other(tmp_path, env, word):
    tail = "if counted=" + LIBS.partition("\nif counted=")[2].replace("exit $RED", "")
    leg = tmp_path / "legs" / "libs.sh"
    tail = tail.replace('$(dirname "$(readlink -f "$0")")', str(leg.parent))
    leg.parent.mkdir()
    for f in ("side.sh", "deferred.py", "deferred.tsv"):
        (tmp_path / f).write_text((DRILL / f).read_text())
    leg.write_text(tail)
    base = {k: v for k, v in os.environ.items() if not k.startswith("DRILL_")}
    r = subprocess.run(["bash", str(leg)], capture_output=True, text=True, env={**base, "DRILL_COUNTED": str(tmp_path / "none.tsv"), "DRILL_ROOT": str(tmp_path), **env})
    assert r.stdout.startswith(f"== lake containers {word}"), r.stdout + r.stderr
    assert ("after the streamlining release" in r.stdout) == (word == "DEFERRED")


def test_the_verdict_takes_a_deferred_part_and_the_page_says_what_was_not_proven():
    assert "(counted|deferred): lake-containers" in PARALLEL
    line = "The PostgreSQL and Aerospike Lake stores were not re-proven in this release."
    assert [r["limitation"] for r in deferred.rows("s15")] == [line] and not deferred.rows("s17")
    body, source = pr.compose_body("# Page\n", None, None, (line,))
    assert source == "deferred" and body.endswith(f"## Known limitations\n\n- {line}\n")
    again, _ = pr.compose_body("# Page\n", None, body, (line,))
    assert again.count(line) == 1
    both, source = pr.compose_body("# Page\n", "- one\n", None, (line,))
    assert source == "file" and both.index("- one") < both.index(line)
