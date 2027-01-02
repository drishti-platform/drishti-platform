# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/prepush.py: its parts are the framework leg's gate (tools/drill.sh of the tree) and repo, gate0 and tags, and a bad tree fails the part that sees it.
Stand-in trees and a stand-in heavy.sh: no Maven, no JVM, no server, no slot of the machine."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import prepush  # noqa: E402

DRILL_SH = """#!/usr/bin/env bash
gate_java() {
  set -e
  echo "mvn args: $DRILL_MVN_ARGS"
  [[ ! -e BREAK_JAVA ]] || { echo "ArchitectureRulesTest failed" >&2; return 1; }
}
  start_job gate-static gate_static
  start_job gate-docs gate_docs
  start_job gate-checks gate_checks
  if [[ "$MODE" != docs ]]; then start_job gate-java gate_java; fi
"""
# stands for tools/drillkit/gate_static.py: a part is red when the tree holds BREAK_<part>
GATE_STATIC = """import sys, pathlib
part = sys.argv[sys.argv.index("--only") + 1]
print("ran", part)
sys.exit(pathlib.Path("BREAK_" + part).exists())
"""
TAGS = """from pathlib import Path


def test_every_test_file_is_tagged():
    assert not Path("BREAK_tags").exists()
"""


# stands for tools/repo_checks.py and the kit's drill/gate0.py: red when the tree holds BREAK_<part>; the arguments go to the log
STAND_IN = """import sys, pathlib
print("args", *sys.argv[1:])
sys.exit(pathlib.Path("BREAK_{part}").exists())
"""


def put(f: Path, text: str) -> Path:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    f.chmod(0o755)
    return f


@pytest.fixture
def tree(tmp_path, monkeypatch):
    t = tmp_path / "drishti"
    put(t / "tools" / "drill.sh", DRILL_SH)
    put(t / "tools" / "drillkit" / "gate_static.py", GATE_STATIC)
    put(t / "tools" / "test_test_tags.py", TAGS)
    put(t / "tools" / "repo_checks.py", STAND_IN.format(part="repo"))
    put(tmp_path / "kit" / "drill" / "gate0.py", STAND_IN.format(part="gate0"))
    monkeypatch.setattr(prepush, "KIT", tmp_path / "kit")
    monkeypatch.setenv("DRISHTI_HEAVY", str(put(tmp_path / "heavy.sh", '#!/usr/bin/env bash\necho held\nexec "$@"\n')))
    monkeypatch.setenv("DRISHTI_LOCAL_MAVEN_REPO", str(tmp_path / "m2"))
    return t


def go(tree, capsys, *more):
    rc = prepush.main(["--drishti", str(tree), "--logs", str(tree.parent / "logs"), "--release", "s99", *more])
    lines = dict((m[2], m[1]) for m in re.finditer(r"^prepush: (PASS|FAIL) (\w+)", capsys.readouterr().out, re.M))
    return rc, lines


def covers(tree: Path) -> bool:
    return sorted(prepush.PARTS) == sorted([*prepush.drill_gates(tree), "repo", "gate0", "tags"])


def test_the_parts_cover_the_gate_of_the_framework_leg(tree):
    assert re.search(r"^tools/drill\.sh --resume(?!.*--docs)", (ROOT / "drill" / "legs" / "framework.sh").read_text(encoding="utf-8"), re.M)
    assert covers(tree)


def test_the_parts_cover_the_gate_of_the_drishti_checkout_beside_the_kit():
    real = ROOT.parent / "drishti"
    if not (real / "tools" / "drill.sh").is_file():
        pytest.skip("no drishti checkout beside the kit")
    assert covers(real)


def test_a_clean_tree_passes_every_part(tree, capsys):
    rc, lines = go(tree, capsys)
    assert rc == 0 and lines == {p: "PASS" for p in prepush.PARTS}
    java = (tree.parent / "logs" / "java.log").read_text(encoding="utf-8")
    assert java.startswith("held") and f"-Dmaven.repo.local={tree.parent / 'm2'}" in java


@pytest.mark.parametrize("part", ["static", "checks", "docs", "tags", "repo", "gate0"])
def test_a_bad_tree_fails_its_part_alone(tree, capsys, part):
    (tree / f"BREAK_{part}").touch()
    rc, lines = go(tree, capsys)
    assert rc == 1 and [p for p, v in lines.items() if v == "FAIL"] == [part]


def test_a_red_java_build_leaves_no_check_judged_on_an_old_jar(tree, capsys):
    (tree / "BREAK_JAVA").touch()
    rc, lines = go(tree, capsys)
    assert rc == 1 and lines == {**{p: "FAIL" for p in prepush.GATES}, "tags": "PASS", "repo": "PASS", "gate0": "PASS"}


def test_only_runs_what_is_named(tree, capsys):
    (tree / "BREAK_static").touch()
    rc, lines = go(tree, capsys, "--only", "tags,docs")
    assert rc == 0 and lines == {"docs": "PASS", "tags": "PASS"}
    with pytest.raises(SystemExit):
        go(tree, capsys, "--only", "tag")


def test_a_gate_job_this_script_does_not_run_stops_it(tree, capsys):
    (tree / "tools" / "drill.sh").write_text(DRILL_SH + "  start_job gate-extra gate_extra\n", encoding="utf-8")
    rc, lines = go(tree, capsys)
    assert rc == 2 and not lines


def test_java_never_builds_into_the_users_repository(tree, capsys, monkeypatch):
    monkeypatch.setenv("DRISHTI_LOCAL_MAVEN_REPO", str(Path.home() / ".m2" / "repository"))
    rc, lines = go(tree, capsys, "--only", "java")
    assert rc == 1 and lines == {"java": "FAIL"}


def test_a_drill_sh_without_the_java_function_fails(tree, capsys):
    (tree / "tools" / "drill.sh").write_text(DRILL_SH.replace("gate_java() {", "gate_jvm() {"), encoding="utf-8")
    rc, lines = go(tree, capsys, "--only", "java")
    assert rc == 1 and lines == {"java": "FAIL"}


def test_repo_leaves_out_what_another_part_does(tree, capsys):
    def args(*more):
        assert go(tree, capsys, *more)[0] == 0
        return (tree.parent / "logs" / "repo.log").read_text(encoding="utf-8")

    assert "--release s99 --skip tags --skip kit --skip format" in args()
    assert "--skip format" not in args("--only", "repo")
    args("--only", "gate0,repo")
    assert "--tree --root" in (tree.parent / "logs" / "gate0.log").read_text(encoding="utf-8")


def test_repo_needs_to_know_what_the_branch_is_judged_against(tree):
    with pytest.raises(SystemExit):
        prepush.main(["--drishti", str(tree), "--only", "repo"])


def test_a_tree_without_repo_checks_fails_that_part(tree, capsys):
    (tree / "tools" / "repo_checks.py").unlink()
    rc, lines = go(tree, capsys, "--only", "repo")
    assert rc == 1 and lines == {"repo": "FAIL"}
