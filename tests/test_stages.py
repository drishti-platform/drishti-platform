# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/stages.py: a leg counts for the final commits only when nothing it reads has changed since it ran."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import stages  # noqa: E402

REPOS = sorted({r for leg in stages.READS for r in stages.reads(leg)})


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def commit(d, name):
    (d / name).parent.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(name + str(len(git(d, "log", "--oneline")) if (d / ".git" / "refs" / "heads").exists() and list((d / ".git" / "refs" / "heads").iterdir()) else ""))
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", name)


def own_drill(root, parts, tests):
    """The state of the framework's own drill: part -> passed, and (test, outcome) in the order they ended."""
    d, sha = root / "drishti/data/drill", git(root / "drishti", "rev-parse", "HEAD")
    d.mkdir(parents=True, exist_ok=True)
    (root / "drishti/.git/info").mkdir(exist_ok=True)
    (root / "drishti/.git/info/exclude").write_text("data/\n")
    (d / "lanes-state.json").write_text(json.dumps({p: {"passed_at": sha} if ok else {} for p, ok in parts.items()}))
    (d / "journal.jsonl").write_text("".join(json.dumps({"id": i, "outcome": o, "commit": sha}) + "\n" for i, o in tests))


@pytest.fixture
def lab(tmp_path):
    root, logs = tmp_path / "root", tmp_path / "base" / "spine"
    logs.mkdir(parents=True)
    for r in REPOS:
        (root / r).mkdir(parents=True)
        git(root / r, "init", "-q")
        commit(root / r, "f.txt")
    own_drill(root, {}, [])
    for leg in stages.LEGS:
        assert stages.begin(logs, root, leg) == 0
        if leg == "stores":
            (logs / "stores.tsv").write_text("".join(f"{time.strftime('%F %T')}\t{x}\t0\t1\n" for x in (*stages.BLOCKING, *stages.KNOWN)))
        assert stages.end(logs, root, leg, 0) == 0
    return root, logs


def verdict(lab, capsys, *, docs_ok=False):
    root, logs = lab
    capsys.readouterr()
    rc = stages.judge(logs.parent, root, stages.commits(root), docs_ok)
    out = capsys.readouterr().out.splitlines()
    return rc, {x.split()[1].rstrip(":").split("/")[0] for x in out if x.startswith("RED")}


def test_every_leg_says_what_it_reads():
    assert set(stages.READS) == set(stages.LEGS)
    assert all((ROOT / p).is_file() for leg in stages.LEGS for p in stages.reads(leg)["drishti-platform"])


def test_green_on_the_final_commits(lab, capsys):
    assert verdict(lab, capsys) == (0, set())


@pytest.mark.parametrize("repo, name, red", [
    ("drishti-banking", "modules/banking/java/A.java", {"rupaka", "app1"}),
    ("drishti-banking", "testdata/market-risk/x.gz", {"libs", "rupaka", "app1"}),
    ("drishti-rupaka", "tools/app.py", {"rupaka", "on", "app1"}),
    ("drishti-rupaka", "console-plugin/rupaka/routes/a.py", set(stages.LEGS) - {"libs", "extras"}),
    ("drishti-genui-sample", "a.py", {"extras"}),
    ("drishti", "kernel/A.java", set(stages.LEGS) - {"libs", "extras"}),
    ("drishti-rachana", "a.java", set(stages.LEGS)),
    ("drishti-platform", "drill/legs/app1.sh", {"app1"}),
    ("drishti-platform", "drill/app1_reds.py", {"app1"}),
    ("drishti-platform", "README.md", set()),
])
def test_a_change_after_the_run_makes_the_legs_red_that_read_it(lab, capsys, repo, name, red):
    commit(lab[0] / repo, name)
    assert verdict(lab, capsys) == (int(bool(red)), red)


def test_documents_alone_count_only_when_allowed(lab, capsys):
    commit(lab[0] / "drishti-genomics", "docs/a.md")
    assert verdict(lab, capsys) == (1, {"app2"})
    assert verdict(lab, capsys, docs_ok=True) == (0, set())


def test_a_red_or_missing_leg_and_a_clone_off_the_final_commit_are_red(lab, capsys):
    root, logs = lab
    f = logs / "legs-shas.jsonl"
    f.write_text("\n".join(x for x in f.read_text().splitlines() if json.loads(x)["leg"] != "ai") + "\n")
    stages.begin(logs, root, "on")
    assert stages.end(logs, root, "on", 7) == 0
    assert verdict(lab, capsys) == (1, {"ai", "on"})
    final = {**stages.commits(root), "drishti-risk": "0" * 40}
    with pytest.raises(SystemExit):
        stages.judge(logs.parent, root, final, False)
    assert "RED  drishti-risk" in capsys.readouterr().out


