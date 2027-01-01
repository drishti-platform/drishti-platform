# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/cut.py, the version flip: on small repositories of its own (no build, no network), and the shipped table read for sense."""
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import cut  # noqa: E402

TABLE = """
release = "t1"
branch = "t1/cut"
early = ["drishti-lib"]
[versions]
lib = ["1.2.0", "1.3.0"]
app = ["0.4.0", "1.2.0"]
elements = ["4.2.0", "4.2.0"]
[names]
lib = "(?i)drishti[-.]lib"
app = "(?i)app"
[repos]
drishti-lib = { dirs = ["drishti-lib"], own = "lib" }
drishti-app = { dirs = ["other-name", "drishti-app"], own = "app" }
[pom-properties]
"drishti.lib.version" = "lib"
[pom-groups]
"com.ash.drishtiplatform.lib" = "lib"
[vendored]
product = "elements"
repo = "drishti-elements"
tag = "v4.2.0"
reference = "drishti-lib"
[vendored.places]
drishti-lib = "vendor/drishti-elements"
drishti-app = "vendor/drishti-elements"
[[edit]]
repo = "drishti-lib"
files = ["*pom.xml"]
text = "<version>@lib@</version>"
count = 2
[[edit]]
repo = "drishti-lib"
files = ["CHANGELOG.md"]
find = "## Unreleased\\n"
put = "## @lib@ (@DATE@)\\n"
count = 1
[[edit]]
repo = "drishti-app"
files = ["CHANGELOG.md"]
find = "## Unreleased\\n"
put = "## @app@ (@DATE@; with lib @lib@)\\n"
count = 1
[[edit]]
repo = "drishti-app"
files = ["pom.xml"]
text = "<drishti.lib.version>@lib@</drishti.lib.version>"
count = 1
[[edit]]
repo = "drishti-app"
files = ["module.yaml"]
text = "version: @app@\\n"
count = 1
[[edit]]
group = "landing"
repo = "drishti-app"
files = ["module.yaml"]
find = "title: App\\n"
put = "title: App\\nlanding: \\"route:a\\"\\n"
count = 1
[[run]]
repo = "drishti-app"
cmd = "{py} gen.py"
writes = ["GENERATED.md"]
[[later]]
name = "wheels"
do = "build them"
"""


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *cut.AUTHOR, *a], check=True, capture_output=True, text=True).stdout


def repo(d: Path, files: dict, branch="t1/cut") -> Path:
    for f, t in files.items():
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_text(t, encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", branch, str(d)], check=True)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "start")
    return d


@pytest.fixture
def lab(tmp_path):
    (tmp_path / "t.toml").write_text(TABLE, encoding="utf-8")
    p = tmp_path / "all"
    el = repo(p / "drishti-elements", {"a.js": "tagged\n"}, "main")
    git(el, "tag", "v4.2.0")
    v = {"vendor/drishti-elements/4.2.0/a.js": "tagged\n", "vendor/drishti-elements/4.2.0/built.js": "built\n"}
    repo(p / "drishti-lib", {"pom.xml": "<version>1.2.0</version>\n", "x/pom.xml": "<version>1.2.0</version>\n", "CHANGELOG.md": "## Unreleased\n- b\n\n## 1.2.0 (2025-01-01)\n", **v})
    repo(p / "drishti-app", {"pom.xml": "<p><drishti.lib.version>1.2.0</drishti.lib.version></p>\n", "module.yaml": "title: App\nversion: 0.4.0\n", "GENERATED.md": "old\n", "CHANGELOG.md": "## Unreleased\n- a\n\n## 0.4.0 (2025-01-01; with lib 1.2.0)\n",
                             "gen.py": "open('GENERATED.md','w').write(open('module.yaml').read())\n", "README.md": "Another tool 1.2.0 is fine here.\n", **v})
    return p


def run(lab, *a, date="2026-01-02"):
    return cut.main([*a, "--table", str(lab.parent / "t.toml"), "--parent", str(lab), "--date", date])


def change(d: Path, f: str, text: str):
    (d / f).parent.mkdir(parents=True, exist_ok=True)
    (d / f).write_text(text, encoding="utf-8")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "change")


