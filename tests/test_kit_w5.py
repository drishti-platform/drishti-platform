# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Kit guards: no tracked kit file names a home path; gate0's Elements API-breaks row; the cut's table has no default. Files only: nothing is started."""
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "drill"), str(ROOT)]
import cut  # noqa: E402
import gate0  # noqa: E402

#: a path into someone's home: a named home folder, or a home variable followed by the folder of checkouts
HOME_PATH = re.compile(r"(?:\$\{?HOME\}?|%h|~|Path\.home\(\)\s*/\s*[\"'])/?IdeaProjects|(?<![\w$}\])/.])/(?:home|Users)/(?!(?:tools|data|lib|config|modules)/)\w[\w.-]*/")      # home/tools: a folder of the product


def test_no_tracked_kit_file_names_a_home_path():
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "drill"], capture_output=True, text=True, check=True).stdout.split()
    bad = [f"{f}: {m.group(0)}" for f in tracked for m in HOME_PATH.finditer((ROOT / f).read_text(encoding="utf-8", errors="replace"))]
    assert tracked and not bad, bad
    for text in ("$HOME/IdeaProjects/x", "%h/IdeaProjects/x", 'Path.home() / "IdeaProjects"', " /home/someone/x"):
        assert HOME_PATH.search(text), text


def checkout(at: Path, files: dict) -> None:
    for name, text in files.items():
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        (at / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(at), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(at), "add", "-A"], check=True)


TABLE = "symbol\tkind\tcaller regex\tsince\tnote\noldName\tremoved-option\t\\boldName\\b\t5.1.0\tx\nshell\tbehaviour\t\\bShell\\b\t5.1.0\ty\n"


def test_the_api_breaks_row_reds_a_caller_of_a_removed_name_in_a_vendored_copy_and_counts_the_others(tmp_path):
    checkout(tmp_path / "drishti-elements", {"docs/api-breaks.tsv": TABLE, "src/a.js": "oldName Shell\n"})          # declares: no caller
    checkout(tmp_path / "app", {"page.js": "new Shell()\n", "A.java": "oldName();\n", "notes.md": "oldName\n"})
    c = types.SimpleNamespace(root=tmp_path, repo=None, env={})
    (name, ok, said), = gate0.api_breaks(c)
    assert ok and "shell: 1 file(s) in app" in said, said
    checkout(tmp_path / "app", {"vendor/lib/x.js": "f({oldName: 1})\n"})
    (name, ok, said), = gate0.api_breaks(c)
    assert not ok and "app/vendor/lib/x.js" in said and "oldName (5.1.0)" in said, said
    assert gate0.TREE["api-breaks"] is gate0.api_breaks


def test_the_api_breaks_row_never_passes_a_drill_without_the_list_or_on_a_bad_row(tmp_path):
    c = types.SimpleNamespace(root=tmp_path, repo=None, env={})
    assert gate0.api_breaks(c)[0][1] and "not judged" in gate0.api_breaks(c)[0][2]          # no Elements checkout
    checkout(tmp_path / "drishti-elements", {"a.js": "x\n"})
    assert not gate0.api_breaks(c)[0][1]                                                    # a drill: the list is owed
    c.env = None
    assert gate0.api_breaks(c)[0][1]
    checkout(tmp_path / "drishti-elements", {"docs/api-breaks.tsv": "x\tbehaviour\t(\t5.1.0\tn\n"})
    assert not gate0.api_breaks(c)[0][1]


def test_the_cut_has_no_default_table(capsys):
    with pytest.raises(SystemExit):
        cut.main(["check", "--parent", "."])
    assert "--table" in capsys.readouterr().err
