#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""What a built bundle holds, judged against bundle-contents.tsv.

    drill/guards/bundle_contents.py <bundle.zip | folder> [...] [--table <tsv>] [--prefix <folder/>] [--strict] [--list N]

Reports (a) data files and vendored files with no row, (b) internal-only files present, (c) vendored libraries missing a licence notice.
Report-only: exit 0. With --strict: exit 1 when any of the three is not empty. Exit 2 when the table or the bundle cannot be read.
Only names are read (and, for a third-party wheel, its entry list and METADATA); no file's content is printed.
A folder is read with paths relative to it; give --prefix (such as drishti/) when the folder is one repository and not the parent of several.
Archives inside the bundle (other than wheels) are not opened: the row that names the archive answers for what is in it.

A glob: `**/` any folders or none, `**` anything, `*` and `?` within one name, `{a,b}` either. A file may match several rows; it is internal-only
when any of them says yes. A vendor row's glob ends in `/**` and its notice column names the files each copy of the library must hold, relative to
the library's folder (`;` between them; `*` allowed); `@wheel` asks for a licence inside the wheel; `-` asks for none.
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from functools import lru_cache
from pathlib import Path

TABLE = Path(__file__).with_name("bundle-contents.tsv")
COLUMNS = ("glob", "kind", "licence", "source", "internal_only", "notice")
KINDS = ("data", "asset", "vendor")

# which files need a row: by extension anywhere; by a folder name for the extensions that are also source text; everything under a vendor folder
ALWAYS = re.compile(r"\.(jsonl|gz|tgz|tar|zip|parquet|avro|orc|csv|tsv|xlsx|arrow|arrows|bin|dat|db|sqlite|pkl|npy|onnx|jar|whl|wasm|so|dll|dylib|"
                    r"pdf|pptx|jpe?g|png|gif|webp|svg|ico|woff2?|ttf|otf)$|\.min\.(js|css)$", re.I)
IN_DATA = re.compile(r"\.(json|geojson|txt|xml)$", re.I)
DATA_DIRS = {"data", "testdata", "samples", "dataset", "fixtures"}
VENDOR_DIRS = {"vendor", "third-party", "third_party"}
SKIP_DIRS = {".git", "node_modules", "target", "__pycache__", ".venv"}          # only when a folder is read: never what a checkout ships


class TableError(Exception):
    pass


def needs_row(path: str) -> bool:
    folders = set(path.split("/")[:-1])
    return bool(ALWAYS.search(path) or folders & VENDOR_DIRS or (folders & DATA_DIRS and IN_DATA.search(path)))


@lru_cache(maxsize=None)
def pattern(glob: str) -> re.Pattern:
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*?/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*?")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "{" and "}" in glob[i:]:
            end = glob.index("}", i)
            out.append("(?:" + "|".join(re.escape(a) for a in glob[i + 1:end].split(",")) + ")")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out))