def test_a_dry_run_writes_nothing_and_the_flip_commits_versions_and_landing_apart(lab, capsys):
    heads = [git(lab / r, "rev-parse", "HEAD") for r in ("drishti-lib", "drishti-app")]
    assert run(lab, "flip", "--dry-run") == 0
    assert "nothing written" in capsys.readouterr().out and [git(lab / r, "rev-parse", "HEAD") for r in ("drishti-lib", "drishti-app")] == heads
    assert not git(lab / "drishti-app", "status", "--porcelain")
    assert run(lab, "flip", "--commit") == 0
    app = lab / "drishti-app"
    assert (app / "module.yaml").read_text() == 'title: App\nlanding: "route:a"\nversion: 1.2.0\n' and "1.3.0" in (app / "pom.xml").read_text()
    assert "landing" in git(app, "show", "HEAD") and "version: 1.2.0" in (app / "GENERATED.md").read_text()
    assert git(app, "show", "--format=%s", "--name-only", "HEAD~1").split("\n\n") == ["t1 cut (drishti-app 1.2.0): documents written by their generators", "GENERATED.md\n"]
    assert "landing:" not in git(app, "show", "HEAD~2") and "GENERATED.md" not in git(app, "show", "--stat", "HEAD~2")
    assert not git(app, "status", "--porcelain") and not git(app, "tag")
    assert run(lab, "check") == 0
    capsys.readouterr()
    assert run(lab, "flip", "--commit") == 0 and capsys.readouterr().out.count("has the cut's commit already") == 2


@pytest.mark.parametrize("repo_,file,text,word", [
    ("drishti-lib", "y/pom.xml", "<version>1.2.0</version>\n", "is there 3 time(s), the table says 2"),
    ("drishti-lib", "docs.md", "the jar drishti-lib-1.2.0.jar\n", "docs.md:1: an old version is left"),
    ("drishti-app", "e/pom.xml", "<drishti.lib.version>1.1.0</drishti.lib.version>\n", "drishti.lib.version is 1.1.0"),
    ("drishti-app", "e/pom.xml", "<drishti.other.version>7.1</drishti.other.version>\n", "that the table doesn't know"),
    ("drishti-app", "e/pom.xml", "<groupId>com.ash.drishtiplatform.lib</groupId><artifactId>a</artifactId><version>1.0.9</version>\n", "is at 1.0.9"),
    ("drishti-app", "e/pom.xml", "<version>9.9.9-SNAPSHOT</version>\n", "a snapshot is left"),
    ("drishti-app", "vendor/drishti-elements/4.2.0/a.js", "edited\n", "1 file(s) are not those of the tag v4.2.0"),
    ("drishti-app", "vendor/drishti-elements/4.2.0/built.js", "edited\n", "1 file(s) are not those of the copy in drishti-lib"),
])
def test_what_the_table_does_not_know_stops_the_flip_before_anything_is_written(lab, capsys, repo_, file, text, word):
    change(lab / repo_, file, text)
    assert run(lab, "flip", "--commit") == 1
    assert word in capsys.readouterr().err
    assert all("t1 cut" not in git(lab / r, "log", "--format=%s") and not git(lab / r, "status", "--porcelain") for r in ("drishti-lib", "drishti-app"))


def test_a_changed_checkout_or_another_branch_stops_it(lab, capsys):
    (lab / "drishti-app" / "pom.xml").write_text("changed\n")
    assert run(lab, "flip") == 1 and "the checkout has changes" in capsys.readouterr().err
    git(lab / "drishti-app", "checkout", "-q", "--", "pom.xml")
    git(lab / "drishti-app", "switch", "-q", "-c", "develop")
    assert run(lab, "flip") == 1 and "is on develop" in capsys.readouterr().err


def test_a_generator_that_writes_outside_its_files_stops(lab, capsys):
    change(lab / "drishti-app", "gen.py", "open('ELSEWHERE.md','w').write('x')\n")
    assert run(lab, "flip") == 1 and "wrote outside its files: ELSEWHERE.md" in capsys.readouterr().err


def test_a_stop_while_committing_leaves_the_repository_as_it_was_and_the_same_command_goes_on(lab, capsys):
    good = (lab / "drishti-app" / "gen.py").read_text()
    change(lab / "drishti-app", "gen.py", "open('ELSEWHERE.md','w').write('x')\n")
    assert run(lab, "flip", "--commit") == 1 and "is as it was" in capsys.readouterr().err
    assert not git(lab / "drishti-app", "status", "--porcelain") and not (lab / "drishti-app" / "ELSEWHERE.md").exists()
    change(lab / "drishti-app", "gen.py", good)
    assert run(lab, "flip", "--commit") == 0 and "drishti-lib: has the cut's commit already" in capsys.readouterr().out


