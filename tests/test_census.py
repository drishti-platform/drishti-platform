# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""guards/census.py and guards/capability_ledger.py on small inputs."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "guards"))
census = pytest.importorskip("census")
import capability_ledger as ledger  # noqa: E402


def test_console_routes_with_prefix_and_api_route():
    src = ('router = APIRouter(prefix="/admin")\n@router.get("/users")\ndef a(): ...\n'
           '@router.api_route("/x", methods=["GET", "POST"])\ndef b(): ...\n@cache.get("k")\ndef c(): ...\n')
    assert sorted(census.pages(src))[:3] == ["GET /admin/users", "GET /admin/x", "POST /admin/x"]


def test_table_names_take_the_first_name_under_its_file():
    text = "### Console: `a.yaml`\n| Key | Type |\n|---|---|\n| `x.y` / `.z` | s |\n\n| Other | n |\n| `q` | s |\n"
    assert list(census.table_names(text, "Key")) == [("a.yaml", "x.y")]


def test_compare_allows_added_and_forwarded_not_missing():
    old = "# c\nkind\tdoor\tdeclared in\ncli-command\ta\tf\ncli-command\tb\tf\n"
    new = "kind\tdoor\tdeclared in\ncli-command\ta2\tf\ncli-command\tb\tg\ncli-command\tc\tf\n"
    assert census.missing(old, new) == [("cli-command", "a")]
    assert census.missing(old, new, "cli-command\ta\ta2\n") == []
    assert census.missing(old, new, "cli-command\ta\tnot-there\n") == [("cli-command", "a")]


def test_ledger_rows(tmp_path):
    (tmp_path / "r").mkdir()
    (tmp_path / "r" / "test_ok.py").write_text("def test_a(): pass\n", encoding="utf-8")
    (tmp_path / "r" / "OffTest.java").write_text("@Disabled\nclass OffTest {}\n", encoding="utf-8")
    good = "A1\tstores\tr/test_ok.py r\n"
    assert ledger.problems(good, tmp_path) == []
    bad = "A1\ta\t\nA2\tb\tr/gone.py\nA2\tc\tr/OffTest.java\n"
    assert [x.split(":")[0] for x in ledger.problems(bad, tmp_path, good + "A9\td\tr\n")] == ["A1", "A2", "A2", "A2", "A9"]


def test_an_owed_proof_is_reported_until_required(tmp_path):
    f = tmp_path / "l.tsv"
    f.write_text("a\tstores\tproof owed\n", encoding="utf-8")
    assert ledger.main([str(f), "--parent", str(tmp_path)]) == 0
    assert ledger.main([str(f), "--parent", str(tmp_path), "--require-proofs"]) == 1


def test_the_shipped_ledger_is_well_formed():
    rows = ledger.rows((Path(__file__).resolve().parents[1] / "guards" / "capability-ledger.tsv").read_text(encoding="utf-8"))
    assert len(rows) >= 126 and len({r[0] for r in rows}) == len(rows) and all(r[1] and r[2] for r in rows)
