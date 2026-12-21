# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Carries the filled "Jira key" column of an edited workbook into the next rebuild. Standard library only.

read_keys(xlsx)  -> {Item ID or Epic ID: Jira key} for every row whose Jira key cell is filled, on every sheet that has both columns
carry(reg, xlsx) -> merges them into the id register's "keys" map and returns how many are new or changed.
A key that is blank in the workbook never erases a key that is already remembered; a changed key replaces the old one.
"""
import json
import re
import zipfile
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
ID_HEADERS = ("Item ID", "Epic ID")


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n


def _rows(z: zipfile.ZipFile, path: str, shared: list):
    for row in ET.fromstring(z.read(path)).iter("{%s}row" % NS["m"]):
        out = {}
        for c in row.findall("m:c", NS):
            t = c.get("t")
            if t == "inlineStr":
                v = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
            else:
                e = c.find("m:v", NS)
                v = "" if e is None or e.text is None else (shared[int(e.text)] if t == "s" else e.text)
            out[_col(c.get("r"))] = v.strip()
        yield out


def read_keys(xlsx) -> dict:
    keys = {}
    with zipfile.ZipFile(xlsx) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = ["".join(x.text or "" for x in si.iter("{%s}t" % NS["m"])) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        for s in wb.find("m:sheets", NS):
            target = rels[s.get("{%s}id" % NS["r"])].lstrip("/")
            path = target if target.startswith("xl/") else "xl/" + target
            head = None
            for row in _rows(z, path, shared):
                if head is None:
                    idc = next((c for c, v in row.items() if v in ID_HEADERS), None)
                    kc = next((c for c, v in row.items() if v == "Jira key"), None)
                    if idc is None or kc is None:
                        break
                    head = (idc, kc)
                    continue
                i, k = row.get(head[0], ""), row.get(head[1], "")
                if i and k:
                    keys[i] = k
    return keys


def carry(reg: dict, xlsx) -> int:
    mine = reg.setdefault("keys", {})
    changed = 0
    for i, k in read_keys(xlsx).items():
        if mine.get(i) != k:
            mine[i] = k
            changed += 1
    return changed


if __name__ == "__main__":
    import sys
    print(json.dumps(read_keys(sys.argv[1]), indent=1))
