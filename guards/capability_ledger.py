#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The capability ledger's guard: every capability names a proof that is still there, and the ledger only gains rows.

  guards/capability_ledger.py LEDGER --parent DIR [--base OLD-LEDGER] [--require-proofs]

LEDGER is tab-separated, one capability a line ('#' lines are comments): id, capability, proofs. proofs are space-separated repository/path entries, each a
test file or folder in a clone under DIR, or the words "proof owed": such a line is listed but fails only with --require-proofs. A line fails when its id repeats, it names no proof, a proof is not there, or a proof file is switched off as a
whole (@Disabled on the class, a module-level pytest skip). With --base every id of the old ledger must still be in the new one. rc 1 on any failure, rc 2
when a file cannot be read. Standard library only."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

OFF = (re.compile(r"(?m)^@Disabled\b"), re.compile(r"(?m)^pytestmark\s*=.*\bskip\b"), re.compile(r"(?m)^pytest\.skip\(.*allow_module_level"))


def rows(text: str) -> list[list[str]]:
    return [(x.split("\t") + ["", ""])[:3] for x in text.splitlines() if x.strip() and not x.startswith("#")]


OWED = "proof owed"


def owed(ledger: str) -> list[str]:
    return [key for key, _, proofs in rows(ledger) if proofs.strip() == OWED]


def problems(ledger: str, parent: Path, base: str = "") -> list[str]:
    out, seen = [], set()
    for key, _, proofs in rows(ledger):
        if key in seen:
            out.append(f"{key}: the id is used twice")
        seen.add(key)
        if not proofs.split():
            out.append(f"{key}: names no proof")
        for proof in [] if proofs.strip() == OWED else proofs.split():
            f = parent / proof
            if not f.exists():
                out.append(f"{key}: the proof {proof} is not there")
            elif f.is_file() and any(p.search(f.read_text(encoding="utf-8", errors="replace")) for p in OFF):
                out.append(f"{key}: the proof {proof} is switched off")
    out += [f"{key}: a row of the earlier ledger is gone" for key in sorted({r[0] for r in rows(base)} - seen)]
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="capability_ledger.py", description="Check the capability ledger.")
    ap.add_argument("ledger", type=Path)
    ap.add_argument("--parent", type=Path, required=True)
    ap.add_argument("--base", type=Path)
    ap.add_argument("--require-proofs", action="store_true", help="a line still owing its proof is a failure")
    a = ap.parse_args(argv)
    try:
        text = a.ledger.read_text(encoding="utf-8")
        found = problems(text, a.parent, a.base.read_text(encoding="utf-8") if a.base else "")
    except OSError as e:
        print(f"capability_ledger: {e}", file=sys.stderr)
        return 2
    waiting = owed(text)
    if a.require_proofs:
        found += [f"{key}: its proof is owed" for key in waiting]
    for line in found if a.require_proofs else found + [f"{key}: proof owed (report only)" for key in waiting]:
        print(line)
    print(f"capability_ledger: {len(rows(text))} row(s), {len(waiting)} owing a proof, {len(found)} failure(s)", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
