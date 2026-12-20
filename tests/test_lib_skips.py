# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The libs leg of the drill: a test that skips because its data folder isn't named makes the leg red (drill/lib_skips.py)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "drill"))
import lib_skips  # noqa: E402


def report(checkout: Path, kind: str, cls: str, *cases: str) -> None:
    at = checkout / "java" / "m" / "target" / kind
    at.mkdir(parents=True, exist_ok=True)
    (at / f"TEST-{cls}.xml").write_text(f'<testsuite>{"".join(cases)}</testsuite>', encoding="utf-8")


def test_only_a_skip_on_the_list_is_let_through(tmp_path, capsys):
    risk, lake = tmp_path / "drishti-risk", tmp_path / "drishti-lake"
    report(risk, "surefire-reports", "a.B", '<testcase classname="a.B" name="ran"/>')
    assert lib_skips.main([str(risk)]) == 0
    report(risk, "surefire-reports", "a.P", '<testcase classname="a.P" name="parity"><skipped message="no Drishti reference checkout"/></testcase>')
    report(risk, "failsafe-reports", "a.IT", '<testcase classname="a.IT" name="each(int)[1]"><skipped/></testcase>')
    assert lib_skips.main([str(risk)]) == 1
    out = capsys.readouterr().out
    assert "a.P.parity: no Drishti reference checkout" in out and "a.IT.each(int)[1]: no reason given" in out
    name = sorted(lib_skips.known("drishti-lake"))[0]
    report(lake, "surefire-reports", "x", f'<testcase classname="{name.rsplit(".", 1)[0]}" name="{name.rsplit(".", 1)[1]}"><skipped message="parked"/></testcase>')
    assert lib_skips.main([str(lake)]) == 0
    assert lib_skips.unknown(lake.rename(tmp_path / "drishti-api"))                # the list is per library


def test_the_leg_names_risks_reference_data_and_judges_the_skips_of_every_library():
    leg = (ROOT / "drill" / "legs" / "libs.sh").read_text(encoding="utf-8")
    loop = leg.split("for r in $LIBS; do")[-1]
    assert '-Drisk.reference.dir=$REF' in loop and "lib_skips.py" in loop.split("\ndone")[0] and "|| RED=1" in loop
    assert not lib_skips.known("drishti-risk")