def test_one_repository_goes_first_with_its_own_date_and_the_flip_of_all_leaves_it_alone(lab, capsys):
    assert run(lab, "flip", "--commit", "--only", "drishti-lib", date="2026-01-01") == 0
    head = git(lab / "drishti-lib", "rev-parse", "HEAD")
    assert run(lab, "flip", "--commit") == 0 and "drishti-lib: has the cut's commit already" in capsys.readouterr().out
    assert git(lab / "drishti-lib", "rev-parse", "HEAD") == head and "(2026-01-01)" in (lab / "drishti-lib" / "CHANGELOG.md").read_text()
    assert run(lab, "check") == 0


def test_redate_changes_the_dated_lines_alone(lab, capsys):
    assert run(lab, "redate", "--commit") == 1 and "is not flipped yet" in capsys.readouterr().err
    assert run(lab, "flip", "--commit") == 0 and run(lab, "redate", "--commit", date="2026-01-09") == 0
    app = lab / "drishti-app"
    assert (app / "CHANGELOG.md").read_text() == "## 1.2.0 (2026-01-09; with lib 1.3.0)\n- a\n\n## 0.4.0 (2025-01-01; with lib 1.2.0)\n"
    assert git(app, "show", "--format=%s", "--name-only").split("\n\n") == ["t1 cut (drishti-app 1.2.0): dated 2026-01-09", "CHANGELOG.md\n"]
    assert "(2026-01-02)" in (lab / "drishti-lib" / "CHANGELOG.md").read_text()
    assert run(lab, "redate", "--commit", date="22 Dec") == 1


def test_trees_are_worktrees_on_the_cuts_branch(tmp_path, capsys):
    (tmp_path / "t.toml").write_text(TABLE, encoding="utf-8")
    for r in ("drishti-lib", "drishti-app", "drishti-elements"):
        repo(tmp_path / "from" / r, {"f": r}, "develop")
    assert cut.main(["trees", "--table", str(tmp_path / "t.toml"), "--from", str(tmp_path / "from"), "--parent", str(tmp_path / "cut")]) == 0
    assert git(tmp_path / "cut" / "other-name", "branch", "--show-current").strip() == "t1/cut" and (tmp_path / "cut" / "drishti-elements").is_symlink()
    capsys.readouterr()                                # a second folder finds the branch in use: it gets the same worktree
    assert cut.main(["trees", "--table", str(tmp_path / "t.toml"), "--from", str(tmp_path / "from"), "--parent", str(tmp_path / "two")]) == 0
    assert (tmp_path / "two" / "other-name").resolve() == tmp_path / "cut" / "other-name" and "on t1/cut already" in capsys.readouterr().out


DATED = '[[date]]\nrepo = "drishti-elements"\nfile = "CHANGELOG.md"\nline = "## @elements@ (@DATE@)"\n' \
        '[[date]]\nrepo = "drishti-ai"\nfile = "CHANGELOG.md"\nline = "## @ai@ (@DATE@)"\n'


def trees(tmp_path, parent="cut"):
    return cut.main(["trees", "--table", str(tmp_path / "t.toml"), "--from", str(tmp_path / "from"), "--parent", str(tmp_path / parent)])


def test_trees_give_every_repository_the_redate_dates_a_worktree_of_its_own_never_a_link_to_the_source(tmp_path):
    (tmp_path / "t.toml").write_text(TABLE + DATED, encoding="utf-8")
    for r in ("drishti-lib", "drishti-app", "drishti-elements", "drishti-ai"):
        repo(tmp_path / "from" / r, {"f": r, "CHANGELOG.md": "## Unreleased\n"}, "develop")
    assert trees(tmp_path) == 0
    for r in ("drishti-elements", "drishti-ai"):
        t = tmp_path / "cut" / r
        assert not t.is_symlink() and (t / ".git").is_file(), r + ": a worktree, so redate --commit commits on the cut's branch, never in the source clone"
        assert git(t, "branch", "--show-current").strip() == "t1/cut"
        assert git(tmp_path / "from" / r, "branch", "--show-current").strip() == "develop"


def test_trees_refuse_a_source_clone_that_is_on_the_cuts_branch_itself(tmp_path, capsys):
    (tmp_path / "t.toml").write_text(TABLE + DATED, encoding="utf-8")
    for r in ("drishti-lib", "drishti-app", "drishti-elements"):
        repo(tmp_path / "from" / r, {"f": r}, "develop")
    repo(tmp_path / "from" / "drishti-ai", {"f": "ai"}, "t1/cut")
    assert trees(tmp_path) == 1
    err = capsys.readouterr().err
    assert "drishti-ai" in err and "source clone" in err and "git -C " + str(tmp_path / "from" / "drishti-ai") + " switch" in err
    assert not (tmp_path / "cut" / "drishti-ai").exists()


