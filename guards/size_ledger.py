#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The size ledger: files and lines of every repository by class, read from git objects so the same ref always counts the same.

  guards/size_ledger.py --release NAME --ref REF[,REF...] [--out FILE] [--check] REPOSITORY [REPOSITORY ...]

REPOSITORY is a clone (a checkout is not needed) or NAME=FOLDER. Of the comma-separated refs the first that a repository has is counted; the ref and the
commit are written on each row. --check counts twice and fails unless both give the same bytes. Lines are newline bytes. Classes, by path:

  data        *.jsonl, *.gz, images, fonts, archives and any other binary file (files only, no lines)
  vendored    any other file under a vendor/ folder, or *.min.js, *.min.css
  documents   *.md, *.txt
  declarations, test declarations      *.yaml, *.yml, *.ini, *.properties, *.json, *.xml, *.toml, *.tsv
  main code, test code                 sources, pages, styles, scripts and build files
  other       every other text file

A file is a test file under src/test/, tests/, test/, testdata/, goldens/, fixtures/, conformance/ or corpus/, or when it is named test_*, *Test.java,
*IT.java, *.test.js or conftest.py. tests = test methods and functions declared in the test code. "tracked text" is every text file whatever its class.
The Elements and Rachana repositories are totalled on their own lines, apart from the rest. Standard library only."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

CODE = (".java", ".py", ".js", ".mjs", ".cjs", ".ts", ".rs", ".html", ".css", ".sql", ".sh", ".ps1", ".cmd")
BUILD = ("Dockerfile", "Makefile", "mvnw")   # pom.xml, package.json and the like count as declarations
DECLARATIONS = (".yaml", ".yml", ".ini", ".properties", ".json", ".xml", ".toml", ".tsv")
DOCUMENTS = (".md", ".txt")
DATA = (".jsonl", ".gz", ".zip", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".parquet", ".avro", ".arrow",
        ".jar", ".whl", ".so", ".dll", ".wasm", ".xlsx", ".pptx", ".docx")
TEST_DIRS = {"tests", "test", "testdata", "goldens", "fixtures", "conformance", "corpus"}
OWN_LINE = ("drishti-elements", "drishti-rachana")
CLASSES = ("main code", "test code", "declarations", "test declarations", "documents", "vendored", "data", "other", "tracked text", "all files")
TESTS = {".java": re.compile(rb"(?m)^\s*@(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b"),
         ".py": re.compile(rb"(?m)^\s*(?:async\s+)?def test_"),
         ".js": re.compile(rb"(?m)^\s*(?:test|it)(?:\.\w+)?\(")}
COLUMNS = ("release", "repository", "ref", "commit", "class", "files", "lines", "tests")


def is_test(path: str) -> bool:
    *folders, name = path.split("/")
    return (bool(TEST_DIRS.intersection(folders)) or name.startswith("test_") or name.endswith(("Test.java", "IT.java", ".test.js", ".test.mjs"))
            or name == "conftest.py")


def class_of(path: str, binary: bool) -> str:
    name = path.rsplit("/", 1)[-1]
    if binary or name.lower().endswith(DATA):
        return "data"
    if "/vendor/" in "/" + path or name.endswith((".min.js", ".min.css")):
        return "vendored"
    if name.endswith(DOCUMENTS):
        return "documents"
    if name.endswith(CODE) or name in BUILD:
        return "test code" if is_test(path) else "main code"
    if name.endswith(DECLARATIONS):
        return "test declarations" if is_test(path) else "declarations"
    return "other"


def git(repo: Path, *a: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *a], input=data, capture_output=True, check=True).stdout


def resolve(repo: Path, refs: list[str]) -> tuple[str, str]:
    for ref in refs:
        p = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", ref + "^{commit}"], capture_output=True, text=True)
        if p.returncode == 0:
            return ref, p.stdout.strip()
    raise ValueError(f"{repo}: none of these refs exists: {', '.join(refs)}")


def tree(repo: Path, commit: str) -> list[tuple[str, str]]:
    """(path, blob) of every regular file at the commit; links and submodules are left out."""
    out = []
    for entry in git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            mode, kind, blob = meta.split()
            if kind == b"blob" and mode != b"120000":
                out.append((path.decode("utf-8", "surrogateescape"), blob.decode()))
    return sorted(out)


def contents(repo: Path, blobs: list[str]):
    """The bytes of each blob, in the order asked."""
    for i in range(0, len(blobs), 500):
        raw = git(repo, "cat-file", "--batch", data="".join(b + "\n" for b in blobs[i:i + 500]).encode())
        at = 0
        for _ in blobs[i:i + 500]:
            end = raw.index(b"\n", at)
            size = int(raw[at:end].split()[2])
            yield raw[end + 1:end + 1 + size]
            at = end + size + 2


def count(repo: Path, commit: str) -> dict[str, list[int]]:
    """class -> [files, lines, tests]."""
    out = {c: [0, 0, 0] for c in CLASSES}
    files = tree(repo, commit)
    for (path, _), data in zip(files, contents(repo, [b for _, b in files])):
        binary = b"\0" in data[:8000]
        kind = class_of(path, binary)
        lines = 0 if kind == "data" or binary else data.count(b"\n")
        found = 0
        if kind == "test code":
            pattern = TESTS.get("." + path.rsplit(".", 1)[-1].replace("mjs", "js"))
            found = len(pattern.findall(data)) if pattern else 0
        for c in (kind, "all files", *(("tracked text",) if not binary and not path.lower().endswith(DATA) else ())):
            out[c][0] += 1
            out[c][1] += lines
            out[c][2] += found
    return out


def ledger(release: str, repos: list[tuple[str, Path]], refs: list[str]) -> str:
    rows, totals = [], {}
    for name, folder in sorted(repos):
        ref, commit = resolve(folder, refs)
        counted = count(folder, commit)
        group = f"total {name.removeprefix('drishti-')}" if name in OWN_LINE else "total platform"
        for c in CLASSES:
            rows.append((release, name, ref, commit[:10], c, *counted[c]))
            for g in (group, "total all"):
                t = totals.setdefault((g, c), [0, 0, 0])
                totals[g, c] = [a + b for a, b in zip(t, counted[c])]
    for (g, c), t in sorted(totals.items(), key=lambda x: (x[0][0] == "total all", x[0][0], CLASSES.index(x[0][1]))):
        rows.append((release, g, "-", "-", c, *t))
    return "".join("\t".join(map(str, r)) + "\n" for r in (COLUMNS, *rows))


def named(arg: str) -> tuple[str, Path]:
    name, sep, folder = arg.partition("=")
    path = Path(folder if sep else arg).resolve()
    return (name if sep else path.name), path


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="size_ledger.py", description="Count files and lines of each repository by class.")
    ap.add_argument("repository", nargs="+")
    ap.add_argument("--release", required=True)
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--check", action="store_true", help="count twice; fail unless both are the same")
    a = ap.parse_args(argv)
    try:
        repos, refs = [named(x) for x in a.repository], a.ref.split(",")
        text = ledger(a.release, repos, refs)
        if a.check and ledger(a.release, repos, refs) != text:
            print("size_ledger: the same trees gave different figures", file=sys.stderr)
            return 1
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f"size_ledger: {e}", file=sys.stderr)
        return 2
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
