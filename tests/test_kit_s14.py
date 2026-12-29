# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The drill kit's set-up gaps of the last drill, each closed: the home copies are git checkouts of their commit, the hot-file check leaves an
application's integration-test output alone, the site file and drill.env name the modules checkout and the access grid, on packs Rupaka again after a newer jar."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRILL = ROOT / "drill"
sys.path.insert(0, str(DRILL))
import run_id  # noqa: E402


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def function(script: Path, name: str) -> str:
    text = script.read_text(encoding="utf-8")
    m = re.search(rf"^{name}\(\) {{.*?; }}$", text, re.M | re.S)
    assert m, f"{name} is not in {script.name}"
    return m.group(0)


def test_a_home_copy_is_a_git_checkout_of_the_commit_it_was_copied_from(tmp_path):
    w, h = tmp_path / "checkout", tmp_path / "home"
    w.mkdir()
    git(w, "init", "-q")
    (w / "a.md").write_text("one\n")
    (w / ".gitignore").write_text("built/\n")
    git(w, "add", "-A")
    git(w, "commit", "-q", "-m", "one")
    sha = git(w, "rev-parse", "HEAD")
    subprocess.run(["cp", "-a", str(w), str(h)], check=True)
    subprocess.run(["rm", "-rf", str(h / ".git")], check=True)
    (h / "built").mkdir()
    (h / "built" / "x.jar").write_text("jar")
    script = function(DRILL / "legs" / "lib.sh", "home_git") + f'\nhome_git "{h}" "{w}" "{sha}"'
    assert subprocess.run(["bash", "-c", script]).returncode == 0
    assert git(h, "rev-parse", "HEAD") == sha and git(h, "status", "--porcelain") == "" and git(h, "ls-files") == ".gitignore\na.md"
    assert not (h / ".git" / "objects" / "pack").exists() or not any((h / ".git" / "objects" / "pack").iterdir())     # the objects are the checkout's
    homes = (DRILL / "legs" / "homes.sh").read_text(encoding="utf-8")
    assert 'home_git "$h" "$W" "$SHA"' in homes and 'rm -rf "$DRILL_APP1_LAKE_CACHE"' in homes


def test_the_hot_file_check_leaves_an_applications_integration_test_output_alone(tmp_path):
    for rel in ("drishti-banking/tests/it/target/g14/data/a.hot", "risk/java/src/test/resources/b.kept", "home/data/c.hot"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x")
    assert [p.relative_to(tmp_path).as_posix() for p in run_id.kept([str(tmp_path)])] == ["home/data/c.hot"]


def test_the_site_file_and_drill_env_name_the_modules_and_banking_checkouts():
    site = (DRILL / "site.example.env").read_text(encoding="utf-8")
    env = (DRILL / "drill.env").read_text(encoding="utf-8")
    assert "export DRISHTI_MODULES_HOME=$DRILL_ROOT/drishti-modules" in site
    assert ': "${DRISHTI_MODULES_HOME:=$DRILL_ROOT/drishti-modules}"' in env and ': "${DRISHTI_TEST_ACCESS_GRID:=$DRILL_APP1_HOME/tests/access/access_grid.tsv}"' in env
    body = "".join(line for line in site.splitlines(True) if not line.startswith("# Copyright"))      # the licence header names its owner
    assert "IdeaProjects" not in body and "@" not in body


def test_on_packs_rupaka_again_when_the_homes_jar_is_newer_than_its_dmod():
    on = (DRILL / "legs" / "on.sh").read_text(encoding="utf-8")
    assert on.index('[ "$HJ" -nt "$DM" ]') < on.index("module verify") and "tools/app.py --framework \"$H\"" in on and " pack )" in on
    assert on.index("on_reds.py\" again") < on.index('--again "$AG"')
    assert subprocess.run(["bash", "-n", str(DRILL / "legs" / "on.sh")]).returncode == 0