def test_a_left_over_cut_branch_is_refused_with_the_command_that_fixes_it(tmp_path, capsys):
    (tmp_path / "t.toml").write_text(TABLE, encoding="utf-8")
    for r in ("drishti-lib", "drishti-app", "drishti-elements"):
        repo(tmp_path / "from" / r, {"f": r}, "develop")
    lib = tmp_path / "from" / "drishti-lib"
    git(lib, "branch", "t1/cut")                       # merged: nothing on it that develop lacks
    assert trees(tmp_path) == 1
    err = capsys.readouterr().err
    assert "left over" in err and f"git -C {lib} branch -d t1/cut" in err
    git(lib, "switch", "-q", "t1/cut")
    change(lib, "g", "more")
    git(lib, "switch", "-q", "develop")                # not merged: one commit only it has
    assert trees(tmp_path, "two") == 1
    err = capsys.readouterr().err
    assert "1 commit" in err and "worktree add" in err and "branch -D t1/cut" in err


def test_untrees_removes_the_cut_worktrees_and_deletes_the_merged_cut_branches_and_names_the_rest(tmp_path, capsys):
    (tmp_path / "t.toml").write_text(TABLE + DATED, encoding="utf-8")
    for r in ("drishti-lib", "drishti-app", "drishti-elements", "drishti-ai"):
        repo(tmp_path / "from" / r, {"f": r, "CHANGELOG.md": "## Unreleased\n"}, "develop")
    assert trees(tmp_path) == 0
    change(tmp_path / "cut" / "drishti-ai", "CHANGELOG.md", "## 0.1.0 (2026-01-09)\n")   # the redate's commit, not merged back
    untrees = ["untrees", "--table", str(tmp_path / "t.toml"), "--from", str(tmp_path / "from"), "--parent", str(tmp_path / "cut")]
    assert cut.main(untrees) == 1
    err = capsys.readouterr().err
    assert "drishti-ai: t1/cut has 1 commit(s)" in err and "drishti-lib" not in err
    assert not (tmp_path / "cut" / "drishti-lib").exists() and not git(tmp_path / "from" / "drishti-lib", "branch", "--list", "t1/cut").strip()
    ai = tmp_path / "from" / "drishti-ai"
    git(ai, "merge", "-q", "t1/cut")                   # released: the branch is merged
    assert cut.main(untrees) == 0 and not git(ai, "branch", "--list", "t1/cut").strip()
    assert trees(tmp_path) == 0, "a new cut starts with no left-over branch"


def test_untrees_names_a_cut_branch_that_another_worktree_holds(tmp_path, capsys):
    (tmp_path / "t.toml").write_text(TABLE, encoding="utf-8")
    for r in ("drishti-lib", "drishti-app", "drishti-elements"):
        repo(tmp_path / "from" / r, {"f": r}, "develop")
    lib = tmp_path / "from" / "drishti-lib"
    git(lib, "worktree", "add", "-q", "-b", "t1/cut", str(tmp_path / "early"))      # flipped early in a worktree of its own
    assert trees(tmp_path) == 0 and (tmp_path / "cut" / "drishti-lib").is_symlink()
    capsys.readouterr()
    assert cut.main(["untrees", "--table", str(tmp_path / "t.toml"), "--from", str(tmp_path / "from"), "--parent", str(tmp_path / "cut")]) == 1
    err = capsys.readouterr().err
    assert f"drishti-lib: t1/cut is checked out in the worktree {tmp_path / 'early'}" in err and "0 commit" not in err


@pytest.mark.parametrize("table", ["cut-i12.toml", "cut-s13.toml", "cut-s14.toml", "cut-s15.toml"])
def test_the_shipped_table_is_whole(table):
    t = tomllib.loads((ROOT / "drill" / table).read_text(encoding="utf-8"))
    used = {v for e in t["edit"] for k in ("text", "find", "put", "sub") for v in re.findall(r"@([A-Za-z]+)@", e.get(k, ""))} - {"DATE"}
    assert used <= set(t["versions"]) and set(t["names"]) >= used - {"elements", "apidev"}
    assert {e["repo"] for k in ("edit", "run", "stays") for e in t[k]} <= set(t["repos"])
    assert all(("text" in e) + ("find" in e and "put" in e) + ("regex" in e and "sub" in e) == 1 and e["files"] and e["count"] for e in t["edit"])
    assert set(t["pom-properties"].values()) | set(t["pom-groups"].values()) <= set(t["versions"])
    assert [s["name"] for s in t["later"]][:2] == ["compile-chain", "wheels"] and all(s["why"] for s in t["stays"])


def test_the_script_never_pushes_or_tags():
    text = (ROOT / "drill" / "cut.py").read_text(encoding="utf-8")
    assert not re.search(r', "(push|tag)"', text)


