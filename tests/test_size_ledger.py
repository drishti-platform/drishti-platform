# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""guards/size_ledger.py on a small repository."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "guards"))
import size_ledger as s  # noqa: E402


def repo(root: Path, name: str, files: dict[str, bytes]) -> Path:
    folder = root / name
    for rel, data in files.items():
        f = folder / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    run = lambda *a: subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
    run("init", "-q"), run("add", "-A"), run("commit", "-qm", "c")
    return folder


def test_classes():
    assert [s.class_of(p, False) for p in ("a/B.java", "a/src/test/java/BTest.java", "pom.xml", "t/tests/x.yaml", "a/vendor/x.js", "x.min.css",
                                           "d/x.jsonl", "README.md", "LICENSE")] == [
        "main code", "test code", "declarations", "test declarations", "vendored", "vendored", "data", "documents", "other"]
    assert s.class_of("a.py", True) == "data"


def test_counts_totals_and_repeats(tmp_path):
    a = repo(tmp_path, "drishti", {"m.py": b"x = 1\ny = 2\n", "tests/test_m.py": b"def test_a():\n    pass\n\ndef test_b():\n    pass\n", "p.png": b"\0\1"})
    b = repo(tmp_path, "drishti-rachana", {"R.java": b"class R {}\n"})
    text = s.ledger("r", [("drishti-rachana", b), ("drishti", a)], ["no-such", "HEAD"])
    rows = {(x[1], x[4]): x[5:] for x in (line.split("\t") for line in text.splitlines()[1:])}
    assert rows["drishti", "main code"] == ["1", "2", "0"]
    assert rows["drishti", "test code"] == ["1", "5", "2"]
    assert rows["drishti", "data"] == ["1", "0", "0"]
    assert rows["total platform", "main code"] == ["1", "2", "0"]
    assert rows["total rachana", "main code"] == ["1", "1", "0"]
    assert rows["total all", "all files"] == ["4", "8", "2"]
    assert s.ledger("r", [("drishti-rachana", b), ("drishti", a)], ["HEAD"]).replace("\tHEAD\t", "\t") == text.replace("\tHEAD\t", "\t")


def test_missing_ref_is_an_error(tmp_path):
    a = repo(tmp_path, "drishti", {"m.py": b"\n"})
    assert s.main(["--release", "r", "--ref", "none", str(a)]) == 2
    assert s.main(["--release", "r", "--check", "--out", str(tmp_path / "l.tsv"), str(a)]) == 0
