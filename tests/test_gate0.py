# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/gate0.py and drill/hooks.py on small fake repositories: no build, no server."""
import hashlib
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "drill")]
import gate0  # noqa: E402
import hooks  # noqa: E402

PY = "py" + "test"          # the fake tests' skips, spelled so that this file adds none itself


def git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=develop", *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


def repo(parent: Path, name: str, files: dict[str, str]) -> Path:
    at = parent / name
    at.mkdir(parents=True)
    git(at, "init", "-q")
    commit(at, files)
    git(at, "branch", "main")
    return at


def commit(at: Path, files: dict[str, str]) -> str:
    for rel, text in files.items():
        (at / rel).parent.mkdir(parents=True, exist_ok=True)
        (at / rel).write_text(text, encoding="utf-8")
    git(at, "add", "-A")
    git(at, "commit", "-qm", "x")
    return git(at, "rev-parse", "HEAD")


def ctx(at: Path, **more):
    return types.SimpleNamespace(**{"repo": None, "root": at, "since": None, **more})


def test_line_caps_count_sources_and_leave_vendor_and_bundles(tmp_path):
    repo(tmp_path, "drishti", {"tools/code_cap.py": "CODE_LINE_CAP = 3\n", "a.py": "1\n2\n3\n", "vendor/b.py": "1\n" * 9, "drishti-console/web/c.py": "1\n" * 9})
    assert gate0.line_caps(ctx(tmp_path))[0][1]
    commit(tmp_path / "drishti", {"k.yaml": "a\n" * 4})
    (_, ok, detail), = gate0.line_caps(ctx(tmp_path))
    assert not ok and "drishti/k.yaml 4" in detail


def test_manifest_names_a_changed_and_an_unlisted_file(tmp_path):
    sha = hashlib.sha384(b"x\n").hexdigest()
    at = repo(tmp_path, "r", {"lib/MANIFEST.sha384": f"{sha}  a.txt\n", "lib/a.txt": "x\n"})
    assert gate0.manifests(ctx(tmp_path))[0][1]
    commit(at, {"lib/a.txt": "y\n", "lib/b.txt": "z\n"})
    (_, ok, detail), = gate0.manifests(ctx(tmp_path))
    assert not ok and "a.txt" in detail and "b.txt" in detail


def test_a_new_skip_needs_its_row_and_a_broken_row_is_red(tmp_path):
    at = repo(tmp_path, "r", {"tools/skips-known.txt": "# c\n", "tests/test_a.py": "def test_a():\n    pass\n"})
    assert gate0.skips(ctx(tmp_path, since="main"))[0][1]
    commit(at, {"tests/test_a.py": f"import pytest\n\ndef test_a():\n    {PY}.skip('no docker')\n"})
    (_, ok, detail), = gate0.skips(ctx(tmp_path, since="main"))
    assert not ok and "r/tests/test_a.py" in detail
    commit(at, {"tools/skips-known.txt": "tests/test_a.py\tno docker\tlead: why\n"})
    assert gate0.skips(ctx(tmp_path, since="main"))[0][1]
    commit(at, {"tools/skips-known.txt": "tests/test_a.py no docker\n"})
    assert not gate0.skips(ctx(tmp_path, since="main"))[0][1]


def test_module_paths_of_the_real_legs_and_of_a_leg_that_lost_it(tmp_path):
    assert gate0.module_paths(ctx(ROOT.parent, repo=ROOT))[0][1]
    at = repo(tmp_path, "idx", {"drill/legs/x.sh": "python3 tools/drishti.py --settings s start all --home $H\n"})
    (_, ok, detail), = gate0.module_paths(ctx(tmp_path, repo=at))
    assert not ok and "x.sh:1" in detail


