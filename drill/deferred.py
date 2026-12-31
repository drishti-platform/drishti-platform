#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The parts put off for a release (drill/deferred.tsv): a deferred part is neither owed nor red, and the release page says what was not proven.

  drill/deferred.py PART RELEASE [RELEASE ...]   prints the reason and rc 0 when the part is deferred for any of the names (a drill label and the release it stands for), else rc 1"""
import sys
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "deferred.tsv"


def rows(*releases: str) -> list[dict[str, str]]:
    """The table's rows that name any of these releases."""
    wanted = {r.lower() for r in releases if r}
    out = [dict(zip(("part", "releases", "date", "reason", "limitation"), x.split("\t"))) for x in TABLE.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    return [r for r in out if wanted & set(r["releases"].lower().split())]


def reason(part: str, *releases: str) -> str:
    """Why the part is deferred for one of these releases, or ''."""
    return next((r["reason"] for r in rows(*releases) if r["part"] == part), "")


if __name__ == "__main__":
    said = reason(sys.argv[1], *sys.argv[2:])
    if said:
        print(said)
    sys.exit(0 if said else 1)
