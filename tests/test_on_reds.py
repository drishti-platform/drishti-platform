# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/on_reds.py: the browser leg accepts one test, red with its own words, and nothing beside it."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drill"))
import on_reds  # noqa: E402

OK = '<testcase classname="drishti-console.tests.test_a_browser" name="test_a"/>'


def red(cls=on_reds.KNOWN[0], name=on_reds.KNOWN[1], words=on_reds.WORDS, tag="failure"):
    return f'<testcase classname="drishti-console.tests.{cls}" name="{name}"><{tag} message="Locator expected">Actual value: 1 problem{words}: use its own level</{tag}></testcase>'


def run(tmp_path, *bodies):
    files = []
    for i, b in enumerate(bodies):
        files.append(tmp_path / f"{i}.xml")
        if b is not None:
            files[-1].write_text(b if b.startswith("!") else f"<testsuites><testsuite>{b}</testsuite></testsuites>")
    rc = on_reds.main([str(tmp_path / "known.tsv"), *map(str, files)])
    return rc, (tmp_path / "known.tsv").read_text()


def test_all_green_and_the_one_known_red_with_its_words_go_on(tmp_path):
    assert run(tmp_path, OK, OK) == (0, "")
    rc, known = run(tmp_path, OK + red(), OK + red())
    assert rc == 0 and known == f"drishti-console.tests.{'.'.join(on_reds.KNOWN)}\t{on_reds.WORDS}\n"


@pytest.mark.parametrize("bodies", [
    (OK + red(words="Timeout 20000ms"), OK), (OK + red(name="test_another"), OK), (OK + red(cls="test_b_browser"), OK), (OK + red(tag="error"), OK),
    (OK + red() + red(cls="test_b_browser", name="test_b", words="x"), OK), (OK, None), (OK, "!not xml"), (OK, ""), (red(), OK),
], ids=["other words", "another test of the file", "the same name in another file", "an error at set-up", "a second red", "no report", "unreadable", "nothing ran", "nothing passed"])
def test_anything_else_stops_and_accepts_nothing(tmp_path, bodies):
    assert run(tmp_path, *bodies) == (1, "")


def test_a_red_that_passes_alone_in_its_file_is_a_logged_flake_and_one_red_again_still_stops(tmp_path):
    flaky = '<testcase classname="drishti-console.tests.test_b_browser" name="test_b"><failure message="Timeout 20000ms">x</failure></testcase>'
    again = tmp_path / "again"
    again.mkdir()
    (again / "on-again-test_b_browser.xml").write_text('<testsuites><testsuite><testcase classname="drishti-console.tests.test_b_browser" name="test_b"/></testsuite></testsuites>')
    (tmp_path / "0.xml").write_text(f"<testsuites><testsuite>{OK}{flaky}</testsuite></testsuites>")
    assert on_reds.main([str(tmp_path / "known.tsv"), str(tmp_path / "0.xml"), "--again", str(again)]) == 0
    assert "drishti-console.tests.test_b_browser.test_b" in (again / "flakes.log").read_text()
    (again / "on-again-test_b_browser.xml").write_text('<testsuites><testsuite><testcase classname="drishti-console.tests.test_b_browser" name="test_b"><failure message="m">x</failure></testcase></testsuite></testsuites>')
    assert on_reds.main([str(tmp_path / "known.tsv"), str(tmp_path / "0.xml"), "--again", str(again)]) == 1
    assert on_reds.main([str(tmp_path / "known.tsv"), str(tmp_path / "0.xml")]) == 1          # without a re-run nothing is a flake


def test_the_red_list_holds_every_red_test_and_is_not_written_when_a_red_is_no_test(tmp_path):
    (tmp_path / "0.xml").write_text(f"<testsuites><testsuite>{OK}{red(name='test_another', words='old picture')}</testsuite></testsuites>")
    (tmp_path / "1.xml").write_text(f"<testsuites><testsuite>{OK}</testsuite></testsuites>")
    out = tmp_path / "red.tsv"
    assert on_reds.main(["reds", str(out), f"1:{tmp_path}/0.xml", f"0:{tmp_path}/1.xml", f"5:{tmp_path}/none.xml"]) == 0
    assert "test_another\t" in out.read_text() and "old picture" in out.read_text() and out.read_text().count("\n") == 1
    out.unlink()
    for bad in (f"2:{tmp_path}/0.xml", f"1:{tmp_path}/1.xml", f"1:{tmp_path}/none.xml"):
        assert on_reds.main(["reds", str(out), bad]) == 1 and not out.exists(), bad


def test_again_runs_the_red_tests_of_each_file_alone_in_its_own_process(tmp_path):
    home = tmp_path / "home"
    (home / "suite" / "tests").mkdir(parents=True)
    (home / "suite" / "tests" / "test_x.py").write_text("def test_a():\n    pass\n\nclass TestK:\n    def test_k(self):\n        pass\n")
    report = tmp_path / "main.xml"
    report.write_text('<testsuites><testsuite>'
                      '<testcase classname="suite.tests.test_x" name="test_a"><failure message="m">x</failure></testcase>'
                      '<testcase classname="suite.tests.test_x.TestK" name="test_k"><error message="m">x</error></testcase>'
                      '<testcase classname="suite.tests.test_x" name="test_green"/></testsuite></testsuites>')
    assert on_reds.test_id(next(c for c in on_reds.cases_of(report) if c.get("name") == "test_k"), home) == ("suite/tests/test_x.py", "suite/tests/test_x.py::TestK::test_k")
    calls = []
    real = on_reds.subprocess.run
    on_reds.subprocess.run = lambda cmd, **k: calls.append((cmd, k["cwd"])) or type("R", (), {"returncode": 0})()
    try:
        assert on_reds.again(tmp_path / "again", "py", [report], home) == 0
    finally:
        on_reds.subprocess.run = real
    assert len(calls) == 1 and calls[0][1] == home and "-n" in calls[0][0] and calls[0][0][-2:] == ["suite/tests/test_x.py::test_a", "suite/tests/test_x.py::TestK::test_k"]
    assert (tmp_path / "again" / "on-again-test_x.log").is_file()


def test_the_reset_test_is_no_known_red_any_more(tmp_path):
    """The Reset race of the report page is fixed: its test is green or it stops the leg, whatever its words."""
    cls, name = "test_rupaka_reports_browser", "test_a_bookmark_and_reset_go_through_the_page_route_and_the_row_shows_the_servers_values"
    assert (cls, name) not in on_reds.KNOWNS
    words = 'waiting for locator("[data-visual=\\"trades\\"] :is(.bi-card-value, .dv-metric-value)")'
    assert run(tmp_path, OK + red(cls=cls, name=name, words=words), OK) == (1, "")