def test_a_clone_that_moves_under_its_leg_is_red_and_one_it_does_not_read_may_move(lab, capsys):
    root, logs = lab
    stages.begin(logs, root, "extras")
    commit(root / "drishti-banking", "a")
    assert stages.end(logs, root, "extras", 0) == 0
    stages.begin(logs, root, "extras")
    commit(root / "drishti-genui-sample", "a")
    assert stages.end(logs, root, "extras", 0) == 1
    stages.begin(logs, root, "app2")
    (root / "drishti-genomics" / "f.txt").write_text("changed")
    assert stages.end(logs, root, "app2", 0) == 1 and "holds changed files" in capsys.readouterr().out


@pytest.mark.parametrize("store, rc, red", [("postgres", "1", set()), ("aerospike", None, set()), ("iceberg", "1", {"stores"}), ("files", None, {"stores"}), ("delta", "1", {"stores"})])
def test_postgres_and_aerospike_do_not_block_and_are_never_green_the_other_stores_block(lab, capsys, store, rc, red):
    root, logs = lab
    f = logs / "stores.tsv"
    f.write_text("".join(x.replace(f"{store}\t0", f"{store}\t{rc}") + "\n" for x in f.read_text().splitlines() if rc or f"\t{store}\t" not in x))
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == int(bool(red))
    out = capsys.readouterr().out
    green, known = out.split(stages.HEADING)
    said = f"stores/{store}: {'rc 1' if rc else 'not run'}"
    assert (f"RED  {said}" in green) == bool(red) and (f"     {said}" in known) == (not red) and f"OK   stores/{store}" not in out
    assert "lake-containers: not run" in known


REFUSED = "  reference/desk: failed /x/lakes/demo.yaml: format files: delta, iceberg, postgres or aerospike\n  reference/desk: 600 rows over 60 days (failed)\n"


def files_red(logs, text, *, store="files", ended=True):
    f, at = logs / "stores.tsv", ""
    for x in f.read_text().splitlines():
        at = x.split("\t")[0] if f"\t{store}\t" in x else at
    f.write_text(f.read_text().replace(f"{store}\t0", f"{store}\t1"))
    (logs / "files-run").mkdir(exist_ok=True)
    (logs / "files-run/a.BUILD-failed.log").write_text(text + (f"{at.replace(' ', 'T')} lake_cache: exit 1 after 42 s\n" if ended else "2026-01-01T00:00:00 lake_cache: exit 1 after 42 s\n"))


def test_the_refused_lake_on_plain_files_stands_under_its_own_heading(lab, capsys):
    root, logs = lab
    files_red(logs, REFUSED + "  worldlake/oecd/series: failed /x/lakes/world.yaml: format files: delta, iceberg, postgres or aerospike\n  oecd/series in worldlake: 9 rows over 1 day (failed)\n")
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == 0
    strict, known = capsys.readouterr().out.split(stages.FILES_HEADING)
    assert "stores/files" not in strict and "stores/files: RED rc 1" in known and "one of 2 tables refused" in known


@pytest.mark.parametrize("what", ["another failure beside it", "a table lost without the refusal", "a traceback", "no failure named", "the log of another run", "no log", "two logs", "iceberg refused", "the code moved"])
def test_any_other_red_of_the_files_store_or_of_another_store_stops(lab, capsys, what):
    root, logs = lab
    text = {"another failure beside it": REFUSED + "  market/fx: failed no space left on device\n", "a table lost without the refusal": REFUSED + "  market/fx: 9 rows over 1 day (failed)\n",
            "a traceback": REFUSED + "Traceback (most recent call last):\n", "no failure named": ""}.get(what, REFUSED)
    files_red(logs, text, store="iceberg" if what == "iceberg refused" else "files", ended=what != "the log of another run")
    if what == "no log":
        (logs / "files-run/a.BUILD-failed.log").unlink()
    if what == "two logs":
        (logs / "files-run/b.BUILD-failed.log").write_text(text)
    if what == "the code moved":
        commit(root / "drishti-lake", "java/x")
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == 1
    out = capsys.readouterr().out
    assert stages.FILES_HEADING not in out and f"RED  stores/{'iceberg' if what == 'iceberg refused' else 'files'}: rc 1" in out


