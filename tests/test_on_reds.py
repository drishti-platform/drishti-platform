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
