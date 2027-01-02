# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/ease.py on a small index repository and evidence store."""
from __future__ import annotations

import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drill"))
import ease  # noqa: E402

NOW = time.mktime((2027, 2, 10, 12, 0, 0, 0, 0, -1))


def row(day: str, leg: str, rc: str = "0", seconds: str = "100", key: str = "", run: str = "n1") -> dict:
    return {"time": f"{day} 01:00:00", "host": "h", "leg": leg, "key": key or f"{leg}-{day}", "rc": rc, "seconds": seconds, "run": run}


def test_old_red_and_cleanroom():
    assert ease.nightly([row("2027-02-01", "on", rc="1")], NOW)[0] == "no"
    assert ease.nightly([row("2027-02-01", "on", rc="1"), row("2027-02-09", "on")], NOW)[0] == "unknown"
    assert ease.cleanroom([row("2027-02-09", "cleanroom", rc="1")])[0] == "no"
    assert ease.cleanroom([])[0] == "unknown"


def test_budget_needs_two_days_over(tmp_path):
    t = tmp_path / "budgets.tsv"
    t.write_text("# c\nleg\ton\t60\n", encoding="utf-8")
    assert ease.budgets([row("2027-02-08", "on")], t)[0] == "unknown"
    assert ease.budgets([row("2027-02-08", "on"), row("2027-02-09", "on")], t)[0] == "no"
    assert ease.budgets([row("2027-02-08", "on"), row("2027-02-09", "on", seconds="50")], t)[0] == "yes"


def test_first_green_takes_a_deferral(tmp_path):
    d = tmp_path / "deferred.tsv"
    rows = [row("2027-02-09", x) for x in (*ease.LEGS, *ease.SIDE_LEGS) if x != "containment"]
    assert ease.first_green(rows, d, "s99")[1].endswith("containment")
    d.write_text("containment\ts98 s99\t2027-02-01\twhy\tline\n", encoding="utf-8")
    assert ease.first_green(rows, d, "s99")[0] == "yes"


def test_reruns():
    two = [row("2027-02-08", "on", key="k"), row("2027-02-09", "on", key="k")]
    assert ease.reruns(two, "n1")[0] == "no"
    assert ease.reruns(two[:1], "n1")[0] == "yes"
    assert ease.reruns(two[:1], "")[0] == "unknown"
    assert ease.reruns([row("2027-02-09", "on", seconds="20000")], "n1")[0] == "no"


def test_main_writes_ten_lines(tmp_path):
    repo, bench = tmp_path / "index", tmp_path / "bench"
    (repo / "drill").mkdir(parents=True)
    (repo / "platform.yaml").write_text("url_base: x\nrepos:\n  a:\n    repo: a\nreleases:\n  s2:\n    status: pending\n    date: unreleased\n"
                                        "  s1:\n    status: released\n    date: 2027-01-01\n", encoding="utf-8")
    (repo / "drill" / "budgets.tsv").write_text("leg\ton\t60\n", encoding="utf-8")
    (repo / "drill" / "accepted.tsv").write_text("on\ts1\tabc\t2027-01-01\twhy\te\tline\n", encoding="utf-8")
    (bench / "evidence").mkdir(parents=True)
    (bench / "evidence" / "legs.tsv").write_text(f"2027-01-02 01:00:00\t{socket.gethostname()}\ton\tk\t-\t0\t5\tlog\tr\n", encoding="utf-8")
    assert ease.main(["--repo", str(repo), "--bench", str(bench)]) == 0
    lines = (bench / "drill-ease.tsv").read_text(encoding="utf-8").splitlines()[2:]
    got = {int(x.split("\t")[0]): x.split("\t")[2] for x in lines}
    assert sorted(got) == list(range(1, 11)) and set(got.values()) <= {"yes", "no", "unknown"}
    assert (got[1], got[4], got[7], got[8]) == ("no", "unknown", "no", "no")
