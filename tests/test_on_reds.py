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



def test_the_reset_test_is_no_known_red_any_more(tmp_path):
    """The Reset race of the report page is fixed: its test is green or it stops the leg, whatever its words."""
    cls, name = "test_rupaka_reports_browser", "test_a_bookmark_and_reset_go_through_the_page_route_and_the_row_shows_the_servers_values"
    assert (cls, name) not in on_reds.KNOWNS
    words = 'waiting for locator("[data-visual=\\"trades\\"] :is(.bi-card-value, .dv-metric-value)")'
    assert run(tmp_path, OK + red(cls=cls, name=name, words=words), OK) == (1, "")
