# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""No hidden tests: the framework leg's verdict is also its journal's (every test's last line at the commit), never the drill's exit code alone.
drill/legs/framework.sh run over a stand-in tools/drill.sh that writes a journal and ends 0; no Maven, no JVM."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import testlog  # noqa: E402

#: the stand-in drill: writes the journal lines of $LINES (one JSON per line, "@" stands for the commit) and ends 0
DRILL = ('#!/usr/bin/env bash\nc=$(git rev-parse HEAD); echo "drill: args $*"\n'
         'printf "%s" "$LINES" | sed "s/@/$c/g" >> "$DRILL_JOURNAL"\necho "drill: stand-in ends 0"; exit 0\n')


def fw_world(tmp_path):
    root = tmp_path / "root"
    w = root / "drishti"
    (w / "tools").mkdir(parents=True)
    (w / "tools/drill.sh").write_text(DRILL)
    (w / "tools/drill.sh").chmod(0o755)
    (w / ".gitignore").write_text("/data/\n")
    g = ["git", "-C", str(w), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*g, "init", "-q"], check=True)
    subprocess.run([*g, "add", "-A"], check=True)
    subprocess.run([*g, "commit", "-q", "-m", "w"], check=True)
    ok = tmp_path / "ok.sh"                     # DRISHTI_PYTHON: the API Javadoc build before the drill is not this test's
    ok.write_text("#!/bin/sh\nexit 0\n")
    ok.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_"))}
    env.update({"DRILL_BENCH_ROOT": str(tmp_path / "b"), "DRILL_ROOT": str(root), "DRILL_LOG_DIR": str(tmp_path / "b/logs"), "DRILL_STATE": str(tmp_path / "b/st"),
                "DRILL_RELEASE": "t1", "TMPDIR": str(tmp_path / "tmp"), "DRISHTI_PYTHON": str(ok), "DRISHTI_LOCAL_MAVEN_REPO": str(tmp_path / "m2"),
                "DRILL_FW_JOURNALS": str(tmp_path / "b/evidence/fw-journals"), "DRILL_TOOLS_PRINT": "tool java 25"})
    return w, env


def line(outcome, tid="p.A#t", lane="N-java-1", commit="@"):
    return json.dumps({"lane": lane, "id": tid, "outcome": outcome, "commit": commit}) + "\n"


@pytest.mark.parametrize("lines, rc", [
    (line("passed"), 0),
    (line("failed"), 1),                                                   # the drill ended 0, a test of this commit is red
    (line("failed") + line("passed"), 0),                                  # run again and passed: its last line counts
    (line("failed", "p.A#") + line("passed", "p.A#t"), 0),                 # a died fork's class line, the class ran again after it
    (line("passed", "p.A#t") + line("failed", "p.A#"), 1),                 # the fork died after: red
    (line("failed", commit="another"), 1),                                 # no test of this commit: no test ran
    ("", 1),
])
def test_the_framework_leg_is_red_on_a_red_journal_though_the_drill_ended_0(tmp_path, lines, rc):
    w, env = fw_world(tmp_path)
    r = subprocess.run(["bash", str(ROOT / "drill/legs/framework.sh")], cwd=w, env={**env, "LINES": lines}, capture_output=True, text=True, timeout=60)
    assert "stand-in ends 0" in r.stdout and r.returncode == rc, r.stdout + r.stderr
    assert "drill: args --resume --no-push --keep-going --mask-indexer" in r.stdout                  # always a resume: no mode switch
    assert [f.name.startswith("t1-") for f in (tmp_path / "b/evidence/fw-journals").iterdir()] == [True]   # the journal lives beside the evidence, not in data/drill
    assert not (w / "data/drill/journal.jsonl").exists()


def test_the_journal_verdict_names_every_red_test_of_the_commit(tmp_path):
    j = tmp_path / "j.jsonl"
    j.write_text(line("failed", commit="c1") + line("failed", "p.B#u", "O-java", "c1") + line("passed", "p.C#v", commit="c1") + "torn {\n")
    assert testlog.journal_red(j, "c1") == (["N-java-1: p.A#t", "O-java: p.B#u"], 3)
    assert testlog.journal_red(tmp_path / "none.jsonl", "c1") == ([], 0)


def test_the_framework_journal_survives_a_new_drishti_commit_and_the_state_rule_and_moves_with_any_other_input(tmp_path):
    """The journal of the framework leg is named by its basis: every input of its key but the drishti tree. A drishti fix keeps the journal (its own
    rebase decides what the fix reaches) though the leg's key and state key move (the state folder, data/drill, starts empty); the same run at
    another release's tools, another repository or another setting starts a new one."""
    w, env = fw_world(tmp_path)
    one = {**env, "LINES": line("passed")}
    subprocess.run(["bash", str(ROOT / "drill/legs/framework.sh")], cwd=w, env=one, capture_output=True, text=True, timeout=60, check=True)
    (w / "fix.txt").write_text("x")
    g = ["git", "-C", str(w), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*g, "add", "-A"], check=True)
    subprocess.run([*g, "commit", "-q", "-m", "fix"], check=True)
    subprocess.run(["bash", str(ROOT / "drill/legs/framework.sh")], cwd=w, env=one, capture_output=True, text=True, timeout=60, check=True)
    journals = list((tmp_path / "b/evidence/fw-journals").iterdir())
    assert len(journals) == 1 and len(journals[0].read_text().splitlines()) == 2        # both commits' lines in one journal
    r = subprocess.run(["bash", str(ROOT / "drill/legs/framework.sh")], cwd=w, env={**one, "DRILL_TOOLS_PRINT": "tool java 26"}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and len(list((tmp_path / "b/evidence/fw-journals").iterdir())) == 2   # another JDK: a new journal, a full run


def test_the_framework_leg_always_starts_without_an_earlier_framework_install():
    """Only tests resume: the chain clears the framework group of the drill's Maven repository before every framework leg (no resume exception)."""
    chain = (ROOT / "drill/chain.sh").read_text(encoding="utf-8")
    line = next(x for x in chain.splitlines() if "clean.py\" fw-installs" in x)
    assert line.strip().startswith('if [ "$leg" = framework ] && [ "$SMOKE" = 0 ]; then') and "FW_MODE" not in chain.replace("a DRILL_FW_MODE (gone", "")