def test_a_side_part_counts_on_the_final_commit_only(lab, tmp_path, capsys):
    root, logs = lab
    sha, counted = stages.commits(root)["drishti-lake"], tmp_path / "counted.tsv"
    for line, word in ((f"lake-containers\t{sha}\t0\tx.log\n", "OK   lake-containers"), (f"lake-containers\t{sha}\t1\tx.log\n", "     lake-containers: rc 1"),
                       ("lake-containers\t" + "0" * 40 + "\t0\tx.log\n", "     lake-containers: not run")):
        counted.write_text(line)
        capsys.readouterr()
        assert stages.judge(logs.parent, root, stages.commits(root), False, counted) == 0 and word in capsys.readouterr().out


def test_the_accepted_red_of_app1_stands_under_its_own_heading(lab, capsys):
    root, logs = lab
    (logs / "proof-legs").mkdir(exist_ok=True)
    (logs / "proof-legs/app1-known-red.tsv").write_text("a.BTest.c\texpected: 1\n")
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == 0
    green, red = capsys.readouterr().out.split(stages.RED_HEADING)
    assert "a.BTest.c" not in green and "app1: RED a.BTest.c | expected: 1" in red


def junit(folder, cls, tests):
    """One JUnit report: test -> None (passed), "skipped" or the words of its failure."""
    folder.mkdir(parents=True, exist_ok=True)
    body = "".join(f'<testcase classname="{cls}" name="{n}">' + ("" if w is None else "<skipped/>" if w == "skipped" else f'<failure message="{w}"/>') + "</testcase>" for n, w in tests.items())
    (folder / f"TEST-{cls}.xml").write_text(f"<testsuite>{body}</testsuite>")


@pytest.mark.parametrize("what, rc", [
    ("settled", 0), ("settled but for the known one", 0), ("another corrected test red with the known words", 1), ("a corrected test left out", 1), ("another number", 1), ("two numbers", 1), ("another product file", 1), ("the golden did not run on the last pack", 1), ("the golden red on the last pack", 1), ("another class red", 1), ("other words", 1), ("the goldens red", 1), ("the goldens passed for another build", 1), ("no browser part", 1), ("the browser part red", 1), ("a red test in the browser report", 1), ("a browser red green again", 0), ("a browser red red again", 1), ("a browser red skipped again", 1), ("another test green again", 1), ("a browser red green again on another commit", 1), ("a file not repeated whole", 1), ("the known browser red", 0), ("the known browser red with other words", 1), ("no console report", 1), ("the console part on another commit", 1), ("the console part never ran on the finals", 1), ("the corrected class still red", 1), ("skipped when corrected", 1),
    ("corrected on another commit", 1), ("no corrected run", 1), ("a report missing", 1), ("a skipped integration test", 1), ("no evidence", 1), ("a clone moved while it ran", 1)])
