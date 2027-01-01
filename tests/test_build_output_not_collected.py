# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""No repository's pytest run collects what a build left in a ``target`` folder: for the index and every checkout beside it that configures pytest,
its configuration is tried on a tree that holds a test file under ``tests/it/target``."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def configurations() -> list[Path]:
    found = []
    for repo in [ROOT, *sorted(d for d in ROOT.parent.glob("drishti*") if d.resolve() != ROOT and (d / ".git").exists())]:
        found += [f for f in (repo / "pytest.ini", repo / "python" / "pyproject.toml", repo / "pyproject.toml")
                  if f.is_file() and (f.name == "pytest.ini" or "[tool.pytest" in f.read_text(encoding="utf-8"))]
    return found


def test_a_test_file_under_target_is_never_collected(tmp_path):
    red = []
    for n, config in enumerate(configurations()):
        tree = tmp_path / str(n)
        (tree / "tests" / "it" / "target").mkdir(parents=True)
        shutil.copy(config, tree / config.name)
        (tree / "tests" / "test_kept.py").write_text("def test_kept():\n    pass\n")
        (tree / "tests" / "it" / "target" / "test_left_by_a_build.py").write_text("def test_left_by_a_build():\n    pass\n")
        out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:xdist", "tests"], cwd=tree,
                             capture_output=True, text=True, timeout=60).stdout
        if "test_kept" not in out or "test_left_by_a_build" in out:
            red.append(f"{config.parent.name}/{config.name}")
    assert configurations() and not red, f"collects build output (or collects nothing): {red}"
