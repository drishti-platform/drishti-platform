# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/guards/version_literals.py on small trees."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drill" / "guards"))
import version_literals as vl  # noqa: E402


def tree(root: Path, name: str, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        f = root / name / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return root / name


def allow(tmp_path: Path) -> Path:
    f = tmp_path / "allow.tsv"
    f.write_text("# c\nthing\t.mvn/maven.config\t-Drevision=(\\S+)\n*\tCHANGELOG.md\t-\n", encoding="utf-8")
    return f


def test_readme_literals_are_found_and_version_file_and_history_are_not(tmp_path, capsys):
    t = tree(tmp_path, "thing", {".mvn/maven.config": "-Drevision=3.4.5\n", "CHANGELOG.md": "release s15, Rachana 1.12.0\n",
                                "README.md": "intro\nThis is release s15, 2.9.11.i15 (tag v2.9.11.i_15), with Drishti Elements 5.1.0; build 3.4.5.\n"})
    assert vl.main(["--allow", str(allow(tmp_path)), str(t)]) == 0
    assert capsys.readouterr().out.splitlines() == [f"thing/README.md:2:{x}" for x in
                                                   ("release s15", "2.9.11.i15", "v2.9.11.i_15", "Drishti Elements 5.1.0", "3.4.5")]


def test_strict_and_clean(tmp_path):
    a = ["--strict", "--allow", str(allow(tmp_path))]
    assert vl.main(a + [str(tree(tmp_path, "thing", {"README.md": "no numbers here, jackson 2.18.3, 127.0.0.1\n"}))]) == 0
    assert vl.main(a + [f"thing={tree(tmp_path, 'other', {'a.md': 'Rachana 1.12.0' + chr(10)})}"]) == 1
    assert vl.main(a + [str(tmp_path / "absent")]) == 2


def test_dates_only_beside_release(tmp_path):
    assert vl.literals("Released on 2027-01-01.", "") == [("date", "2027-01-01")]
    assert vl.literals("2027-01-01 release", "") == [("date", "2027-01-01")]
    assert vl.literals("trade date 2027-01-01", "") == []
    assert vl.literals('{"released": "2027-01-01"}', "", data=True) == []


def test_own_version_is_not_part_of_a_longer_number(tmp_path):
    assert vl.literals("v5.1.0. and 15.1.0 and 5.1.01 and 5.1.0.2", "5.1.0") == [("own", "v5.1.0")]


def test_only_tracked_files_of_a_checkout(tmp_path):
    t = tree(tmp_path, "thing", {"a.md": "Rachana 1.12.0\n", "untracked.md": "Rachana 1.12.0\n"})
    subprocess.run(["git", "init", "-q", str(t)], check=True)
    subprocess.run(["git", "-C", str(t), "add", "a.md"], check=True)
    assert [x[0] for x in vl.scan("thing", t, vl.allow_list(allow(tmp_path)))] == ["a.md"]


def test_the_shipped_allow_list_reads():
    assert {r for r, _, p in vl.allow_list(vl.ALLOW) if p != "-"} == {"drishti", "drishti-elements", "drishti-rachana", "drishti-lake"}
