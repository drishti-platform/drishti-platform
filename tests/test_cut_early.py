# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The cut at sprint start (release process R4): drill/cut.py flips develop with every date `unreleased`, redate writes the publish day once, `dates` judges
the state, and gate0's --release rows follow it. Small repositories of its own: no build, no network, no process left behind."""
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "drill")]
import cut  # noqa: E402
import gate0  # noqa: E402

TABLE = """
release = "t9"
branch = "develop"
cut_at_start = true
early = []
[versions]
lib = ["1.2.0", "1.3.0"]
app = ["0.4.0", "0.5.0"]
[names]
lib = "(?i)drishti[-.]lib"
app = "(?i)app"
[repos]
drishti-lib = { dirs = ["drishti-lib"], own = "lib" }
drishti-app = { dirs = ["drishti-app"], own = "app" }
drishti-platform = { dirs = ["drishti-platform"], own = "" }
[pom-properties]
"drishti.lib.version" = "lib"
[pom-groups]
"com.ash.drishtiplatform.lib" = "lib"
[[edit]]
repo = "drishti-lib"
files = ["pom.xml"]
text = "<version>@lib@</version>"
count = 1
[[edit]]
repo = "drishti-lib"
files = ["CHANGELOG.md"]
find = "## 1.3.0 (unreleased)\\n"
put = "## @lib@ (@DATE@)\\n"
count = 1
[[edit]]
repo = "drishti-app"
files = ["pom.xml"]
text = "<drishti.lib.version>@lib@</drishti.lib.version>"
count = 1
[[edit]]
repo = "drishti-app"
files = ["CHANGELOG.md"]
find = "## Unreleased\\n"
put = "## @app@ (@DATE@; with lib @lib@)\\n"
count = 1
[[edit]]
repo = "drishti-platform"
files = ["pins.txt"]
text = "app @app@\\n"
count = 1
"""

ROW = "releases:\n  t9:\n    status: pending\n    date: unreleased\n    app: v0.5.0\n  t8:\n    status: released\n    date: 2025-12-01\n"


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *cut.AUTHOR, *a], check=True, capture_output=True, text=True).stdout


def repo(d: Path, files: dict) -> Path:
    for f, t in files.items():
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_text(t, encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "develop", str(d)], check=True)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "start")
    return d


def change(d: Path, f: str, text: str, msg: str = "change"):
    (d / f).write_text(text, encoding="utf-8")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", msg)


@pytest.fixture
def lab(tmp_path):
    (tmp_path / "drill").mkdir()
    (tmp_path / "drill" / "cut-t9.toml").write_text(TABLE, encoding="utf-8")
    p = tmp_path / "all"
    repo(p / "drishti-lib", {"pom.xml": "<version>1.2.0</version>\n", "CHANGELOG.md": "## 1.3.0 (unreleased)\n- b\n\n## 1.2.0 (2025-01-01)\n"})
    repo(p / "drishti-app", {"pom.xml": "<p><drishti.lib.version>1.2.0</drishti.lib.version></p>\n", "CHANGELOG.md": "## Unreleased\n- a\n\n## 0.4.0 (2025-01-01; with lib 1.2.0)\n"})
    repo(p / "drishti-platform", {"pins.txt": "app 0.4.0\n", "platform.yaml": "url_base: x\n" + ROW})
    return p


def run(lab, *a):
    return cut.main([*a, "--table", str(lab.parent / "drill" / "cut-t9.toml"), "--parent", str(lab)])


def test_the_sprint_start_flip_writes_unreleased_and_the_publish_day_is_one_redate(lab, capsys):
    assert run(lab, "flip", "--commit") == 0                                        # no --date: the table says cut_at_start
    app = lab / "drishti-app"
    assert (app / "CHANGELOG.md").read_text().startswith("## 0.5.0 (unreleased; with lib 1.3.0)\n")
    assert (lab / "drishti-lib" / "CHANGELOG.md").read_text().startswith("## 1.3.0 (unreleased)\n")
    capsys.readouterr()
    assert run(lab, "dates") == 0 and "dates: PASS, unreleased" in capsys.readouterr().out
    assert run(lab, "dates", "--final") == 1 and "still unreleased" in capsys.readouterr().out    # no tag on an undated release
    assert run(lab, "check") == 0
    assert run(lab, "redate", "--commit", "--date", "2026-01-09") == 0
    assert (app / "CHANGELOG.md").read_text() == "## 0.5.0 (2026-01-09; with lib 1.3.0)\n- a\n\n## 0.4.0 (2025-01-01; with lib 1.2.0)\n"
    y = (lab / "drishti-platform" / "platform.yaml").read_text()
    assert "  t9:\n    status: pending\n    date: 2026-01-09\n" in y and "date: 2025-12-01" in y                 # the release row alone
    assert git(lab / "drishti-platform", "show", "--format=%s", "--name-only").split("\n\n") == ["t9 cut: dated 2026-01-09", "platform.yaml\n"]
    assert git(app, "show", "--format=%s", "--name-only").split("\n\n") == ["t9 cut (drishti-app 0.5.0): dated 2026-01-09", "CHANGELOG.md\n"]
    capsys.readouterr()
    assert run(lab, "dates", "--final") == 0 and "dates: PASS, 2026-01-09" in capsys.readouterr().out
    assert run(lab, "redate", "--commit", "--date", "2026-01-10") == 0 and run(lab, "dates", "--final") == 0      # a slipped day: the same one command
    assert "(2026-01-10)" in (lab / "drishti-lib" / "CHANGELOG.md").read_text()


