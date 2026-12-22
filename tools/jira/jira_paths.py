# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Where the workbook tool reads and writes: arguments first, then environment, then the working folder. No machine path is written in any script.

    --src DIR    the folder that holds one clone per repository (environment DRISHTI_JIRA_SRC); used by parse.py and build.py
    --work DIR   the folder for the intermediate files parsed.json, items.json, model.json (default: the current folder); the tool changes into it
    --out FILE   the workbook to write (default: <work>/Drishti_Jira_Traceability.xlsx)
    --ids FILE   the permanent id register (default: ids.json beside the scripts, kept in the repository)
    --scrub FILE names to keep out of the workbook, one rule a line: word=replacement (environment DRISHTI_JIRA_SCRUB); the file is yours and is not kept in the repository
"""
import argparse
import os
import re
from pathlib import Path

_p = argparse.ArgumentParser(add_help=False)
for _n in ("--src", "--work", "--out", "--ids", "--scrub"):
    _p.add_argument(_n)
_a, _rest = _p.parse_known_args()
HERE = Path(__file__).resolve().parent
WORK = Path(_a.work or os.getcwd()).resolve()
SRC = Path(_a.src or os.environ.get("DRISHTI_JIRA_SRC") or WORK).expanduser().resolve()
OUT = Path(_a.out).resolve() if _a.out else WORK / "Drishti_Jira_Traceability.xlsx"
IDS = Path(_a.ids).resolve() if _a.ids else HERE / "ids.json"
RULES = []
_sf = _a.scrub or os.environ.get("DRISHTI_JIRA_SCRUB")
if _sf:
    RULES = [tuple(l.rstrip("\n").split("=", 1)) for l in open(_sf, encoding="utf-8") if "=" in l and not l.startswith("#")]
ALT = "|".join(re.escape(w) for w, _ in RULES) or "(?!)"          # matches nothing when no names are given


def scrub_words(t: str) -> str:
    for w, r in RULES:
        t = re.sub(rf"\b{re.escape(w)}\b", r, t)
    return t


WORK.mkdir(parents=True, exist_ok=True)
os.chdir(WORK)