def test_the_cut_points_every_pending_application_row_at_the_release_key_and_check_finds_one_left():
    text = ("releases:\n  s9:\n    status: pending\n    framework: x\napplications:\n  a.app:\n    repo: a\n    releases:\n"
            "      1.1.0:\n        status: pending\n        note: \"on framework i9\"\n        framework: i9\n        module: v1.1.0\n"
            "      1.0.0:\n        status: released\n        framework: i8\n        module: v1.0.0\n"
            "  b.app:\n    releases:\n      0.2.0:\n        status: pending\n        framework: s9\n")
    new, moved = cut.app_rows(text, "s9")
    assert moved == ["a.app@1.1.0: i9 -> s9"] and new == text.replace("        framework: i9\n", "        framework: s9\n")
    assert "framework: i8" in new and "    framework: x\n" in new           # released rows and the release rows themselves stay
    assert cut.app_rows(new, "s9")[1] == [] and cut.app_row_problems(new, "s9") == []
    assert cut.app_row_problems(text, "s9") == ["drishti-platform: platform.yaml: the pending application row a.app@1.1.0: i9 -> s9 (the release key is s9)"]


def test_the_newest_table_regenerates_the_generated_files_and_the_application_rows():
    newest = max((ROOT / "drill").glob("cut-s*.toml"), key=lambda p: int(p.stem.removeprefix("cut-s")))
    runs = [(r["repo"], r.get("cmd") or r["builtin"]) for r in tomllib.loads(newest.read_text(encoding="utf-8"))["run"]]
    assert ("drishti", "{py} tools/drishti.py admin capacity-workbook") in runs and ("drishti", "{py} tools/test_tags.py --write") in runs
    index = [c for r, c in runs if r == "drishti-platform"]
    assert index.index("app-rows") < index.index("{py} make_compatibility.py")


def test_the_s15_table_dates_ai_and_elements_and_runs_the_capacity_command():
    t = tomllib.loads((ROOT / "drill" / "cut-s15.toml").read_text(encoding="utf-8"))
    assert {d["repo"]: d["file"] for d in t["date"]} == {"drishti-ai": "CHANGELOG.md", "drishti-elements": "CHANGELOG.md"}
    assert all("@DATE@" in d["line"] for d in t["date"])
    assert any(r["cmd"].endswith("tools/drishti.py admin capacity-workbook") for r in t["run"])


def test_redate_dates_a_repository_the_flip_leaves_alone_and_rehearse_writes_only_its_copies(tmp_path, monkeypatch, capsys):
    lab = tmp_path / "lab"
    side = repo(lab / "drishti-side", {"CHANGELOG.md": "# Changelog\n\n## 3.0.0 (unreleased)\n"}, "main")
    ix = repo(lab / "drishti-platform", {"platform.yaml": "releases:\n  t1:\n    date: unreleased\n"}, "main")
    (tmp_path / "t.toml").write_text('release = "t1"\nbranch = "main"\n[versions]\nside = ["3.0.0", "3.0.0"]\n[repos]\ndrishti-platform = { dirs = ["drishti-platform"], own = "" }\n'
                                     '[[edit]]\nrepo = "drishti-platform"\nfiles = ["platform.yaml"]\ntext = "x"\ncount = 0\n'
                                     '[[date]]\nrepo = "drishti-side"\nfile = "CHANGELOG.md"\nline = "## @side@ (@DATE@)"\n', encoding="utf-8")
    git(ix, "commit", "-q", "--allow-empty", "-m", "t1 cut: versions, pins and manifests")
    sys.path.insert(0, str(ROOT))
    from release import docs_gate
    seen = []
    monkeypatch.setattr(docs_gate, "run_rows", lambda ctx, only: seen.append((ctx.sources, only)) or [("D4", "notes", True, "")])
    out = tmp_path / "copies"
    rc = cut.main(["rehearse", "--table", str(tmp_path / "t.toml"), "--parent", str(lab), "--date", "2026-01-09", "--out", str(out)])
    assert rc == 0, capsys.readouterr()
    assert "## 3.0.0 (2026-01-09)" in (out / "drishti-side" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 3.0.0 (unreleased)" in (side / "CHANGELOG.md").read_text(encoding="utf-8") and seen == [(out.resolve(), ["D4", "D6"])]       # D5 reads the build: the gate judges it at publish
    assert cut.main(["rehearse", "--table", str(tmp_path / "t.toml"), "--parent", str(lab), "--date", "2026-01-09", "--out", str(out)]) == 1      # never over old copies
