#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The reuse proof: build the released packages (packages.py), then run the consumer's tests against them.

    python3 reuse/run.py [--from DIR] [--work DIR] [--browser]

Without --browser only Node runs (a few seconds once the packages exist). With it, browser_test.py drives Chromium through
Playwright, which needs the test interpreter (DRISHTI_PYTHON) and a heavy slot."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import packages

HERE = Path(__file__).resolve().parent


def environment(built: dict[str, Path]) -> dict[str, str]:
    return dict(os.environ, REUSE_ELEMENTS=str(built["elements"]), REUSE_RACHANA=str(built["rachana"] / "drishti_rachana"),
                REUSE_GENUI=str(built["genui"]), PYTHONDONTWRITEBYTECODE="1")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="source", type=Path)
    ap.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "drishti-reuse-proof")
    ap.add_argument("--browser", action="store_true")
    a = ap.parse_args(argv)
    if not shutil.which("node"):
        print("reuse proof: node is not on PATH", file=sys.stderr)
        return 2
    try:
        built = packages.build(a.work.resolve(), a.source)
    except packages.PackageError as e:
        print(f"reuse proof: {e}", file=sys.stderr)
        return 1
    env = environment(built)
    tests = sorted(str(p) for p in (HERE / "tests").glob("*.test.mjs"))
    rc = subprocess.run(["node", "--test", *tests], env=env).returncode
    if a.browser:
        python = os.environ.get("DRISHTI_PYTHON", sys.executable)
        rc = subprocess.run([python, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", str(HERE / "browser_test.py")], env=env).returncode or rc
    return 1 if rc else 0


if __name__ == "__main__":
    sys.exit(main())
