# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""tools/reconcile.py on two toy repositories: each of the five checks finds its planted fault, and a tidy set-up is clean."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import reconcile as rc  # noqa: E402


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name):
    (repo / name).write_text(name + "\n", encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)
    return git(repo, "rev-parse", "HEAD")


def world(tmp_path):
    """Two bare origins and their integration clones under integ/, on s9/develop."""
    parent = tmp_path / "integ"
    for name in ("one", "two"):
        bare, clone = tmp_path / "origin" / f"{name}.git", parent / name
        subprocess.run(["git", "init", "-q", "--bare", "-b", "develop", str(bare)], check=True)
        subprocess.run(["git", "clone", "-q", str(bare), str(clone)], check=True, capture_output=True)
        git(clone, "checkout", "-q", "-B", "develop")
        commit(clone, "base")
        git(clone, "push", "-q", "origin", "develop", "develop:s9/develop")
        git(clone, "checkout", "-q", "-b", "s9/develop", "origin/s9/develop")
    return parent


def lane_clone(tmp_path, name):
    lane = tmp_path / "lanes" / "a" / name
    subprocess.run(["git", "clone", "-q", "-b", "s9/develop", str(tmp_path / "origin" / f"{name}.git"), str(lane)], check=True, capture_output=True)
    return lane


def run(tmp_path, parent, **kw):
    return rc.reconcile("s9", parent, lanes=tmp_path / "lanes", **kw)


def test_a_tidy_set_up_is_clean(tmp_path):
    parent = world(tmp_path)
    lane_clone(tmp_path, "one")
    assert run(tmp_path, parent) == []
    assert rc.main(["--release", "s9", "--parent", str(parent)]) == 0


def test_the_output_says_how_old_the_answers_are_unless_it_fetched(tmp_path, capsys):
    parent = world(tmp_path)
    assert rc.main(["--release", "s9", "--parent", str(parent)]) == 0
    assert "as of the last fetch" in capsys.readouterr().out
    assert rc.main(["--release", "s9", "--parent", str(parent), "--fetch"]) == 0
    assert "as of the last fetch" not in capsys.readouterr().out


def test_an_unmerged_remote_branch_is_listed_until_its_patches_are_integrated(tmp_path):
    parent = world(tmp_path)
    one = parent / "one"
    git(one, "checkout", "-q", "-b", "work")
    sha = commit(one, "feature")
    git(one, "push", "-q", "origin", "work:wip/s9-feature", "work:wip/s90-other-release")
    git(one, "checkout", "-q", "s9/develop")
    assert [(f.check, f.repo, f.what) for f in run(tmp_path, parent)] == [("remote", "one", "wip/s9-feature")]
    assert rc.main(["--release", "s9", "--parent", str(parent)]) == 1
    git(one, "cherry-pick", sha)                                                          # the same patch in another commit
    git(one, "push", "-q", "origin", "s9/develop")
    assert run(tmp_path, parent) == []


def test_work_only_in_a_lane_clone_is_listed_even_in_a_clone_of_a_clone(tmp_path):
    parent = world(tmp_path)
    lane = lane_clone(tmp_path, "one")
    git(lane, "checkout", "-q", "-b", "local-only")
    commit(lane, "unpushed")
    copy = tmp_path / "lanes" / "b" / "one"
    subprocess.run(["git", "clone", "-q", str(lane / ".git"), str(copy)], check=True, capture_output=True)
    git(copy, "checkout", "-q", "-b", "second")
    commit(copy, "further")
    assert {(f.check, f.what) for f in run(tmp_path, parent)} == {("local", "local-only"), ("local", "second")}
    known = tmp_path / "known.tsv"
    known.write_text("one\tlocal-only\tkept as an experiment\none\tsecond\tsame\n", encoding="utf-8")
    assert run(tmp_path, parent, known=known) == []
    git(lane, "push", "-q", "origin", "local-only")
    git(parent / "one", "fetch", "-q")
    assert {f.what for f in run(tmp_path, parent)} == {"second"}


def test_develop_not_forward_merged_is_listed(tmp_path):
    parent = world(tmp_path)
    one = parent / "one"
    git(one, "checkout", "-q", "develop")
    commit(one, "released-fix")
    git(one, "push", "-q", "origin", "develop")
    assert [(f.check, f.repo) for f in run(tmp_path, parent)] == [("forward", "one")]


def test_plan_rows_need_their_evidence_and_merged_rows_no_worktree(tmp_path):
    parent = world(tmp_path)
    one = parent / "one"
    head = git(one, "rev-parse", "HEAD")
    git(one, "worktree", "add", "-q", "-b", "wip/s9-done", str(tmp_path / "lanes" / "done"), "s9/develop")
    git(one, "push", "-q", "origin", "s9/develop:wip/s9-work")
    plan = tmp_path / "plan.md"
    plan.write_text("| id | what | state | evidence |\n|---|---|---|---|\n"
                    f"| A-1 | x | merged | wip/s9-done, {head[:10]} |\n"
                    "| A-2 | x | merged | deadbeef00 |\n"
                    "| A-3 | x | building | wip/s9-nowhere |\n"
                    "| A-4 | x | gated | wip/s9-work |\n"
                    "| A-6 | x | building | s9/develop |\n"
                    "| A-5 | x | open | - |\n", encoding="utf-8")
    assert [(f.check, f.what) for f in run(tmp_path, parent, plan=plan)] == [("plan", "A-2"), ("plan", "A-3"), ("plan", "A-6"), ("worktree", "A-1")]


def test_a_plan_without_state_and_a_parent_without_clones_are_not_passes(tmp_path):
    parent = world(tmp_path)
    plan = tmp_path / "plan.md"
    plan.write_text("| id | what |\n|---|---|\n| A-1 | x |\n", encoding="utf-8")
    assert [f.check for f in run(tmp_path, parent, plan=plan)] == ["plan"]
    (tmp_path / "empty").mkdir()
    assert rc.main(["--release", "s9", "--parent", str(tmp_path / "empty")]) == 2
