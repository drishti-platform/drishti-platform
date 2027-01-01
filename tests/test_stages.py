# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/stages.py: a leg counts for the final commits only when the evidence store holds a green line for its key at those commits (drill/legkeys.py)."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import legkeys  # noqa: E402
import stages  # noqa: E402

REPOS = sorted({r for leg in stages.READS for r in stages.READS[leg]})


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


ENV: dict = {}


def run_leg(root, logs, leg, rc=0):
    """One leg as chain.sh runs it: its key, begin, end, its line in the store."""
    legkeys.reset()
    key = legkeys.key_of(leg, ENV)[0]
    assert stages.begin(logs, root, leg, key) == 0
    if leg == "stores":
        (logs / "stores.tsv").write_text("".join(f"{time.strftime('%F %T')}\t{x}\t0\t1\n" for x in (*stages.BLOCKING, *stages.KNOWN)))
    assert stages.end(logs, root, leg, rc) == 0
    legkeys.record(leg, key, str(rc), "1", "log", "t1", ENV)


def judge(root, logs, docs_ok=False, counted=None, final=None):
    return stages.judge(logs.parent, root, final or stages.commits(root), docs_ok, counted, ENV)


@pytest.fixture
def lab(tmp_path):
    root, logs = tmp_path / "root", tmp_path / "base" / "spine"
    logs.mkdir(parents=True)
    for r in REPOS:
        (root / r).mkdir(parents=True)
        git(root / r, "init", "-q")
        (root / r / ".gitignore").write_text("target/\n")                 # as every repository: build output is ignored
        commit(root / r, "f.txt")
    own_drill(root, {}, [])
    ENV.clear()
    ENV.update({"PATH": os.environ["PATH"], "DRILL_ROOT": str(root), "DRILL_RELEASE": "t1", "DRILL_BENCH_ROOT": str(tmp_path / "b"),
                "DRILL_EVIDENCE": str(tmp_path / "b" / "evidence" / "legs.tsv"), "DRILL_TOOLS_PRINT": "tool java 25"})
    for leg in stages.LEGS:
        run_leg(root, logs, leg)
    return root, logs


def verdict(lab, capsys, *, docs_ok=False):
    root, logs = lab
    capsys.readouterr()
    rc = judge(root, logs, docs_ok)
    out = capsys.readouterr().out.splitlines()
    return rc, {x.split()[1].rstrip(":").split("/")[0] for x in out if x.startswith("RED")}


def test_every_leg_says_what_it_reads():
    assert set(stages.READS) == set(stages.LEGS) | {"wave0"}
    assert all((ROOT / p).is_file() for leg in stages.LEGS for p in stages.reads(leg)["drishti-platform"])


def test_green_on_the_final_commits(lab, capsys):
    assert verdict(lab, capsys) == (0, set())


@pytest.mark.parametrize("repo, name, red", [
    ("drishti-banking", "modules/banking/java/A.java", {"rupaka", "app1", "on"}),          # on reads Rupaka's .dmod, which Banking's checkout went into
    ("drishti-banking", "testdata/market-risk/x.gz", set(stages.LEGS) - {"extras"}),       # every leg after libs reads its jars
    ("drishti-rupaka", "tools/app.py", {"rupaka", "on", "app1"}),
    ("drishti-rupaka", "console-plugin/rupaka/routes/a.py", set(stages.LEGS) - {"libs", "extras", "events"}),
    ("drishti-genui-sample", "a.py", {"extras"}),
    ("drishti", "kernel/A.java", set(stages.LEGS) - {"libs", "extras", "events"}),      # events reads its own repository and the libraries
    ("drishti-rachana", "a.java", set(stages.LEGS)),
    ("drishti-genomics", "README.md", {"app2"}),
])
def test_a_change_after_the_run_makes_the_legs_red_that_read_it(lab, capsys, repo, name, red):
    commit(lab[0] / repo, name)
    assert verdict(lab, capsys) == (int(bool(red)), red)


def test_documents_alone_count_only_when_allowed(lab, capsys):
    commit(lab[0] / "drishti-genomics", "docs/a.md")
    assert verdict(lab, capsys) == (1, {"app2"})
    capsys.readouterr()
    assert judge(*lab, docs_ok=True) == 0 and stages.DOCS_HEADING in capsys.readouterr().out
    commit(lab[0] / "drishti-genomics", "a.java")
    assert verdict(lab, capsys, docs_ok=True) == (1, {"app2"})


