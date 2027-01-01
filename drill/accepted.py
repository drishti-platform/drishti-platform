#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""Reds the owner accepted for a release (drill/accepted.tsv): the end check (stages.py judge) prints each one as ACCEPTED by the owner, with the date, the reason
and the evidence, never as green; the release page carries its limitation line. An acceptance holds for the leg's key it was given on only: any change of
what the leg reads makes the leg red again until it is green or accepted anew.

A row may name one test instead of the key, ``test:<test id>|<words of its red>``: it then holds on any key, so a change that moves the key without touching
that test does not void it. It accepts the leg only when the leg wrote what was red (proof-legs/<leg>-red.tsv, test reds alone) and every line of it is named so.

  drill/accepted.py LEG KEY RELEASE [RELEASE ...]   prints the acceptance and rc 0 when the leg's red on that key is accepted for any of the names, else rc 1

Tab-separated columns: leg, releases (space-separated), key (the leg's key, or its first characters, 16 or more), date, reason, evidence (a path), the line of the
release page's Known limitations block."""
from __future__ import annotations

import sys
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "accepted.tsv"
COLUMNS = ("leg", "releases", "key", "date", "reason", "evidence", "limitation")


def rows(*releases: str, table: Path | None = None) -> list[dict[str, str]]:
    """The table's rows that name any of these releases."""
    t = table or TABLE
    wanted = {r.lower() for r in releases if r}
    out = [dict(zip(COLUMNS, x.split("\t"))) for x in t.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")] if t.is_file() else []
    return [r for r in out if len(r) == len(COLUMNS) and wanted & set(r["releases"].lower().split())]


def accepted(leg: str, key: str, *releases: str, table: Path | None = None) -> dict[str, str] | None:
    """The owner's acceptance of the leg's red on this key (every row that matches, said together) for one of these releases, or None (a key prefix under 16 characters accepts nothing)."""
    hits = [r for r in rows(*releases, table=table) if r["leg"] == leg and len(r["key"]) >= 16 and key and key.startswith(r["key"])]
    if len(hits) < 2:
        return hits[0] if hits else None
    return {**hits[0], "reason": "; and ".join(r["reason"] for r in hits), "evidence": ", ".join(r["evidence"] for r in hits)}   # several reds of one leg: all said


def named(leg: str, reds: list[list[str]], *releases: str, table: Path | None = None) -> dict[str, str] | None:
    """The owner's acceptance of the leg's reds by name: ``reds`` are the leg's own (test id, what it said); None unless there are some and each has its row."""
    mine = [r for r in rows(*releases, table=table) if r["leg"] == leg and r["key"].startswith("test:")]
    hits = []
    for red in reds:
        found = [r for r in mine for name, _, words in [r["key"][5:].partition("|")] if len(red) == 2 and name == red[0] and words and words in red[1]]
        if not found:
            return None
        hits += [r for r in found if r not in hits]
    if not hits:
        return None
    return {**hits[0], "reason": "; and ".join(r["reason"] for r in hits), "evidence": ", ".join(r["evidence"] for r in hits)}


def said(r: dict[str, str]) -> str:
    return f"ACCEPTED by the owner ({r['date']}): {r['reason']}; evidence {r['evidence']}"


if __name__ == "__main__":
    r = accepted(sys.argv[1], sys.argv[2], *sys.argv[3:])
    if r:
        print(said(r))
    sys.exit(0 if r else 1)