def read_table(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if len(cells) != len(COLUMNS) or not all(c.strip() for c in cells):
            raise TableError(f"{path.name} line {n}: {len(COLUMNS)} tab-separated cells expected, none empty")
        row = dict(zip(COLUMNS, (c.strip() for c in cells)))
        if row["kind"] not in KINDS or row["internal_only"] not in ("yes", "no"):
            raise TableError(f"{path.name} line {n}: kind is one of {', '.join(KINDS)}, internal_only is yes or no")
        if row["kind"] == "vendor" and row["notice"] not in ("-", "@wheel") and not row["glob"].endswith("/**"):
            raise TableError(f"{path.name} line {n}: a vendor row with notice files has a glob ending in /**")
        rows.append(row)
    if not rows:
        raise TableError(f"{path.name}: no rows")
    return rows


def contents(source: Path, prefix: str) -> tuple[list[str], "callable"]:
    """(the file paths of the bundle, a reader of one file's bytes)."""
    if source.is_dir():
        found = {}
        for f in source.rglob("*"):
            rel = f.relative_to(source)
            if f.is_file() and not set(rel.parts[:-1]) & SKIP_DIRS:
                found[prefix + rel.as_posix()] = f
        return sorted(found), lambda p: found[p].read_bytes()
    z = zipfile.ZipFile(source)
    found = {prefix + n: n for n in z.namelist() if not n.endswith("/")}
    return sorted(found), lambda p: z.read(found[p])


def wheel_has_licence(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as w:
            names = w.namelist()
            if any(".dist-info/" in n and re.search(r"(licen[cs]e|copying|notice)", n.split(".dist-info/", 1)[1], re.I) for n in names):
                return True
            meta = next((n for n in names if n.endswith(".dist-info/METADATA")), None)
            head = w.read(meta).decode("utf-8", "replace").split("\n\n", 1)[0] if meta else ""
            return bool(re.search(r"^(License|License-Expression|Classifier: License ::)", head, re.M))
    except zipfile.BadZipFile:
        return False


def judge(paths: list[str], read, rows: list[dict]) -> dict:
    """{'unlisted': [path], 'internal': [(path, glob)], 'unnoticed': [(library folder or wheel, what is missing)]}"""
    unlisted, internal, unnoticed = [], [], {}
    everything = set(paths)
    checked: set[tuple[str, str]] = set()
    for path in paths:
        hits = [r for r in rows if pattern(r["glob"]).fullmatch(path)]
        hidden = next((r for r in hits if r["internal_only"] == "yes"), None)
        if hidden:
            internal.append((path, hidden["glob"]))
        if not hits:
            if needs_row(path):
                unlisted.append(path)
            continue
        for r in hits:
            if r["kind"] != "vendor" or r["notice"] == "-":
                continue
            if r["notice"] == "@wheel":
                if not wheel_has_licence(read(path)):
                    unnoticed[path] = "a licence inside the wheel"
                continue
            root = re.match(pattern(r["glob"][:-3]).pattern + "(?=/)", path).group(0)
            if (root, r["notice"]) in checked:
                continue
            checked.add((root, r["notice"]))
            missing = [w for w in r["notice"].split(";")
                       if not ({f"{root}/{w}"} & everything or any(pattern(w).fullmatch(p[len(root) + 1:]) for p in everything if p.startswith(root + "/")))]
            if missing:
                unnoticed[root] = ", ".join(missing)
    return {"unlisted": unlisted, "internal": internal, "unnoticed": sorted(unnoticed.items())}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("bundle", type=Path, nargs="+")
    p.add_argument("--table", type=Path, default=TABLE)
    p.add_argument("--prefix", default="", help="put in front of every path of the bundle, such as drishti/")
    p.add_argument("--strict", action="store_true", help="exit 1 when anything is reported")
    p.add_argument("--list", type=int, default=50, metavar="N", help="the most lines printed of each kind (0: all)")
    a = p.parse_args(argv)
    red = False
    try:
        rows = read_table(a.table)
        for source in a.bundle:
            if not source.exists():
                raise TableError(f"{source} not found")
            paths, read = contents(source, a.prefix)
            if not paths:
                raise TableError(f"{source}: no files")
            found = judge(paths, read, rows)
            print(f"{source.name}: {len(paths)} files; {len(found['unlisted'])} with no row, {len(found['internal'])} internal-only, "
                  f"{len(found['unnoticed'])} vendored libraries without a licence notice")
            for title, lines in (("no row", found["unlisted"]),
                                 ("internal-only", [path for path, _ in found["internal"]]),
                                 ("no licence notice", [f"{root}: {what}" for root, what in found["unnoticed"]])):
                for line in lines[:a.list or None]:
                    print(f"  {title}: {line}")
                if a.list and len(lines) > a.list:
                    print(f"  {title}: and {len(lines) - a.list} more (--list 0)")
            red = red or any(found.values())
    except (TableError, OSError, zipfile.BadZipFile) as e:
        print(f"bundle contents: {e}", file=sys.stderr)
        return 2
    return 1 if a.strict and red else 0


if __name__ == "__main__":
    raise SystemExit(main())
