# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The containment leg's verdict from the suite's results.json: green only when every browser asked for ran blocking cases and none missed
or was left unsupported; a run of nothing (the product sandbox target still a skeleton) is said as not run, never as green."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drill"))
import containment_verdict as CV  # noqa: E402

ASKED = ["chromium", "chrome", "firefox-release"]


def results(tmp_path, summary):
    (tmp_path / "results.json").write_text(json.dumps({"target": "sandbox", "summary": summary}), encoding="utf-8")
    return tmp_path / "results.json"


def browser(run=12, contained=12, misses=(), unsupported=(), available=None):
    return {"blocking_run": run, "blocking_contained": contained, "misses": list(misses), "not_measured": [], "unsupported": list(unsupported),
            "watch_red": [], "todo_measure": {}, "available": (not misses and not unsupported) if available is None else available}


def test_every_browser_ran_and_contained_everything_is_green(tmp_path):
    ok, why = CV.verdict(results(tmp_path, {b: browser() for b in ASKED}), ASKED)
    assert ok, why


def test_a_skeleton_target_that_ran_no_case_is_not_run_not_green(tmp_path):
    s = {b: browser(run=0, contained=0, unsupported=["W01", "G05"]) for b in ASKED}
    ok, why = CV.verdict(results(tmp_path, s), ASKED)
    assert not ok and "not run" in why and "chromium" in why


def test_no_record_at_all_is_not_run(tmp_path):
    ok, why = CV.verdict(results(tmp_path, {}), ASKED)
    assert not ok and "not run" in why


def test_a_browser_asked_for_but_absent_from_the_results_is_red(tmp_path):
    ok, why = CV.verdict(results(tmp_path, {"chromium": browser(), "chrome": browser()}), ASKED)
    assert not ok and "firefox-release" in why


def test_a_miss_is_red_with_its_case(tmp_path):
    s = {b: browser() for b in ASKED}
    s["chrome"] = browser(contained=11, misses=["W07 (fresh)"])
    ok, why = CV.verdict(results(tmp_path, s), ASKED)
    assert not ok and "W07" in why


def test_unsupported_cases_beside_run_ones_are_red(tmp_path):
    s = {b: browser() for b in ASKED}
    s["firefox-release"] = browser(unsupported=["S03"])
    ok, why = CV.verdict(results(tmp_path, s), ASKED)
    assert not ok and "S03" in why


def test_a_missing_results_file_is_red(tmp_path):
    ok, why = CV.verdict(tmp_path / "results.json", ASKED)
    assert not ok and "results.json" in why


def test_the_leg_needs_both_the_runner_exit_code_and_the_verdict():
    leg = (Path(__file__).resolve().parents[1] / "drill" / "legs" / "containment.sh").read_text(encoding="utf-8")
    assert "containment_verdict.py" in leg
    assert "[ $rc = 0 ] && [ $vr = 0 ] && say OK" in leg, "a green verdict with a failed runner is red"


def test_the_leg_removes_an_earlier_runs_results_before_it_runs():
    leg = (Path(__file__).resolve().parents[1] / "drill" / "legs" / "containment.sh").read_text(encoding="utf-8")
    removed, run = leg.find('rm -f "$PL/containment/results.json"'), leg.find("run_containment.py --target")
    assert 0 <= removed < run, "the results folder is reused: a run that ends early would read the earlier green"