def test_a_red_app1_stands_only_with_the_two_named_reds_and_their_green_repeat(lab, capsys, monkeypatch, what, rc):
    root, logs = lab
    at, hot = logs.parent / "apps/proof-legs", f"{stages.APP1_WORDS} (but was: x)"
    bank, (number, old, new) = root / "drishti-banking", stages.APP1_NUMBER
    commit(bank, number)
    (bank / number).write_text(f"hot: 10\nrequest-seconds: {old}   # words\n")
    git(bank, "commit", "-q", "-am", "before")
    was = stages.commits(root)["drishti-banking"]
    stages.begin(logs, root, "rupaka")
    stages.end(logs, root, "rupaka", 0)
    stages.begin(logs, root, "app1")
    if what == "a clone moved while it ran":
        commit(root / "drishti-tools", "g.txt")
    stages.end(logs, root, "app1", 1)
    text = (bank / number).read_text().replace(old, {"another number": new.replace("600", "900")}.get(what, new))
    (bank / number).write_text(text.replace("hot: 10", "hot: 9") if what == "two numbers" else text)
    git(bank, "commit", "-q", "-am", "after")
    if what == "another product file":
        commit(bank, "modules/banking/java/A.java")
    lines = [f"drishti-banking\t{was}\t{stages.commits(root)['drishti-banking']}\tapp1-classes\t{f}\n" for f in (number, *(["modules/banking/java/A.java"] if what == "another product file" else []))]
    monkeypatch.setattr(stages, "MOVES", logs.parent / "moves.tsv")
    stages.MOVES.write_text("".join(lines))
    reds = {"one": hot if what != "other words" else "expected: 1", "two": hot, "three": None}
    kn, kw = stages.APP1_KNOWN[0].rpartition(".")[2], f"x {stages.APP1_KNOWN[1]} y"
    reds[kn] = reds.pop("two")
    junit(at / "app1-it", stages.APP1_TEST, reds)
    junit(at / "app1-it", "a.OtherTest", {"o": {"another class red": hot, "a skipped integration test": "skipped"}.get(what)})
    n, skips = 2 + (what == "another class red"), int(what == "a skipped integration test")
    (at / "app1-it/it.log").write_text(f"[INFO] Tests run: 1, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 1 s\n[ERROR] Tests run: {4 + (what == 'a report missing')}, Failures: {n}, Errors: 0, Skipped: {skips}\n")
    if what != "no corrected run":
        for c in stages.APP1_CLASSES[1:]:
            if (c, what) != ("PackagedVarGoldenTest", "the golden did not run on the last pack"):
                junit(at / "app1-classes", f"a.{c}", {"g": "VaR differs" if (c, what) == ("PackagedVarGoldenTest", "the golden red on the last pack") else None})
        junit(at / "app1-classes", stages.APP1_TEST, {"one": {"another corrected test red with the known words": kw}.get(what), kn: {"the corrected class still red": hot, "skipped when corrected": "skipped", "settled but for the known one": kw}.get(what), **({} if what == "a corrected test left out" else {"three": None})})
        (at / "app1-classes/commit").write_text("f" * 40 if what == "corrected on another commit" else stages.commits(root)["drishti-banking"])
    parts = [{"part": p, "outcome": "failed" if p == "goldens" else "passed", "key": "k"} for p in stages.APP1_PARTS] + [{"part": "it", "outcome": "failed", "key": "k"}]
    if what != "the goldens red":
        parts.append({"part": "goldens", "outcome": "passed", "key": "other" if what == "the goldens passed for another build" else "k"})
    if what != "no evidence":
        (at / "app1-parts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in parts))
    if what != "the console part never ran on the finals":
        later = [{"part": "lake", "outcome": "passed", "key": "f"}] + [{"part": p, "outcome": "failed" if (p, what) == ("browser", "the browser part red") else "passed", "key": "f"} for p in stages.APP1_LATER if (p, what) != ("browser", "no browser part")]
        (at / "app1-final.jsonl").write_text("".join(json.dumps(p) + "\n" for p in parts + later))
        at_ = stages.commits(root)
        if what == "the console part on another commit":
            commit(root / "drishti-rupaka", "console-plugin/a.js")
            at_ = stages.commits(root)
            git(root / "drishti-rupaka", "reset", "-q", "--hard", "HEAD~1")
        (at / "app1-final.commits").write_text(json.dumps(at_))
        for p in ("console", "browser"):
            if (p, what) != ("console", "no console report"):
                junit(at / "x", p, {"t": "boom" if p == "browser" and ("browser red" in what or what in ("a red test in the browser report", "another test green again")) else None})
                (at / f"x/TEST-{p}.xml").rename(at / f"app1-final.{p}.xml")
        kb, kbw = next(iter(stages.APP1_BROWSER_KNOWN.items()))
        if "again" in what or what in ("a file not repeated whole", "the known browser red", "the known browser red with other words"):
            known = "the known" in what
            cls, name = kb.rsplit(".", 1) if known else ("browser", "t")
            junit(at / "x", cls, {name: kbw.replace("'", "&apos;") if known else "boom", "v": None})
            (at / f"x/TEST-{cls}.xml").rename(at / "app1-final.browser.xml")
            junit(at / "x", cls, {"u" if what == "another test green again" else name: {"a browser red red again": "boom", "a browser red skipped again": "skipped", "the known browser red": kbw.replace("'", "&apos;"),
                                  "the known browser red with other words": "a name was shown"}.get(what), **({} if what == "a file not repeated whole" else {"v": None})})
            (at / f"x/TEST-{cls}.xml").rename(at / "app1-final.browser.again.xml")
            (at / "app1-final.browser.again.commits").write_text(json.dumps({**stages.commits(root), **({"drishti-banking": was} if what.endswith("again on another commit") else {})}))
            f = at / "app1-final.jsonl"                            # the journal says what the part's report says: failed
            f.write_text("".join(json.dumps({**x, "outcome": "failed"} if (x["part"], x["key"]) == ("browser", "f") else x) + "\n" for x in map(json.loads, f.read_text().splitlines())))
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == rc
    out = capsys.readouterr().out
    assert (f"app1: RED {stages.APP1_KNOWN[0]}" in out) == (what == "settled but for the known one")
    assert (f"app1: RED {next(iter(stages.APP1_BROWSER_KNOWN))}" in out) == (what == "the known browser red")
    assert (stages.APP1_HEADING in out) == (rc == 0) and "OK   app1" not in out and (rc == 0 or "RED  app1" in out)


@pytest.mark.parametrize("rows, rc", [("N-tools\tgreen again\tr.log\tby its own command\nt::b\tknown red\tr.log\tthe path guard\n", 0), ("N-tools\tgreen again\tr.log\tx\n", 1),
                                      ("N-tools\tgreen again\tr.log\tx\nt::b\tknown red\tgone.log\tx\n", 1), ("N-tools\tfine\tr.log\tx\nt::b\tknown red\tr.log\tx\n", 1), (None, 1)])
def test_what_the_frameworks_own_drill_left_red_needs_a_repeat_or_a_name(lab, capsys, rows, rc):
    root, logs = lab
    own_drill(root, {"N-java": True, "N-tools": False}, [("t::a", "failed"), ("t::a", "passed"), ("t::b", "failed"), ("t::c", "skipped")])
    (logs.parent / "r.log").write_text("x")
    if rows:
        (logs.parent / "fw-repeats.tsv").write_text(rows)
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == rc
    out = capsys.readouterr().out
    assert "t::a" not in out and "t::c" not in out and "N-java" not in out
    if rc == 0:
        assert "RED t::b: known red" in out.split(stages.FW_HEADING)[1]
    else:
        assert "RED  framework: " in out


def test_without_the_state_of_its_own_drill_the_framework_is_red(lab, capsys):
    root, logs = lab
    (root / "drishti/data/drill/lanes-state.json").unlink()
    assert stages.judge(logs.parent, root, stages.commits(root), False) == 1


@pytest.mark.parametrize("what", ["exact", "a file more", "a file less", "another commit after", "its own leg red", "a document after it", "code after it", "a named file after it"])
def test_a_decided_move_needs_the_one_leg_again_and_exactly_its_files(lab, tmp_path, monkeypatch, capsys, what):
    root, logs = lab
    repo, names = root / "drishti", ["drishti-console/config/application.yaml", "drishti-console/tests/test_a.py"]
    was = git(repo, "rev-parse", "HEAD")
    for n in names + (["kernel/A.java"] if what == "a file more" else []):
        commit(repo, n)
    now = git(repo, "rev-parse", "HEAD")
    own_drill(root, {}, [])
    (tmp_path / "moves.tsv").write_text("# why\n" + "".join(f"drishti\t{was}\t{was if what == 'another commit after' else now}\ton\t{n}\n" for n in names + (["tools/x.py"] if what == "a file less" else [])))
    monkeypatch.setattr(stages, "MOVES", tmp_path / "moves.tsv")
    assert "on" in verdict(lab, capsys)[1]                              # the leg of the decision has to run on the commit after
    time.sleep(1.1)
    assert stages.begin(logs, root, "on") == 0 and stages.end(logs, root, "on", int(what == "its own leg red")) == 0
    for n in {"a document after it": ["docs/guide.md"], "code after it": ["kernel/A.java"], "a named file after it": names[:1]}.get(what, []):      # the final commit is beyond the decided one
        commit(repo, n)
    rc, red = verdict(lab, capsys)
    if what == "a document after it":
        assert stages.judge(logs.parent, root, stages.commits(root), True) == 0 and stages.MOVED_HEADING in capsys.readouterr().out
    elif what == "exact":
        assert (rc, red) == (0, set())
        assert stages.judge(logs.parent, root, stages.commits(root), False) == 0 and stages.MOVED_HEADING in capsys.readouterr().out
    elif what == "its own leg red":
        assert (rc, red) == (1, {"on"})
    else:
        assert rc == 1 and {"framework", "homes", "stores", "app1"} <= red and ("on" in red) == what.endswith("after it")


def test_the_known_red_of_on_stands_under_its_own_heading(lab, capsys):
    root, logs = lab
    (logs / "proof-legs").mkdir()
    (logs / "proof-legs/on-known-red.tsv").write_text("t.test_x\tRCH-2008\n")
    assert stages.judge(logs.parent, root, stages.commits(root), False) == 0
    out = capsys.readouterr().out
    assert out.index(stages.ON_HEADING) < out.index("on: RED t.test_x | RCH-2008")
