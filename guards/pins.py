#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard pins (i11 test plan, section 3): ONE table of pin sites (pins.yaml), checked against every repository.

    python3 guards/pins.py [--table pins.yaml] [--parent DIR] [--ref origin/i10/develop] [--repo NAME=PATH] [--release [NAME]] [--json]

For each product of the table the values of its sites must agree (the first site is the authority), each must have a release label's form
(a bare commit id is refused; with ``--release`` a ``-dev`` or SNAPSHOT label is refused too), and a site that cannot be read in a repository that
is present is a finding (the table, or the repository, moved). ``--release NAME`` also holds each product's version to the row ``releases: NAME`` of
platform.yaml (a row that does not exist is a finding). A repository that is not present is skipped and named in the notes."""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import guard_lib as gl  # noqa: E402

GUARD = "pins"
HERE = Path(__file__).resolve().parent.parent
LABEL = re.compile(r"^\d+(\.\d+){1,3}([._][A-Za-z0-9_]+)*$")
DEV = re.compile(r"-dev|SNAPSHOT", re.I)
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def _norm(v: str) -> str:
    v = str(v).strip()
    return v[1:] if re.match(r"^v\d", v) else v


def read_site(tree: gl.Tree, site: dict) -> tuple[str | None, str]:
    """(value, where) of one site; value None with the reason in ``where`` when the site cannot be read."""
    kind = site["kind"]
    if kind == "dirname":
        folders = sorted({"/".join(p.split("/")[:len(site["root"].split("/"))]) for p in tree.files()
                          if _under(p, site["root"])})
        if len(folders) != 1:
            return None, f"{site['root']}: expected one folder, found {[f.rsplit('/', 1)[-1] for f in folders] or 'none'}"
        return folders[0].rsplit("/", 1)[-1], folders[0]
    files = gl.glob_files(tree, site["file"]) if "*" in site["file"] else ([site["file"]] if tree.exists(site["file"]) else [])
    if len(files) != 1:
        return None, f"{site['file']}: " + ("not found" if not files else f"{len(files)} files match")
    path, text = files[0], tree.text(files[0]) or ""
    try:
        if kind == "pom":
            m = re.search(r"<%s>\s*([^<\s]+)\s*</%s>" % (re.escape(site["key"]), re.escape(site["key"])), text)
        elif kind == "pom-version":
            root = ET.fromstring(text)
            ns = {"m": root.tag.partition("}")[0].lstrip("{")}
            e = root.find("m:version", ns)
            if e is None:
                e = root.find("m:parent/m:version", ns)
            return (e.text.strip() if e is not None and e.text else None), path
        elif kind == "keyvalue":
            m = re.search(r"(?m)^%s\s*=\s*(\S+)" % re.escape(site["key"]), text)
        elif kind == "regex":
            m = re.search(site["pattern"], text, re.S if "(?s)" in site["pattern"] else 0)
        elif kind == "json":
            cur = json.loads(text)
            for k in site["key"].split("."):
                cur = cur[k]
            return str(cur), path
        else:
            return None, f"{path}: unknown kind {kind}"
    except (KeyError, TypeError, ValueError, ET.ParseError) as e:
        return None, f"{path}: unreadable ({type(e).__name__}: {e})"
    return (m.group(1).strip(), path) if m else (None, f"{path}: no {site.get('key') or site.get('pattern')}")


def _under(path: str, root_glob: str) -> bool:
    parts, rparts = path.split("/"), root_glob.split("/")
    if len(parts) <= len(rparts):
        return False
    return all(gl.fnmatch.fnmatchcase(parts[i], rparts[i]) for i in range(len(rparts)))


def label_problem(v: str, release: bool) -> str | None:
    if COMMIT.match(v):
        return f"{v} is a commit id, not a version label"
    if release and DEV.search(v):
        return f"{v} is a development label: not allowed at a release"
    base = DEV.split(v)[0].rstrip("-+.")
    if not LABEL.match(base):
        return f"{v} is not a version label"
    return None


def check(table: dict, repos: gl.RepoSet, release=None, release_row: dict | None = None) -> tuple[list[gl.Finding], list[str]]:
    findings, notes, absent = [], [], set()
    for product, spec in table["products"].items():
        values: list[tuple[str, str, str, str]] = []     # (value, repo, where, kind)
        for site in spec["sites"]:
            tree = repos.get(site["repo"])
            if tree is None:
                absent.add(site["repo"])
                continue
            v, where = read_site(tree, site)
            if v is None:
                findings.append(gl.Finding(GUARD, site["repo"], where.split(":")[0], f"{product}: pin site unreadable: {where}"))
                continue
            values.append((_norm(v), site["repo"], where, site["kind"]))
        for v, repo, where, _ in values:
            p = label_problem(v, bool(release))
            if p:
                findings.append(gl.Finding(GUARD, repo, where, f"{product}: {p}"))
        if values:
            auth = values[0]
            for v, repo, where, _ in values[1:]:
                if v != auth[0]:
                    findings.append(gl.Finding(GUARD, repo, where, f"{product}: {v} but the authority ({auth[1]}: {auth[2]}) says {auth[0]}"))
            if release_row is not None and spec.get("platform_key"):
                row = release_row.get(spec["platform_key"])
                if row is None:
                    findings.append(gl.Finding(GUARD, "drishti-platform", "platform.yaml", f"{product}: release row {release} names no {spec['platform_key']}"))
                elif (said := _norm(row).replace(".i_", ".i")) != auth[0] and not said.startswith(auth[0] + "."):      # the tag v2.9.11.i_12 is the revision 2.9.11.i12; a patch tag keeps its release's
                    findings.append(gl.Finding(GUARD, "drishti-platform", "platform.yaml", f"{product}: release row {release} says {row} but {auth[1]} says {auth[0]}"))
    if absent:
        notes.append("repositories not present, their sites skipped: " + ", ".join(sorted(absent)))
    return findings, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    ap.add_argument("--table", default=str(HERE / "pins.yaml"))
    ap.add_argument("--release", nargs="?", const="-", help="a release: no -dev labels; with a name, also the row of platform.yaml")
    a = ap.parse_args(argv)
    table = gl.load_table(Path(a.table))
    repos = gl.repo_set(a, HERE)
    row = None
    if a.release and a.release != "-":
        import platform_lib as pl
        tree = repos.get("drishti-platform")
        cfg = pl.parse_yaml(tree.text("platform.yaml") if tree else (HERE / "platform.yaml").read_text(encoding="utf-8"))
        row = (cfg.get("releases") or {}).get(a.release) or {}
    try:
        findings, notes = check(table, repos, a.release, row)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a, notes)


if __name__ == "__main__":
    sys.exit(main())
