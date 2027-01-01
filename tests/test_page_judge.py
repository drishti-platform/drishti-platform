# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""How the upgrade proof reads a page (drill/page_judge.py): a warning's code is said apart, an error's fails the page."""
import sys
from pathlib import Path

DRILL = Path(__file__).resolve().parents[1] / "drill"
sys.path.insert(0, str(DRILL))
import page_judge  # noqa: E402


def test_a_warning_code_is_said_apart_and_an_error_fails_the_page():
    assert page_judge.read(200, "<p>ok</p>") == (True, [], [])
    assert page_judge.read(200, 'title="a build is refused (DRS-5218)"') == (True, [], ["DRS-5218"])
    assert page_judge.read(200, "DRS-5218 and DRS-2008") == (False, ["DRS-2008"], ["DRS-5218"])
    assert page_judge.read(200, "There is no page") == (False, ["There is no page"], [])
    assert page_judge.read(500, "") == (False, [], [])
    assert "page_judge.read(" in (DRILL / "upgrade_checks.py").read_text(encoding="utf-8")
