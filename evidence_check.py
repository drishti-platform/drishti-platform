#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Refuses evidence folders and release zips that hold a process environment or a secret. Prints the file and the kind of finding, never a value.

    evidence_check.py PATH...            each PATH: a folder (read whole), a .zip (its members; a zip inside a zip too) or a file. Exit 1 on any finding.

Findings: data of a lookup cache table (never redistributed); a file named *.cmd.json (the launch record of a test server) or an environment file (.env, secrets.env, environ); a JSON or text file that holds a whole process
environment (four or more of PATH, HOME, USER, SHELL, PWD, LANG, LOGNAME and XDG_RUNTIME_DIR as names with a value); a token or key by its own form (a Claude, GitHub or AWS key, a private key).
make_bundle.py and bundle_everything.py call refuse() on every member they write. Standard library only."""
from __future__ import annotations

import io
import re
import sys
import zipfile
from pathlib import Path

NAME = re.compile(r"(^|/)([^/]*\.cmd\.json|\.env|secrets\.env|environ)$")
ENV = re.compile(rb"""(?:^|[{,\s\0"'])(PATH|HOME|USER|SHELL|PWD|LANG|LOGNAME|XDG_RUNTIME_DIR)["']?\s*[=:]\s*["']?[^\s"',}]""")
SECRETS = (("a Claude key or token", re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}")), ("a GitHub token", re.compile(rb"\b(?:gh[opsur]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,})")),
           ("an AWS access key", re.compile(rb"\b(?:AKIA|ASIA)(?![A-Z0-9]*EXAMPLE)[A-Z0-9]{16}\b")),
           ("a private key", re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----\s+[A-Za-z0-9+/=]{40,}")),
           ("a session token variable", re.compile(rb"CLAUDE_CODE[A-Z_]*TOKEN[\"']?\s*[=:]\s*[\"']?[A-Za-z0-9_.-]{20,}")))
#: data of the live lookup's cache tables (newslake news.lookup-news, news.lookup-quote): what a person looked up, never redistributed (the sources' terms)
NEVER = re.compile(r"(^|/)lookup-(news|quote)(/.*\.(jsonl|json|gz|parquet|csv|zip)|[^/]*\.(jsonl|gz|parquet|csv|zip))$", re.I)
BINARY = re.compile(r"\.(jar|whl|parquet|gz|tgz|pdf|pptx|png|jpe?g|svg|woff2?|so|dll|dylib|class|dmod|duckdb|db)$", re.I)
TEXT_ENV_MAX = 2 * 2**20          # an environment is small; a larger file is searched for secrets only


def finding(name: str, data: bytes) -> str | None:
    """What is wrong with one file, or None."""
    if NAME.search(name):
        return "a launch record or environment file by its name"
    if NEVER.search(name):
        return "data of a lookup cache table, never redistributed"
    if BINARY.search(name):
        return None
    for what, pat in SECRETS:
        if pat.search(data):
            return what
    if len(data) <= TEXT_ENV_MAX and not re.search(r"\.(py|sh|java|js|mjs|ts|md|html|css|ps1|bat|cmd)$", name, re.I) and len(set(ENV.findall(data))) >= 4:
        return "a whole process environment"
    return None


def refuse(members: dict[str, bytes] | list[tuple[str, bytes]]) -> list[str]:
    items = members.items() if isinstance(members, dict) else members
    return [f"{n}: {f}" for n, d in items if (f := finding(n, d))]


def in_zip(label: str, data) -> list[str]:
    out = []
    with zipfile.ZipFile(data) as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            body = z.read(i)
            out += in_zip(f"{label}!{i.filename}", io.BytesIO(body)) if i.filename.endswith(".zip") else [f"{label}!{x}" for x in refuse([(i.filename, body)])]
    return out


def check(path: Path) -> list[str]:
    if path.is_dir():
        return [x for p in sorted(path.rglob("*")) if p.is_file() and not p.is_symlink() for x in check_file(p)]
    return check_file(path)


def check_file(p: Path) -> list[str]:
    if p.suffix == ".zip":
        return in_zip(str(p), p)
    f = finding(p.as_posix(), b"" if BINARY.search(p.name) else p.read_bytes())
    return [f"{p}: {f}"] if f else []


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 3
    bad = []
    for a in argv:
        p = Path(a)
        if not p.exists():
            bad.append(f"{p}: does not exist")
            continue
        bad += check(p)
    for b in bad:
        print("evidence: " + b)
    print(f"evidence: {'REFUSED: ' + str(len(bad)) + ' finding(s)' if bad else 'clean: ' + ', '.join(argv)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
