# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The drill's libs leg runs the Lake's containers part and the parity kit on PostgreSQL and Aerospike (i12 B5): a red when Docker is unusable, never a skip."""
import subprocess
from pathlib import Path

LIBS = Path(__file__).resolve().parent.parent / "drill" / "legs" / "libs.sh"


def test_libs_leg_runs_the_containers_parts():
    s = LIBS.read_text()
    assert "tools/ci/check.py --skip-build --containers" in s
    assert "tools/tck/tck.py --containers --stores postgres,aerospike" in s
    assert "RED=1" in s.partition("lake containers")[2], "a failing containers part must turn the leg red"


def test_libs_leg_never_skips_the_containers_parts():
    s = LIBS.read_text().lower()
    after = s.partition("lake containers")[2]
    assert "skip " not in after.replace("--skip-build", "") and "|| true" not in after


def test_libs_leg_is_valid_shell():
    assert subprocess.run(["bash", "-n", str(LIBS)]).returncode == 0