def test_a_mix_of_dates_is_red_and_a_flip_date_must_be_a_day_or_unreleased(lab, capsys):
    with pytest.raises(SystemExit):
        run(lab, "flip", "--date", "next week")
    assert run(lab, "flip", "--commit") == 0
    lib = lab / "drishti-lib"
    change(lib, "CHANGELOG.md", (lib / "CHANGELOG.md").read_text().replace("(unreleased)", "(2026-01-03)", 1))       # dated by hand: the S14 kind of mix
    capsys.readouterr()
    assert run(lab, "dates") == 1
    out = capsys.readouterr().out
    assert "dates: FAIL, 2 different dates" in out and "2026-01-03: 1 line(s): drishti-lib:CHANGELOG.md" in out


def test_a_release_row_without_a_date_line_stops_dates(lab, capsys):
    assert run(lab, "flip", "--commit") == 0
    idx = lab / "drishti-platform"
    change(idx, "platform.yaml", "url_base: x\n" + ROW.replace("    date: unreleased\n", ""))
    assert run(lab, "dates") == 1 and "the row of t9 has no date line" in capsys.readouterr().err


def test_a_lane_that_brings_back_an_old_number_is_red_on_the_day_it_merges(lab, capsys):
    assert run(lab, "flip", "--commit") == 0
    change(lab / "drishti-app", "pom.xml", "<p><drishti.lib.version>1.2.0</drishti.lib.version></p>\n", "a lane cut before the flip")
    capsys.readouterr()
    assert run(lab, "check") == 1 and "check: FAIL" in capsys.readouterr().out


def ctx(lab):
    return types.SimpleNamespace(release="t9", root=lab, repo=None, since=None)


def rows(lab, monkeypatch):
    monkeypatch.setattr(gate0, "INDEX", lab.parent)                                  # the table comes from <index>/drill; cut.py is the kit's own
    return {r[0]: r for r in gate0.versions(ctx(lab))}


def test_gate0_release_rows_follow_the_cut_at_sprint_start(lab, monkeypatch):
    before = rows(lab, monkeypatch)
    assert before["version literals"][1] and "flip --dry-run" in before["version literals"][2]
    assert not before["cut at sprint start"][1] and "drishti-app" in before["cut at sprint start"][2] and "release date" not in before
    assert cut.main(["flip", "--commit", "--only", "drishti-lib", "--table", str(lab.parent / "drill" / "cut-t9.toml"), "--parent", str(lab)]) == 0
    half = rows(lab, monkeypatch)
    assert not half["cut at sprint start"][1] and "drishti-app, drishti-platform" in half["cut at sprint start"][2] and "drishti-lib" not in half["cut at sprint start"][2]
    assert run(lab, "flip", "--commit") == 0
    after = rows(lab, monkeypatch)
    assert all(r[1] for r in after.values()), after
    assert after["release date"][2] == "PASS, unreleased" and "check passes" in after["version literals"][2]
    lib = lab / "drishti-lib"
    change(lib, "CHANGELOG.md", (lib / "CHANGELOG.md").read_text().replace("(unreleased)", "(2026-01-03)", 1))
    assert not rows(lab, monkeypatch)["release date"][1]


def test_a_table_without_cut_at_start_keeps_the_old_rows_and_today_as_the_date(lab, monkeypatch):
    t = lab.parent / "drill" / "cut-t9.toml"
    t.write_text(TABLE.replace("cut_at_start = true\n", ""), encoding="utf-8")
    assert "cut at sprint start" not in rows(lab, monkeypatch)
    assert run(lab, "flip", "--commit") == 0
    assert "(unreleased" not in (lab / "drishti-app" / "CHANGELOG.md").read_text()
