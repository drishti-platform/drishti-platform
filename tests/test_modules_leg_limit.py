# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Leg modules: the pass's limit, the leg's kill time and the rolling slot follow the catalogue from one place (drill/modules_time.py), each above the one
before at every size, and the pass writes each row as it comes (python -u), so a pass stopped at its limit still shows every module it reached."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "drill"))
import modules_time  # noqa: E402
import rolling  # noqa: E402

LEG = (ROOT / "drill" / "legs" / "modules.sh").read_text(encoding="utf-8")
CHAIN = (ROOT / "drill" / "chain.sh").read_text(encoding="utf-8")


def catalogue(tmp_path: Path, modules: int) -> Path:
    """A drill root whose drishti-modules checkout holds this many modules."""
    for i in range(modules):
        (tmp_path / "drishti-modules" / "modules" / f"mod{i}").mkdir(parents=True)
        (tmp_path / "drishti-modules" / "modules" / f"mod{i}" / "module.yaml").write_text("id: x\n", encoding="utf-8")
    return tmp_path


def bash(script: str) -> str:
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.parametrize("modules, limit, kill, slot", [(12, 100, 120, 140), (29, 145, 165, 185), (60, 300, 320, 340)])
def test_the_leg_the_chain_and_the_rolling_slot_follow_the_catalogue(tmp_path, modules, limit, kill, slot):
    root = catalogue(tmp_path, modules)
    m = root / "drishti-modules"
    line = [x for x in LEG.splitlines() if x.startswith('T="')]
    assert len(line) == 1, "the leg asks for its limit in one line"
    # $0 is the leg's own path, so the line finds drill/modules_time.py as the leg does
    got = subprocess.run(["bash", "-c", f'M="{m}"; {line[0]}; echo $N $LIMIT', str(ROOT / "drill" / "legs" / "modules.sh")], capture_output=True, text=True, check=True)
    assert got.stdout.split() == [str(modules), str(limit)]
    fn = re.search(r"^kill_min\(\) \{.*?esac; \}$", CHAIN, re.M | re.S).group(0)
    assert bash(f'HERE="{ROOT / "drill"}"; DRILL_ROOT="{root}"; {fn}; kill_min modules') == str(kill)
    assert rolling.slot_min("modules", {"DRILL_ROOT": str(root)}) == slot
    assert limit < kill < slot == modules_time.slot(m)


def test_a_kill_time_set_by_hand_still_wins(tmp_path):
    fn = re.search(r"^kill_min\(\) \{.*?esac; \}$", CHAIN, re.M | re.S).group(0)
    assert bash(f'DRILL_KILL_MIN_modules=7; {fn}; kill_min modules') == "7"


def test_the_other_legs_keep_their_slots():
    assert rolling.slot_min("app1", {}) == 180 and rolling.slot_min("no-such-leg", {}) == 180 and "modules" not in rolling.SLOT_MIN


def test_the_pass_runs_unbuffered_under_that_limit():
    call = next(line for line in LEG.splitlines() if "tools/conformance.py" in line and "heavy.sh" in line)
    assert re.search(r'"\$DRISHTI_PYTHON" -u tools/conformance\.py', call), call
    assert "HEAVY_TIMEOUT=${LIMIT}m" in call, call