def test_a_red_or_missing_leg_an_unstable_one_and_a_clone_off_the_final_commit_are_red(lab, capsys):
    root, logs = lab
    f = legkeys.store(ENV)
    f.write_text("".join(x + "\n" for x in f.read_text().splitlines() if x.split("\t")[2] != "ai"))
    run_leg(root, logs, "on", 7)
    assert verdict(lab, capsys) == (1, {"ai", "on"})
    capsys.readouterr()
    judge(root, logs)
    assert "UNSTABLE" in capsys.readouterr().out                        # on was green on the same inputs before
    final = {**stages.commits(root), "drishti-risk": "0" * 40}
    with pytest.raises(SystemExit):
        judge(root, logs, final=final)
    assert "RED  drishti-risk" in capsys.readouterr().out


def test_a_key_that_cannot_be_computed_is_red_never_skipped(lab, capsys):
    root, logs = lab
    (root / "drishti" / "stray.txt").write_text("x")
    rc, red = verdict(lab, capsys)
    assert rc == 1 and {"framework", "app1", "stores"} <= red and "libs" not in red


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
    assert judge(root, logs) == int(bool(red))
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
    assert judge(root, logs) == 0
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
    assert judge(root, logs) == 1
    out = capsys.readouterr().out
    said = "not run on its key" if what == "the code moved" else "rc 1"
    assert stages.FILES_HEADING not in out and f"RED  stores/{'iceberg' if what == 'iceberg refused' else 'files'}: {said}" in out


def test_a_side_part_counts_on_the_final_commit_only(lab, tmp_path, capsys):
    root, logs = lab
    sha, counted = stages.commits(root)["drishti-lake"], tmp_path / "counted.tsv"
    for line, word in ((f"lake-containers\t{sha}\t0\tx.log\n", "OK   lake-containers"), (f"lake-containers\t{sha}\t1\tx.log\n", "     lake-containers: rc 1"),
                       ("lake-containers\t" + "0" * 40 + "\t0\tx.log\n", "     lake-containers: not run")):
        counted.write_text(line)
        capsys.readouterr()
        assert judge(root, logs, counted=counted) == 0 and word in capsys.readouterr().out
    assert stages.judge(logs.parent, root, stages.commits(root), False, counted, {**ENV, "DRILL_RELEASE": "s15roll", "DRILL_ROOM_RELEASE": "s15"}) == 0
    assert "     lake-containers: deferred (owner decision" in capsys.readouterr().out


def test_the_accepted_red_of_app1_stands_under_its_own_heading(lab, capsys):
    root, logs = lab
    (logs / "proof-legs").mkdir(exist_ok=True)
    (logs / "proof-legs/app1-known-red.tsv").write_text("a.BTest.c\texpected: 1\n")
    capsys.readouterr()
    assert judge(root, logs) == 0
    green, red = capsys.readouterr().out.split(stages.RED_HEADING)
    assert "a.BTest.c" not in green and "app1: RED a.BTest.c | expected: 1" in red


def junit(folder, cls, tests):
    """One JUnit report: test -> None (passed), "skipped" or the words of its failure."""
    folder.mkdir(parents=True, exist_ok=True)
    body = "".join(f'<testcase classname="{cls}" name="{n}">' + ("" if w is None else "<skipped/>" if w == "skipped" else f'<failure message="{w}"/>') + "</testcase>" for n, w in tests.items())
    (folder / f"TEST-{cls}.xml").write_text(f"<testsuite>{body}</testsuite>")


@pytest.mark.parametrize("what, rc", [
    ("settled", 0), ("another red test", 1), ("the known test with other words", 1), ("a part failed at the last build", 1), ("a part resumed green", 0),
    ("a part green only at an older build", 1), ("a report missing", 1), ("a skipped integration test", 1), ("no evidence", 1), ("no state named", 1),
    ("the goldens' older reports beside it", 0), ("it failed without a red test", 1)])
