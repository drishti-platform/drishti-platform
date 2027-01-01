#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The containment leg's verdict, read from the suite's results.json (drishti-elements tests/containment/run_containment.py), never from its exit code:
green only when every browser asked for ran blocking cases, missed none and left none unsupported. A run in which no blocking case ran (the product
sandbox target is a skeleton until the library lands, so every case is unsupported) is said as NOT RUN: red, never a green of nothing.

    python3 drill/containment_verdict.py <results.json> chromium,chrome,firefox-release     exit 0 green, 1 red (the reason on stdout)"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def verdict(path: Path, asked: list[str]) -> tuple[bool, str]:
    """(green, the words): the results against the browsers asked for."""
    try:
        summary = json.loads(Path(path).read_text(encoding="utf-8")).get("summary") or {}
    except (OSError, ValueError) as e:
        return False, f"no readable {path}: {e}"
    if not any((s or {}).get("blocking_run") for s in summary.values()):
        unsupported = sorted({c for s in summary.values() for c in (s or {}).get("unsupported") or []})
        return False, (f"not run: no blocking case ran in {', '.join(asked)}"
                       + (f" ({len(unsupported)} case(s) unsupported by the target, such as {', '.join(unsupported[:3])})" if unsupported else ""))
    bad = []
    for b in asked:
        s = summary.get(b)
        if not s:
            bad.append(f"{b}: no result")
        elif not s.get("blocking_run"):
            bad.append(f"{b}: not run (no blocking case ran)")
        elif s.get("misses"):
            bad.append(f"{b}: missed {', '.join(s['misses'])}")
        elif s.get("unsupported"):
            bad.append(f"{b}: unsupported {', '.join(s['unsupported'])}")
    if bad:
        return False, "; ".join(bad)
    return True, "; ".join(f"{b}: {summary[b]['blocking_contained']}/{summary[b]['blocking_run']} blocking contained" for b in asked)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.splitlines()[-1].strip())
        return 2
    ok, why = verdict(Path(argv[0]), [b for b in argv[1].split(",") if b])
    print(why)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
