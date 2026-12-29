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


def test_the_reset_red_of_s13_is_accepted_only_with_its_own_words(tmp_path):
    cls, name = on_reds.KNOWN_RESET
    reset = red(cls=cls, name=name, words=on_reds.WORDS_RESET)
    rc, known = run(tmp_path, OK + reset, OK + red())
    assert rc == 0 and known.splitlines() == sorted([f"drishti-console.tests.{cls}.{name}\t{on_reds.WORDS_RESET}", f"drishti-console.tests.{'.'.join(on_reds.KNOWN)}\t{on_reds.WORDS}"],
                                                    key=lambda x: "reports" not in x)
    assert run(tmp_path, OK + red(cls=cls, name=name, words="Timeout 30000ms exceeded"), OK) == (1, "")
    assert run(tmp_path, OK + red(cls=cls, name="test_the_overview_opens_and_every_figure_adds_up", words=on_reds.WORDS_RESET), OK) == (1, "")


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
