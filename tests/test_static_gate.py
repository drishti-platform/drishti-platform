# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The static gate before the first leg: every repository's file checks, and the framework's with the cut's server jar in a copy of its clone."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "drill"))
import jar_stamp  # noqa: E402
import static_gate  # noqa: E402

TOOL = '''import sys, pathlib
home = pathlib.Path(__file__).resolve().parents[1]
assert (home / "lib" / "drishti-server-9.1-exec.jar").read_text() == "jar" and (home.parent / "drishti-lake" / "README.md").is_file()
stale = sys.argv[1] == "docs" and (home / "stale").exists()
print("stale.md is stale" if stale else "current", *sys.argv[1:])
sys.exit(int(stale))
'''


GATES = "repo: drishti\ngenerators:\n  - name: docs\n    run: python3 tools/drishti.py docs generate --check\n    needs: jar\n"


def repo(d: Path, files: dict) -> Path:
    for f, text in files.items():
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_text(text)
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(d), *a], check=True)
    return d


@pytest.fixture
def clones(tmp_path, monkeypatch):
    monkeypatch.setenv("DRISHTI_PYTHON", sys.executable)
    repo(tmp_path / "root" / "drishti-lake", {"README.md": "x"})
    (tmp_path / "cut.jar").write_text("jar")
    return tmp_path


def prove(at: Path, fw: Path) -> None:
    jar = at / "cut.jar"
    jar_stamp.stamp_of(jar).write_text(json.dumps({"commit": subprocess.run(["git", "-C", str(fw), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip(), "clean": True, "sha256": jar_stamp.sha256(jar)}))


def gate(at: Path, *more) -> int:
    return static_gate.main(["--root", str(at / "root"), "--work", str(at / "work"), *more])


def test_the_framework_is_checked_in_a_copy_with_the_jar_and_a_stale_file_is_red(clones, capsys):
    fw = repo(clones / "root" / "drishti", {"tools/drishti.py": TOOL, ".mvn/maven.config": "-Drevision=9.1\n", "tools/gates.yaml": GATES, "stale": ""})
    prove(clones, fw)
    assert gate(clones, "--jar", str(clones / "cut.jar")) == 1
    out = capsys.readouterr().out
    assert "FAILED" in out and "files drishti" in out and "stale.md is stale" in out and "1 of 2 part(s) passed" in out      # the other part ran all the same
    assert not (fw / "lib").exists()                                                             # the drill's own clone stays as it is
    (fw / "stale").unlink()
    subprocess.run(["git", "-C", str(fw), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "current"], check=True)
    assert gate(clones, "--jar", str(clones / "cut.jar")) == 1 and "was built from" in capsys.readouterr().out       # the clone moved on, the jar did not
    prove(clones, fw)
    assert gate(clones, "--jar", str(clones / "cut.jar")) == 0


def test_the_build_s_file_must_name_this_commit_a_clean_tree_and_this_jar(tmp_path):
    jar, good = tmp_path / jar_stamp.JAR, {"jar": jar_stamp.JAR, "commit": "a" * 40, "clean": True, "changed": 0, "changedFiles": [], "built": "x"}
    jar.write_text("jar")
    assert "does not say" in jar_stamp.judge(jar, "a" * 40)
    for change, word in (({}, ""), ({"commit": "b" * 40}, "was built from bbbbbbbbbbbb"), ({"clean": False, "changedFiles": ["a.txt"]}, "with changes on aaaaaaaaaaaa: a.txt"), ({"sha256": "0"}, "is not the jar")):
        jar_stamp.stamp_of(jar).write_text(json.dumps({**good, "sha256": jar_stamp.sha256(jar), **change}))
        why = jar_stamp.judge(jar, "a" * 40)
        assert (word in why) if word else why == "", why


def test_no_server_jar_is_red_and_not_a_skip(clones, capsys):
    repo(clones / "root" / "drishti", {"tools/drishti.py": TOOL, ".mvn/maven.config": "-Drevision=9.1\n", "tools/gates.yaml": GATES})
    assert gate(clones, "--jar", str(clones / "none.jar")) == 1 and "no server jar" in capsys.readouterr().out
    assert gate(clones) == 1


def test_wave0_runs_it_and_its_red_is_wave0s():
    text = (ROOT / "drill" / "wave0.py").read_text(encoding="utf-8")
    assert "rc = static_gate(env, jar) or rc" in text and text.index("jar_stamp.judge(") < text.index("if a.dry_run")


def test_parallel_refuses_a_site_file_that_takes_the_groups_log_folders_away(tmp_path):
    site = tmp_path / "site.env"
    site.write_text(f"export DRILL_LOG_DIR={tmp_path}/logs\n")
    r = subprocess.run(["bash", str(ROOT / "drill" / "parallel.sh"), "--release", "t1"], capture_output=True, text=True,
                       env={**os.environ, "DRILL_SITE_ENV": str(site)})
    assert r.returncode == 3 and "sets DRILL_LOG_DIR outright" in r.stderr and not (tmp_path / "logs").exists()


def test_an_application_s_check_that_needs_a_framework_gets_the_copy(clones):
    fw = repo(clones / "root" / "drishti", {"tools/drishti.py": TOOL, "tools/fwhelp.py": "", ".mvn/maven.config": "-Drevision=9.1\n"})
    repo(clones / "root" / "drishti-app", {"tools/check.py": "import os, fwhelp\nprint('framework', os.environ['DRISHTI_FRAMEWORK'])\n",
                                           "tools/gates.yaml": "repo: drishti-app\ngenerators:\n  - name: docs\n    run: python3 tools/check.py --check\n    needs: framework\n"
                                           "commit:\n  - name: static-tests\n    run: env A=1 python3 tools/check.py\n    needs: framework\n    paths: [tools/**]\n"})
    prove(clones, fw)
    assert gate(clones, "--jar", str(clones / "cut.jar"), "--only", "files") == 0
    log = (clones / "work" / "logs" / "files-drishti-app.log").read_text()
    assert "ok      generator docs" in log and "skipped" not in log
    assert gate(clones, "--jar", str(clones / "cut.jar"), "--only", "static") == 0
    assert "framework" in (clones / "work" / "logs" / "static-drishti-app.log").read_text()
