# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Shared reading code of the commit-time guards (docs/plans i11-test-plan.md, section 3): file readers only, no build, no server.

A repository is read through a ``Tree``: a folder on disk (``FsTree``, the tracked files when it is a git checkout) or a git ref of a clone
(``GitTree``: ``git ls-tree`` and one ``git cat-file --batch`` process, nothing is checked out and the clone is never written). ``RepoSet``
finds the repositories by their folder name under a parent folder (or by ``--repo name=path``), at the working tree or at ``--ref``.

``parse_mini_yaml`` reads the one small YAML subset the index's own tables (``pins.yaml``, ``tools/gates.yaml``) use: maps, lists of scalars,
lists of maps, flow lists of scalars, quoted and plain scalars, comments. The tables are written to stay inside it (a test holds it to
PyYAML's reading when PyYAML is installed)."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

#: path parts no guard reads: frozen copies of customers, conformance cases, builds, vendored third-party trees
SKIP_DIRS = frozenset(("compat", "conformance", "eval", "target", "node_modules", ".git", "__pycache__", "dist"))


@dataclass(order=True)
class Finding:
    guard: str
    repo: str
    path: str
    message: str

    def line(self) -> str:
        return f"{self.guard}: {self.repo}: {self.path}: {self.message}"


def skipped(path: str) -> bool:
    return any(part in SKIP_DIRS for part in path.split("/")[:-1])


# ---------------------------------------------------------------------------------------------------------------- trees
class Tree:
    """The read interface of one repository."""
    name = ""
    label = ""

    def files(self) -> list[str]:
        raise NotImplementedError

    def read(self, path: str) -> bytes | None:
        raise NotImplementedError

    def text(self, path: str) -> str | None:
        b = self.read(path)
        return None if b is None else b.decode("utf-8", "replace")

    def exists(self, path: str) -> bool:
        return path in self._set()

    def _set(self) -> set[str]:
        if not hasattr(self, "_fileset"):
            self._fileset = set(self.files())
        return self._fileset

    def read_many(self, paths: list[str]) -> dict[str, str]:
        return {p: t for p in paths if (t := self.text(p)) is not None}


class FsTree(Tree):
    def __init__(self, root: Path, name: str = ""):
        self.root, self.name, self.label = Path(root), name or Path(root).name, str(root)
        self._list: list[str] | None = None

    def files(self) -> list[str]:
        if self._list is None:
            if (self.root / ".git").exists():
                r = subprocess.run(["git", "-C", str(self.root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                   capture_output=True, check=True)
                self._list = sorted(p for p in r.stdout.decode("utf-8", "replace").split("\0") if p and (self.root / p).is_file())
            else:
                out = []
                for d, dirs, names in os.walk(self.root):
                    dirs[:] = [x for x in dirs if x not in (".git", "node_modules", "__pycache__")]
                    out += [os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/") for n in names]
                self._list = sorted(out)
        return self._list

    def read(self, path: str) -> bytes | None:
        try:
            return (self.root / path).read_bytes()
        except OSError:
            return None


class GitTree(Tree):
    def __init__(self, repo: Path, ref: str, name: str = ""):
        self.repo, self.ref, self.name = Path(repo), ref, name or Path(repo).name
        self.label = f"{repo}@{ref}"
        self._list: list[str] | None = None
        self._proc: subprocess.Popen | None = None

    def files(self) -> list[str]:
        if self._list is None:
            r = subprocess.run(["git", "-C", str(self.repo), "ls-tree", "-r", "-z", "--name-only", self.ref], capture_output=True, check=True)
            self._list = sorted(p for p in r.stdout.decode("utf-8", "replace").split("\0") if p)
        return self._list

    def _batch(self) -> subprocess.Popen:
        if self._proc is None:
            self._proc = subprocess.Popen(["git", "-C", str(self.repo), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        return self._proc

    def read(self, path: str) -> bytes | None:
        if path not in self._set():
            return None
        p = self._batch()
        p.stdin.write(f"{self.ref}:{path}\n".encode("utf-8"))
        p.stdin.flush()
        header = p.stdout.readline().split()
        if len(header) < 3 or header[1] != b"blob":
            return None
        size = int(header[2])
        data = p.stdout.read(size)
        p.stdout.read(1)
        return data

    def close(self) -> None:
        if self._proc is not None:
            self._proc.stdin.close()
            self._proc.wait()
            self._proc = None


#: platform.yaml's repository folders the guards know (key = the name pins.yaml uses)
FOLDERS = ("drishti", "drishti-tools", "drishti-rachana", "drishti-lake", "drishti-elements", "drishti-engine", "drishti-api",
           "drishti-engines", "drishti-risk", "drishti-ai", "drishti-banking", "drishti-genomics", "drishti-genui-sample",
           "drishti-rupaka", "drishti-modules", "drishti-platform")


class RepoSet:
    """The repositories a guard compares. ``parent``: the folder holding one folder per repository name; ``paths``: name -> folder overrides;
    ``ref``: read each repository at this ref (``origin/i10/develop``; a repository without it is read at ``fallback``, default origin/main)."""

    def __init__(self, parent: Path | None = None, paths: dict[str, str] | None = None, ref: str | None = None, fallback: str = "origin/main"):
        self.parent = Path(parent) if parent else None
        self.paths = {k: Path(v) for k, v in (paths or {}).items()}
        self.ref, self.fallback = ref, fallback
        self._trees: dict[str, Tree | None] = {}

    def folder(self, name: str) -> Path | None:
        if name in self.paths:
            return self.paths[name]
        if self.parent and (self.parent / name).is_dir():
            return self.parent / name
        return None

    def get(self, name: str) -> Tree | None:
        if name not in self._trees:
            folder = self.folder(name)
            tree: Tree | None = None
            if folder is not None:
                if self.ref:
                    for ref in (self.ref, self.fallback):
                        if subprocess.run(["git", "-C", str(folder), "rev-parse", "--verify", "-q", ref + "^{commit}"], capture_output=True).returncode == 0:
                            tree = GitTree(folder, ref, name)
                            break
                else:
                    tree = FsTree(folder, name)
            self._trees[name] = tree
        return self._trees[name]

    def present(self, names: list[str] | None = None) -> dict[str, Tree]:
        return {n: t for n in (names or list(dict.fromkeys([*FOLDERS, *self.paths]))) if (t := self.get(n)) is not None}

    def close(self) -> None:
        for t in self._trees.values():
            if isinstance(t, GitTree):
                t.close()


def add_repo_args(ap) -> None:
    ap.add_argument("--parent", help="the folder holding one clone per repository (default: the parent of this repository's folder)")
    ap.add_argument("--repo", action="append", default=[], metavar="NAME=PATH", help="a repository's folder, when it is not <parent>/<name>")
    ap.add_argument("--ref", help="read every repository at this ref of its clone (git only: nothing is checked out), e.g. origin/i10/develop")
    ap.add_argument("--fallback-ref", default="origin/main", help="--ref's fallback for a repository that has no such ref (default origin/main)")
    ap.add_argument("--json", action="store_true", help="print the findings as JSON")


def repo_set(args, here: Path | None = None) -> RepoSet:
    paths = dict(x.split("=", 1) for x in args.repo)
    parent = Path(args.parent) if args.parent else (here.parent if here else None)
    return RepoSet(parent, paths, args.ref, args.fallback_ref)


def report(guard: str, findings: list[Finding], args, notes: list[str] | None = None) -> int:
    findings = sorted(findings)
    if args.json:
        print(json.dumps({"guard": guard, "findings": [f.__dict__ for f in findings], "notes": notes or []}, indent=1))
    else:
        for n in notes or []:
            print(f"{guard}: note: {n}")
        for f in findings:
            print(f.line())
        print(f"{guard}: {'FAIL, ' + str(len(findings)) + ' finding(s)' if findings else 'ok'}")
    return 1 if findings else 0


# ---------------------------------------------------------------------------------------------------------------- tables
def _scalar(text: str):
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] == '"':
        return re.sub(r'\\(.)', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), t[1:-1])
    if len(t) >= 2 and t[0] == t[-1] == "'":
        return t[1:-1].replace("''", "'")
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        return [_scalar(x) for x in _split_flow(inner)] if inner else []
    if t in ("true", "True"):
        return True
    if t in ("false", "False"):
        return False
    if t in ("null", "~", ""):
        return None
    return t


def _split_flow(inner: str) -> list[str]:
    parts, cur, quote = [], "", ""
    for ch in inner:
        if quote:
            cur += ch
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
            cur += ch
        elif ch == ",":
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    return parts


def _strip_comment(line: str) -> str:
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def parse_mini_yaml(text: str):
    rows = []
    for raw in text.splitlines():
        s = _strip_comment(raw).rstrip()
        if s.strip():
            rows.append((len(s) - len(s.lstrip(" ")), s.strip()))
    value, pos = _block(rows, 0, rows[0][0] if rows else 0)
    if pos != len(rows):
        raise ValueError(f"unreadable line: {rows[pos][1]!r}")
    return value


def _kv(s: str):
    m = re.match(r"^([A-Za-z0-9_.\-/*]+|\"[^\"]*\"|'[^']*')\s*:(?:\s+(.*))?$", s)
    return (_scalar(m.group(1)), m.group(2)) if m else None


def _block(rows, i, indent):
    if rows[i][1].startswith("- ") or rows[i][1] == "-":
        out = []
        while i < len(rows) and rows[i][0] == indent and (rows[i][1].startswith("- ") or rows[i][1] == "-"):
            body = rows[i][1][1:].strip()
            if not body:
                item, i = _block(rows, i + 1, rows[i + 1][0])
            elif _kv(body) is not None and not body.startswith("["):
                # a map whose first key sits on the dash line: re-read it with the dash replaced by two spaces
                sub = [(indent + 2, body)]
                j = i + 1
                while j < len(rows) and rows[j][0] > indent:
                    sub.append(rows[j])
                    j += 1
                item, _ = _block(sub, 0, indent + 2)
                i = j
            else:
                item, i = _scalar(body), i + 1
            out.append(item)
        return out, i
    out = {}
    while i < len(rows) and rows[i][0] == indent:
        kv = _kv(rows[i][1])
        if kv is None:
            raise ValueError(f"not a key: {rows[i][1]!r}")
        key, rest = kv
        i += 1
        if rest is None or rest == "":
            if i < len(rows) and (rows[i][0] > indent or (rows[i][0] == indent and rows[i][1].startswith("-"))):
                out[key], i = _block(rows, i, rows[i][0])
            else:
                out[key] = None
        else:
            out[key] = _scalar(rest)
    return out, i


def load_table(path: Path):
    return parse_mini_yaml(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------------------------------- hashes
def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_hash(tree: Tree, root: str) -> tuple[str, int]:
    """The hash of a folder of a tree: sha256 over the sorted lines ``<path relative to root> <sha256 of the file>``; and the file count."""
    prefix = root.rstrip("/") + "/"
    lines = []
    for p in tree.files():
        if p.startswith(prefix):
            b = tree.read(p)
            lines.append(f"{p[len(prefix):]} {sha256(b or b'')}")
    return sha256("\n".join(sorted(lines)).encode("utf-8")), len(lines)


def level_tuple(level: str) -> tuple[int, int]:
    """'1' is 1.0; '1.4' is (1, 4)."""
    a, _, b = str(level).strip().partition(".")
    return int(a), int(b or 0)


def glob_files(tree: Tree, pattern: str) -> list[str]:
    """Files matching a path pattern where ``*`` also crosses ``/`` is NOT wanted: ``*`` = one segment, ``**`` = any depth."""
    rx = re.compile("^" + re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]") + "$")
    return [p for p in tree.files() if rx.match(p)]