def test_a_red_app1_stands_only_with_the_known_red_read_from_its_own_run(lab, capsys, monkeypatch, what, rc):
    root, logs = lab
    run_leg(root, logs, "app1", 1)
    state = logs.parent / "app1-state"
    folder = state / stages.APP1_IT_REPORTS
    (state / "out").mkdir(parents=True)
    if what == "the goldens' older reports beside it":
        junit(folder, "a.GoldenTest", {"g": None})
        os.utime(folder / "TEST-a.GoldenTest.xml", (time.time() - 7200, time.time() - 7200))
    kn = stages.APP1_KNOWN[0].rpartition(".")[2]
    kw = "other words" if what == "the known test with other words" else f"x {stages.APP1_KNOWN[1]} y"
    junit(folder, stages.APP1_TEST, {kn: kw, "fine": None, **({"other": "boom"} if what == "another red test" else {})})
    if what == "it failed without a red test":
        junit(folder, stages.APP1_TEST, {kn: None, "fine": None})
    junit(folder, "a.OtherTest", {"o": "skipped" if what == "a skipped integration test" else None})
    ran = 3 + (what == "another red test") + (what == "a report missing")
    red = 0 if what == "it failed without a red test" else 1 + (what == "another red test")
    (state / stages.APP1_IT_LOG).write_text(f"[INFO] Tests run: 1, Failures: 0, Errors: 0, Skipped: 0\n[ERROR] Tests run: {ran}, Failures: 0, Errors: {red}, Skipped: {int(what == 'a skipped integration test')}\n")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    rows = [{"part": "build", "outcome": "passed", "key": "old", "at": now, "seconds": 1}] + [{"part": p, "outcome": "passed", "key": "old", "at": now, "seconds": 1} for p in stages.APP1_PARTS if p != "build"]
    last = [{"part": p, "outcome": "failed" if p == "it" or (p == "console" and what in ("a part failed at the last build", "a part resumed green")) else "passed", "key": "k", "at": now, "seconds": 60}
            for p in stages.APP1_PARTS if not (p == "browser" and what == "a part green only at an older build")]
    rows += last + ([{"part": "console", "outcome": "passed", "key": "k", "at": now, "seconds": 3}] if what == "a part resumed green" else [])
    if what != "no evidence":
        (state / stages.APP1_JOURNAL).write_text("".join(json.dumps(r) + "\n" for r in rows))
    if what != "no state named":
        ENV["DRILL_APP1_STATE"] = str(state)
    capsys.readouterr()
    assert judge(root, logs) == rc
    out = capsys.readouterr().out
    assert (f"app1: RED {stages.APP1_KNOWN[0]}" in out) == (rc == 0)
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
    assert judge(root, logs) == rc
    out = capsys.readouterr().out
    assert "t::a" not in out and "t::c" not in out and "N-java" not in out
    if rc == 0:
        assert "RED t::b: known red" in out.split(stages.FW_HEADING)[1]
    else:
        assert "RED  framework: " in out


def test_without_the_state_of_its_own_drill_the_framework_is_red(lab, capsys):
    root, logs = lab
    (root / "drishti/data/drill/lanes-state.json").unlink()
    assert judge(root, logs) == 1


def test_a_repeat_in_the_framework_s_own_run_is_listed_and_stays_green(lab, capsys):
    root, logs = lab
    (logs / "proof-legs").mkdir(exist_ok=True)
    (logs / "proof-legs/framework-repeats.txt").write_text("2027-01-01T05:49:16-0500 reloaded once after ERR_NETWORK_CHANGED: tests/test_x.py::test_y\n")
    capsys.readouterr()
    assert judge(root, logs) == 0
    out = capsys.readouterr().out
    assert out.index(stages.REPEATS_HEADING) < out.index("framework: 2027-01-01T05:49:16-0500 reloaded once")
    leg = (Path(stages.__file__).parent / "legs" / "framework.sh").read_text(encoding="utf-8")
    assert '"$PL/framework-repeats.txt"' in leg and "exec tools/drill.sh" not in leg      # the leg outlives its drill, to keep the lines


def test_the_known_red_of_on_stands_under_its_own_heading(lab, capsys):
    root, logs = lab
    (logs / "proof-legs").mkdir()
    (logs / "proof-legs/on-known-red.tsv").write_text("t.test_x\tRCH-2008\n")
    assert judge(root, logs) == 0
    out = capsys.readouterr().out
    assert out.index(stages.ON_HEADING) < out.index("on: RED t.test_x | RCH-2008")


def test_a_known_red_record_of_another_run_is_never_read(lab, capsys):
    root, logs = lab
    old = logs.parent / "an-older-run" / "proof-legs"
    old.mkdir(parents=True)
    (old / "app1-known-red.tsv").write_text("old.Test.x\twords of another run\n")
    (old / "on-known-red.tsv").write_text("old.test_y\twords of another run\n")
    capsys.readouterr()
    assert judge(root, logs) == 0                                      # the keys and the store of this run (ENV), as every judging
    out = capsys.readouterr().out
    assert "another run" not in out and stages.RED_HEADING not in out and stages.ON_HEADING not in out


def test_a_leg_put_off_for_the_release_is_said_and_not_red(lab, capsys):
    """drill/deferred.tsv names a leg for a release (the owner's decision): its red run is listed with the reason; any other release still owes it."""
    root, logs = lab
    run_leg(root, logs, "containment", rc=1)
    assert verdict(lab, capsys) == (1, {"containment"})
    capsys.readouterr()
    assert stages.judge(logs.parent, root, stages.commits(root), False, None, {**ENV, "DRILL_RELEASE": "s15roll", "DRILL_ROOM_RELEASE": "s15"}) == 0
    out = capsys.readouterr().out
    assert "     containment: deferred (the containment suite" in out and "RED  containment" not in out


