#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard pack-sha (i11 test plan, section 3): a vendored pack is what it says it is, in every repository that holds a copy (pins.yaml, ``packs:``).

    python3 guards/pack_sha.py [--table pins.yaml] [--parent DIR] [--ref origin/i10/develop] [--repo NAME=PATH] [--json]
    python3 guards/pack_sha.py --print        the tree hash of every vendored copy (to record in pins.yaml after a re-vendor)

Checks, per pack: (1) the folder's name is the version its manifest (``drishti-elements.json``) says; (2) the files a copy shares with the reference's
copy are byte-identical (a hand edit or a re-cut of one copy shows here); (3) a recorded ``tree_sha256`` equals the hash of the copy's folder (sha256
over the sorted lines ``<path> <sha256 of the file>``; an empty value is not checked); (4) the commit a copy's VENDOR note names (``commit_file`` and
``commit_pattern``) is the same in every copy that names one (compared by prefix)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_lib as gl  # noqa: E402
from pins import _under  # noqa: E402

GUARD = "pack-sha"
HERE = Path(__file__).resolve().parent.parent


def pack_root(tree: gl.Tree, glob: str) -> str | None:
    n = len(glob.split("/"))
    roots = sorted({"/".join(p.split("/")[:n]) for p in tree.files() if _under(p, glob)})
    return roots[0] if len(roots) == 1 else None


def file_hashes(tree: gl.Tree, root: str) -> dict[str, str]:
    prefix = root + "/"
    return {p[len(prefix):]: gl.sha256(tree.read(p) or b"") for p in tree.files() if p.startswith(prefix)}


def check(table: dict, repos: gl.RepoSet) -> tuple[list[gl.Finding], list[str]]:
    findings, notes = [], []
    for pack, spec in table["packs"].items():
        copies = {}
        for site in spec["sites"]:
            tree = repos.get(site["repo"])
            if tree is None:
                notes.append(f"{pack}: {site['repo']} not present")
                continue
            root = pack_root(tree, site["root"])
            if root is None:
                findings.append(gl.Finding(GUARD, site["repo"], site["root"], f"{pack}: expected exactly one vendored folder"))
                continue
            copies[site["repo"]] = (tree, root, site, file_hashes(tree, root))
        for repo, (tree, root, site, hashes) in copies.items():
            version = root.rsplit("/", 1)[-1]
            man = spec.get("manifest")
            if man and man in hashes:
                try:
                    said = str(json.loads(tree.text(f"{root}/{man}") or "{}").get("version"))
                except ValueError:
                    said = "unreadable"
                if said != version:
                    findings.append(gl.Finding(GUARD, repo, f"{root}/{man}", f"{pack}: the folder is {version} but the manifest says {said}"))
            rec = (site.get("tree_sha256") or "").strip()
            if rec:
                got = gl.tree_hash(tree, root)[0]
                if got != rec:
                    findings.append(gl.Finding(GUARD, repo, root, f"{pack}: tree hash {got[:12]} is not the recorded {rec[:12]} (re-vendored or edited: record it with --print)"))
        ref = spec.get("reference")
        if ref in copies:
            rhash = copies[ref][3]
            for repo, (_, root, _, hashes) in copies.items():
                if repo == ref:
                    continue
                own = set(spec.get("own") or [])         # files that describe the copy itself (a pack's own bill of materials), never compared
                diff = sorted(p for p in hashes.keys() & rhash.keys() if hashes[p] != rhash[p] and p not in own)
                if diff:
                    findings.append(gl.Finding(GUARD, repo, root, f"{pack}: {len(diff)} file(s) differ from the copy in {ref}, e.g. {', '.join(diff[:3])}"))
        commits = {}
        for repo, (tree, root, site, _) in copies.items():
            if site.get("commit_file") and site.get("commit_pattern"):
                t = tree.text(site["commit_file"]) or ""
                m = re.search(site["commit_pattern"], t, re.S)
                if m:
                    commits[repo] = m.group(1)
                else:
                    findings.append(gl.Finding(GUARD, repo, site["commit_file"], f"{pack}: the note names no commit of the copy"))
        if len(commits) > 1:
            first_repo, first = next(iter(commits.items()))
            for repo, c in commits.items():
                if not (c.startswith(first[:7]) or first.startswith(c[:7])):
                    findings.append(gl.Finding(GUARD, repo, "commit", f"{pack}: copy cut from {c[:10]} but {first_repo}'s from {first[:10]}"))
    return findings, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    ap.add_argument("--table", default=str(HERE / "pins.yaml"))
    ap.add_argument("--print", action="store_true", help="print each vendored copy's tree hash")
    a = ap.parse_args(argv)
    table = gl.load_table(Path(a.table))
    repos = gl.repo_set(a, HERE)
    try:
        if a.print:
            for pack, spec in table["packs"].items():
                for site in spec["sites"]:
                    tree = repos.get(site["repo"])
                    root = pack_root(tree, site["root"]) if tree else None
                    if root:
                        h, n = gl.tree_hash(tree, root)
                        print(f"{pack} {site['repo']} {root} files={n} tree_sha256={h}")
            return 0
        findings, notes = check(table, repos)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a, notes)


if __name__ == "__main__":
    sys.exit(main())
