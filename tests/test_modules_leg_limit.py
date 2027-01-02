# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Leg modules: the conformance and doors pass gets a limit that follows the catalogue (5 minutes a module, never under 100), and it writes each row
as it comes (python -u), so a pass stopped at its limit still shows every module it reached."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEG = (ROOT / "drill" / "legs" / "modules.sh").read_text(encoding="utf-8")


def limit_for(tmp_path: Path, modules: int) -> str:
    """The leg's own N= and LIMIT= lines, run over a catalogue checkout of this many modules."""
    m = tmp_path / f"m{modules}"
    for i in range(modules):
        (m / "modules" / f"mod{i}").mkdir(parents=True)
        (m / "modules" / f"mod{i}" / "module.yaml").write_text("id: x\n", encoding="utf-8")
    lines = [line for line in LEG.splitlines() if line.startswith("N=")]
    assert len(lines) == 1, "the leg counts the modules in one line"
    out = subprocess.run(["bash", "-c", f'M="{m}"; {lines[0]}; echo $LIMIT'], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def test_the_limit_is_five_minutes_a_module_and_never_under_a_hundred(tmp_path):
    assert limit_for(tmp_path, 0) == "100"
    assert limit_for(tmp_path, 12) == "100"
    assert limit_for(tmp_path, 29) == "145"
    assert limit_for(tmp_path, 60) == "300"


def test_the_pass_runs_unbuffered_under_that_limit():
    call = next(line for line in LEG.splitlines() if "tools/conformance.py" in line and "heavy.sh" in line)
    assert re.search(r'"\$DRISHTI_PYTHON" -u tools/conformance\.py', call), call
    assert "HEAVY_TIMEOUT=${LIMIT}m" in call, call
