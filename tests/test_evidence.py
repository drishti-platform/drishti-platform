# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/evidence.py and drill/testlog.py on fixture logs written here: no server, no JVM, no drill unit."""
import json
import os
import subprocess
import sys
from pathlib import Path

DRILL = Path(__file__).resolve().parents[1] / "drill"
sys.path.insert(0, str(DRILL))

import evidence  # noqa: E402
import testlog  # noqa: E402


def put(path: Path, text: str, at: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if at:
        os.utime(path, (testlog.stamp(at), testlog.stamp(at)))
    return path


def shas_line(leg, start, end, sha, rc=0):
    return json.dumps({"leg": leg, "rc": rc, "start": start, "end": end, "commits": {"drishti": sha * 40, "drishti-lake": "c" * 40}, "bad": []}) + "\n"


def xml(cases: str) -> str:
    return f'<testsuites><testsuite name="s">{cases}</testsuite></testsuites>'


def run_folder(tmp: Path) -> tuple[Path, Path]:
    """A run of two legs: framework red then green after a fix, on red; reports in clones; a journal."""
    logs, root = tmp / "bench" / "drill", tmp / "clones"
    put(logs / "spine" / "chain.journal.tsv", "2030-01-01 10:00:00\tlibs\taaa\t0\t600\n2030-01-01 11:00:00\tframework\taaa\t1\t3000\n"
        "2030-01-01 12:00:00\tframework\tbbb\t0\t2900\n")
    put(logs / "spine" / "legs-shas.jsonl", shas_line("libs", "2030-01-01 09:50:00", "2030-01-01 10:00:00", "a")
        + shas_line("framework", "2030-01-01 10:10:00", "2030-01-01 11:00:00", "a", 1) + shas_line("framework", "2030-01-01 11:10:00", "2030-01-01 12:00:00", "b"))
    put(logs / "on" / "chain.journal.tsv", "2030-01-01 13:00:00\ton\tbbb\t1\t500\n")
    put(logs / "on" / "legs-shas.jsonl", shas_line("on", "2030-01-01 12:50:00", "2030-01-01 13:00:00", "b", 1))
    put(logs / "on" / "proof-legs" / "on-main.xml", xml('<testcase classname="t.a" name="flaky" time="1"><failure/></testcase>'
        '<testcase classname="t.a" name="broken" time="70"><error/></testcase><testcase classname="" name="t.bench" time="0"><skipped/></testcase>'), "2030-01-01 12:55:00")
    put(logs / "on" / "proof-legs" / "on-again" / "on-again-a.xml", xml('<testcase classname="t.a" name="flaky" time="2"/>'), "2030-01-01 12:58:00")
    put(logs / "extras" / "proof-legs" / "genui.log", "....\n=== 12 passed, 2 skipped in 3.41s ===\n")
    put(logs / "extras" / "skips-extras.txt", "quick: UNKNOWN SKIP (a red): tests/x.py: not installed\n")
    put(root / "drishti-lake" / "java" / "lake-io" / "target" / "surefire-reports" / "TEST-a.xml",
        xml('<testcase classname="A" name="slow" time="1,234.5"/>'), "2030-01-01 09:55:00")
    put(root / "drishti" / "kernel" / "server" / "target" / "surefire-reports" / "TEST-b.xml", xml('<testcase classname="B" name="j" time="3"/>'), "2030-01-01 11:30:00")
    put(root / "drishti-banking" / "target" / "surefire-reports" / "TEST-c.xml", xml('<testcase classname="C" name="k" time="4"/>'), "2030-01-01 14:00:00")
    data = root / "drishti" / "data" / "drill"
    rows = [{"lane": "N-java", "id": "B#j", "outcome": "passed", "seconds": 5}, {"lane": "N-java", "id": "B#j", "outcome": "passed", "seconds": 5},
            {"lane": "", "id": "tools/g.py::t", "outcome": "passed", "seconds": 0.5}, {"part": "build"}]
    put(data / "journal.jsonl", "".join(json.dumps(r) + "\n" for r in rows) + "torn{\n")
    put(data / "part-N-java.secs", "2000\n")
    put(logs.parent / "moved-between-legs.tsv", "2030-01-01 11:05:00\tdrishti\taaa -> bbb\tone fix batch\n")
    return logs, root


def written(tmp: Path, *extra: str) -> str:
    logs, root = run_folder(tmp)
    out = tmp / "evidence.md"
    r = subprocess.run([sys.executable, "-B", str(DRILL / "evidence.py"), "--logs", str(logs), "--root", str(root), "--out", str(out), *extra],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return out.read_text(encoding="utf-8")


def section(text: str, title: str) -> str:
    return text.split(f"## {title}", 1)[1].split("\n## ", 1)[0]


def test_legs_show_the_last_run_its_budget_and_what_never_ran(tmp_path):
    text = written(tmp_path)
    legs = section(text, "Legs")
    assert "| framework | green | 2900 | 2700 | OVER by 200 | bbb | 2 |" in legs
    assert "| on | RED rc=1 | 500 | 660 | within | bbb | 1 |" in legs and "| app1 | NOT RUN |" in legs
    assert f"drishti {'a' * 10} -> {'b' * 10}" in section(text, "Sha sets") and "drishti-lake" not in section(text, "Sha sets").split("`bbb`")[1]


def test_reds_are_named_a_rerun_makes_a_test_flaky_and_unknown_skips_stand(tmp_path):
    reds = section(written(tmp_path), "Reds")
    assert "Legs whose last run is red: on." in reds and "framework 2030-01-01 11:00:00 rc=1 on aaa" in reds
    ended, flaky = reds.split("Tests that failed once")
    assert "`t.a#broken`" in ended and "`t.a#flaky`" not in ended
    assert "on / on-main: `t.a#flaky`" in flaky and "UNKNOWN SKIP" in flaky


def test_counts_fix_batches_and_unreadable_lines(tmp_path):
    text = written(tmp_path)
    counts = section(text, "Test counts")
    assert "| framework | N-java | 1 | 0 | 0 | 2 |" in counts and "12 passed, 2 skipped in 3.41s" in counts
    assert "| libs | drishti-lake/java/lake-io | 1 |" in counts and "| app1 | drishti-banking | 1 |" in counts
    assert "drishti/kernel/server" not in counts      # the framework's Java tests are in its journal already
    assert "one fix batch" in section(text, "Fix batches")
    assert "journal.jsonl:5: not a journal line" in section(text, "Inputs that could not be read")


def test_slow_list_and_part_budgets(tmp_path):
    notes = put(tmp_path / "notes.md", "- a known limitation\n")
    budget = put(tmp_path / "b.tsv", "part\tN-java\t1500\tx\ntest\tA#slow\t2000\tit reads a large lake\nbad line\n")
    text = written(tmp_path, "--notes", str(notes), "--budgets", str(budget), "--top", "1")
    assert "| N-java | 2000 | 1500 | OVER by 500 |" in section(text, "Framework parts")
    long = section(text, "Tests over 60 s")
    assert "1234.5 s libs / drishti-lake/java/lake-io: `A#slow` : it reads a large lake" in long and "`t.a#broken` : NO REASON" in long
    slow = section(text, "The 1 slowest")
    assert "### on / on-main (2 tests" in slow and "`t.a#flaky`" not in slow
    assert "a known limitation" in section(text, "Known limitations") and "b.tsv:3: not a budget line" in text


def test_store_judge_and_clean_room_are_taken_over(tmp_path):
    store = put(tmp_path / "legs.tsv", "t1\th\ton\tk1\td\t1\t5\tlog\tr9 dir\nt2\th\ton\tk2\td\t0\t6\tlog\tr9 dir\nt3\th\ton\tk3\td\t1\t7\tlog\tother dir\n")
    judge = put(tmp_path / "judge.txt", "GREEN libs\n")
    room = put(tmp_path / "run.log", "clean room: ok\n")
    text = written(tmp_path, "--store", str(store), "--host", "h", "--release", "r9", "--judge", str(judge), "--clean-room", str(room))
    assert "| on | 0 | 6 | k2 | t2 | r9 |" in section(text, "Evidence store")
    assert "GREEN libs" in section(text, "Judge") and "clean room: ok" in section(text, "Clean room")


def test_no_journal_is_rc_3_and_the_shipped_budgets_parse(tmp_path):
    assert evidence.main(["--logs", str(tmp_path)]) == 3
    problems: list[str] = []
    b = evidence.budgets(evidence.BUDGETS, problems)
    assert not problems and b["leg"]["framework"][0] == 2700 and set(b["leg"]) == set(evidence.LEGS)


def test_the_store_is_read_by_the_key_each_leg_ran_on(tmp_path):
    """--store is drill/legkeys.py's legs.tsv: a leg's line counts by the key it ran on in this run, from any run of this host (the judge's rule)."""
    logs, root = run_folder(tmp_path)
    keyed = lambda leg, key, rc=0: json.dumps({"leg": leg, "rc": rc, "start": "2030-01-02 09:00:00", "end": "2030-01-02 10:00:00", "commits": {}, "bad": [], "key": key}) + "\n"
    put(logs / "apps" / "legs-shas.jsonl", keyed("app1", "kA") + keyed("stores", "kS", 1) + keyed("rupaka", "kR"))
    here = f"r9 {logs.resolve()}/apps"
    store = put(tmp_path / "legs.tsv", "".join("\t".join(x) + "\n" for x in (
        ("t1", "me", "app1", "kA", "d", "0", "60", "log", "r8 /elsewhere/apps"),          # green on the same key in an earlier release run: counts
        ("t2", "me", "stores", "kS", "d", "0", "70", "log", here),
        ("t3", "me", "stores", "kS", "d", "1", "71", "log", here),                      # green then red on one key: unstable
        ("t4", "other", "rupaka", "kR", "d", "0", "9", "log", here))))                  # another host: not this machine's evidence
    out = tmp_path / "e.md"
    r = subprocess.run([sys.executable, "-B", str(DRILL / "evidence.py"), "--logs", str(logs), "--root", str(root), "--out", str(out), "--host", "me"],
                       capture_output=True, text=True, env={**os.environ, "DRILL_EVIDENCE": str(store)})          # the store by its variable, as chain.sh writes it
    assert r.returncode == 0, r.stdout + r.stderr
    sec = section(out.read_text(encoding="utf-8"), "Evidence store: each leg's key")
    assert "| app1 | kA | green | 0 | 60 | t1 | run r8 /elsewhere/apps |" in sec
    assert "| stores | kS | UNSTABLE (green earlier, red since) | 1 | 71 | t3 | this run |" in sec
    assert "| rupaka | kR | not in the store | - | - | - | - |" in sec


def test_the_runs_doors_tables_are_kept_in_the_release_folder_and_old_ones_removed(tmp_path):
    import evidence
    logs, rel = tmp_path / "logs", tmp_path / "release"
    for f in ("spine/proof-legs/doors/doors-a.json", "upgrade/upgrade-proof/doors-upgrade.json"):
        (logs / f).parent.mkdir(parents=True, exist_ok=True)
        (logs / f).write_text("{}")
    (rel / "evidence" / "drill").mkdir(parents=True)
    (rel / "evidence" / "drill" / "doors-stale.json").write_text("{}")
    names = evidence.keep_doors(logs, rel)
    assert len(names) == 2 and sorted(p.name for p in (rel / "evidence" / "drill").iterdir()) == sorted(names)
    assert evidence.keep_doors(tmp_path / "none", rel) == [] and len(list((rel / "evidence" / "drill").iterdir())) == 2
