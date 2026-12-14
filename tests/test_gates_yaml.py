# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Every repository's tools/gates.yaml is valid YAML: PyYAML and quick.py's own subset reader (guards/guard_lib.py) read it to the same value.
The index repository's own file is always checked; the sibling clones next to it are checked when they exist. Pure Python."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "guards"))
import guard_lib as gl  # noqa: E402

yaml = pytest.importorskip("yaml")
REPOS = ["drishti", "drishti-banking", "drishti-elements", "drishti-rachana", "drishti-rupaka"]


def both(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8")), gl.load_table(path)


def test_index_gates_yaml_reads_the_same_both_ways():
    full, mini = both(ROOT / "tools" / "gates.yaml")
    assert full == mini


def test_a_colon_inside_a_quoted_value_reads_the_same_both_ways(tmp_path):
    f = tmp_path / "gates.yaml"
    f.write_text('repo: demo\nexempt:\n  - path: tools/x.py\n    reason: "the runner itself: calls it (a --check)"\n', encoding="utf-8")
    full, mini = both(f)
    assert full == mini and full["exempt"][0]["reason"].startswith("the runner itself: ")


@pytest.mark.parametrize("repo", REPOS)
def test_sibling_gates_yaml_reads_the_same_both_ways(repo):
    f = ROOT.parent / repo / "tools" / "gates.yaml"
    if not f.is_file():
        pytest.skip(f"{repo} is not cloned beside the index repository")
    full, mini = both(f)
    assert full == mini