def test_a_red_the_owner_accepted_is_listed_as_accepted_on_its_key_only(lab, capsys, tmp_path, monkeypatch):
    """drill/accepted.tsv: the judge prints the red leg as ACCEPTED by the owner with the date, reason and evidence, never as green, and only on the key
    it was accepted on."""
    import accepted
    root, logs = lab
    run_leg(root, logs, "on", rc=1)
    key = legkeys.key_of("on", ENV)[0]
    table = tmp_path / "accepted.tsv"
    table.write_text(f"on\tt1\t{key[:16]}\t2027-01-01\tthe picture shows the new card\tdiffs/x\tA picture check expects the old card.\n")
    monkeypatch.setattr(accepted, "TABLE", table)
    capsys.readouterr()
    assert judge(root, logs) == 0
    out = capsys.readouterr().out
    assert stages.ACCEPTED_HEADING in out and "ACCEPTED by the owner (2027-01-01): the picture shows the new card; evidence diffs/x" in out
    assert "OK   on" not in out and "RED  on" not in out
    commit(root / "drishti-rupaka", "tools/app.py")              # what on reads moved: the acceptance no longer holds
    run_leg(root, logs, "on", rc=1)
    assert "on" in verdict(lab, capsys)[1]


def test_a_red_accepted_by_its_test_name_holds_when_the_key_moves_and_only_while_it_is_the_only_red(lab, capsys, tmp_path, monkeypatch):
    import accepted
    root, logs = lab
    table = tmp_path / "accepted.tsv"
    table.write_text("on\tt1\ttest:a.test_x|old picture\t2027-01-01\tthe picture shows the new card\tdiffs/x\tA picture check expects the old card.\n")
    monkeypatch.setattr(accepted, "TABLE", table)
    assert accepted.named("on", [["a.test_x", "the old picture differs"]], "t1", table=table)
    for other in ([], [["a.test_x", "a timeout"]], [["a.test_y", "old picture"]], [["a.test_x", "old picture"], ["a.test_y", "x"]]):
        assert not accepted.named("on", other, "t1", table=table), other
    commit(root / "drishti-rupaka", "tools/app.py")              # the key moved; the named test did not
    run_leg(root, logs, "on", rc=1)
    (logs / "proof-legs").mkdir(exist_ok=True)
    (logs / "proof-legs/on-red.tsv").write_text("a.test_x\tthe old picture differs\n")
    capsys.readouterr()
    judge(root, logs)                                            # legs that read what moved are red; on is not
    out = capsys.readouterr().out
    assert stages.ACCEPTED_HEADING in out and "RED  on:" not in out, out
    (logs / "proof-legs/on-red.tsv").write_text("a.test_x\tthe old picture differs\na.test_y\tnew\n")
    judge(root, logs)
    assert "RED  on:" in capsys.readouterr().out


def test_an_acceptance_needs_sixteen_characters_of_the_key_and_the_release(tmp_path):
    import accepted
    table = tmp_path / "accepted.tsv"
    table.write_text("on\ts15\tabc\t2027-01-01\tr\te\tl\n")
    assert accepted.accepted("on", "abcdef0123456789", "s15", table=table) is None
    table.write_text("on\ts15\tabcdef0123456789\t2027-01-01\tr\te\tl\n")
    assert accepted.accepted("on", "abcdef0123456789ff", "s15", table=table)["reason"] == "r"
    assert accepted.accepted("on", "abcdef0123456789ff", "s16", table=table) is None


def test_the_release_page_carries_the_accepted_limitations():
    import accepted
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import publish_release as pr
    lines = tuple(r["limitation"] for r in accepted.rows("s15"))
    assert lines and all(lines)
    body, _ = pr.compose_body("# Page\n", None, None, lines)
    assert all(f"- {x}" in body for x in lines)


def test_two_reds_of_one_leg_the_owner_accepted_are_said_together(tmp_path):
    import accepted
    table = tmp_path / "accepted.tsv"
    table.write_text("on\ts15\tabcdef0123456789\t2027-01-01\tfirst\te1\tl1\non\ts15\tabcdef0123456789\t2027-01-01\tsecond\te2\tl2\n")
    r = accepted.accepted("on", "abcdef0123456789ff", "s15", table=table)
    assert r["reason"] == "first; and second" and r["evidence"] == "e1, e2"
    assert [x["limitation"] for x in accepted.rows("s15", table=table)] == ["l1", "l2"]
