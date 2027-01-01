# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""tools/hygiene.py on a toy repository. The forbidden words are put together here, so this file does not hold them."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import hygiene  # noqa: E402

MODEL = "son" + "net"
ASSISTANT = "cla" + "ude"
PLAN = "S" + "16"
ROW = "K-" + "10"
HOME = "/home/someone/" + "IdeaProjects/x"
TRAILER = "Co-" + "Authored-By: A Helper <h@example.com>"


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name, text, message):
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", message)


def world(tmp_path):
    subprocess.run(["git", "init", "-q", "-b", "develop", str(tmp_path)], check=True)
    commit(tmp_path, "old.txt", f"{PLAN} was already here\n", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def whats(repo, **kw):
    return sorted(what.split(" ")[0] + " " + where.split(":")[0].split(" ")[0] for where, what in hygiene.check(repo, "develop", **kw))


def test_a_clean_branch_and_the_lines_the_base_already_had_pass(tmp_path):
    repo = world(tmp_path)
    commit(repo, "a.txt", "plain words, UTF-8, 1E-01, an S3 bucket\n", "Read the folder once")
    assert hygiene.check(repo, "develop") == []
    assert hygiene.main(["--repo", str(repo), "--base", "develop"]) == 0


def test_every_kind_is_found_in_a_message_and_in_an_added_line(tmp_path):
    repo = world(tmp_path)
    commit(repo, "a.txt", f"x\nfixed for {PLAN}\nrow {ROW}\nasked {MODEL}\nsee {HOME}\n", f"Fix of {ROW}\n\n{TRAILER}\nfrom {HOME}")
    found = hygiene.check(repo, "develop")
    assert [w for where, w in found if where == "a.txt:2"] == [f"plan code {PLAN}"]
    assert [w for where, w in found if where == "a.txt:3"] == [f"plan code {ROW}"]
    assert [w for where, w in found if where == "a.txt:4"] == [f"AI name {MODEL}"]
    assert any(where == "a.txt:5" and w.startswith("personal path") for where, w in found)
    messages = [w for where, w in found if where.startswith("commit ")]
    assert f"plan code {ROW}" in messages and "attribution line" in messages and any(w.startswith("personal path") for w in messages)
    assert hygiene.main(["--repo", str(repo), "--base", "develop"]) == 1


def test_a_model_identifier_may_stand_in_code_but_not_in_a_message(tmp_path):
    repo = world(tmp_path)
    ident = f"{ASSISTANT}-{MODEL}-5"
    commit(repo, "provider.yaml", f"model: {ident}\nfolder: .{ASSISTANT}/\n", "Add a provider setting")
    assert hygiene.check(repo, "develop") == []
    commit(repo, "b.txt", "y\n", f"Try {ident}")
    assert whats(repo) == ["AI commit"]


def test_file_names_merge_subjects_and_allowed_lines(tmp_path):
    repo = world(tmp_path)
    commit(repo, f"{PLAN}.txt", "kept wording S" + "17\n", "Add a note")
    assert whats(repo, allow=["kept wording"]) == [f"file {PLAN}.txt"]
    git(repo, "checkout", "-q", "develop")
    commit(repo, "c.txt", "z\n", "more")
    git(repo, "checkout", "-q", "work")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge develop into s" + "16/develop", "develop")
    assert whats(repo, allow=["kept wording"]) == [f"file {PLAN}.txt"]


def test_a_repository_without_a_base_cannot_be_judged(tmp_path):
    assert hygiene.main(["--repo", str(world(tmp_path))]) == 2