def test_the_written_site_file_is_recognised_and_a_hand_edit_is_not(tmp_path):
    f = tmp_path / "site" / "site.env"
    f.parent.mkdir()
    args = ["--release", "s15", "--write-site", str(f), "--bench-root", str(tmp_path / "b"), "--lanes-root", str(tmp_path / "l"), "--platform-root", str(tmp_path / "p"), "--python", sys.executable]
    assert gate0.main(args) == 0
    text = f.read_text()
    assert "export HEAVY_DURING_DRILL=1" in text and "<release>" not in text and os.access(f.parent / "bin" / "python3", os.X_OK)

    def lint(**env):
        return {r: ok for r, ok, _ in gate0.site_lint(ctx(tmp_path, env={"DRILL_SITE_ENV": str(f), "HEAVY_DURING_DRILL": "1", **env}))}
    assert all(lint().values())
    assert not lint(DRILL_SKIPS="off")["no relaxing override"] and not lint(DRILL_KILL_MIN_app1="0")["no relaxing override"]
    f.write_text(text + "export DRILL_LOG_DIR=/x\n")
    got = lint()
    assert not got["site file generated"] and not got["DRILL_LOG_DIR"]


def test_cut_list_against_the_heads(tmp_path):
    root = tmp_path / "root"
    at = repo(root, "r", {"a": "1\n"})
    heads = tmp_path / "shas.txt"
    heads.write_text(f"r r s15/cut {git(at, 'rev-parse', 'HEAD')}\n")
    c = ctx(root, heads=str(heads), env={})
    assert gate0.cut_list(c)[0][1]
    commit(at, {"a": "2\n"})
    assert not gate0.cut_list(c)[0][1]
    assert not gate0.cut_list(ctx(root, heads=None, env={}))[0][1]


def test_confidentiality_without_a_publication_checkout_is_red(tmp_path):
    assert not gate0.confidentiality(ctx(tmp_path, env={}))[0][1]


def test_tree_mode_ends_red_on_a_finding(tmp_path):
    at = repo(tmp_path, "r", {"a.py": "1\n" * 2501})
    assert gate0.main(["--tree", "--repo", str(at), "--only", "line-caps"]) == 1
    with pytest.raises(SystemExit):
        gate0.main(["--tree", "--repo", str(at), "--only", "nothing"])


def test_pre_push_refuses_a_skip_whose_row_comes_in_a_later_commit(tmp_path, capsys):
    at = repo(tmp_path, "r", {"tests/test_a.py": "def test_a():\n    pass\n"})
    old = git(at, "rev-parse", "HEAD")
    commit(at, {"tests/test_a.py": f"import pytest\n\n@{PY}.mark.skip('later')\ndef test_a():\n    pass\n"})
    sha = commit(at, {"tools/skips-known.txt": "tests/test_a.py\tlater\tlead: why\n"})
    assert hooks.pre_push(at, [f"refs/heads/develop {sha} refs/heads/develop {old}"]) == 1
    assert "adds a skip in tests/test_a.py" in capsys.readouterr().out
    assert hooks.pre_push(at, [f"refs/heads/x {sha} refs/heads/x {old}"]) == 0          # not develop


def test_install_writes_hooks_and_leaves_a_foreign_one(tmp_path):
    a = repo(tmp_path, "a", {"f": "1\n"})
    b = repo(tmp_path, "b", {"f": "1\n"})
    (b / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n")
    assert hooks.install(tmp_path, sys.executable, str(tmp_path / "bench")) == 1
    assert hooks.OURS in (a / ".git" / "hooks" / "pre-push").read_text() and (b / ".git" / "hooks" / "pre-push").read_text() == "#!/bin/sh\n"


def test_a_lanes_repository_goes_at_the_merge_and_only_then(tmp_path):
    at = repo(tmp_path, "r", {"f": "1\n"})
    bench = tmp_path / "bench"
    (bench / "lane-m2").mkdir(parents=True)
    git(at, "checkout", "-qb", "wip/lane")
    commit(at, {"g": "1\n"})
    git(at, "checkout", "-q", "develop")
    assert hooks.lane_done(bench / "lane-m2", at, "wip/lane") == 1 and (bench / "lane-m2").is_dir()
    assert hooks.main(["install", "--parent", str(tmp_path), "--bench", str(bench), "--python", sys.executable]) == 0
    git(at, "merge", "-q", "--no-ff", "wip/lane")
    assert not (bench / "lane-m2").exists()
    assert hooks.lane_done(bench, at, "wip/lane") == 1          # never a folder that is no -m2
