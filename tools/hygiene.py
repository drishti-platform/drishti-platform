#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Public hygiene of a branch before it is merged or pushed (git and the standard library only; nothing is changed).

    python3 tools/hygiene.py --repo <checkout> [--base <ref>] [--head <ref>] [--release s16] [--allow <text>]

Read: every commit message of base..head, and every line and file name that base...head adds. Base defaults to origin/<release>/develop, else
origin/develop. Found: plan codes and plan row ids, names of AI models and assistants, paths of one machine, attribution lines. The word lists are
the ones the release checks already use (release/docs_gate.py and tests/test_public_names.py), not a second copy.
A model identifier and an assistant's settings folder are allowed in code (provider code names them on purpose), never in a commit message.
A merge commit's own subject may name its branches. --allow leaves out added lines that hold the text. Exit 0 clean, 1 findings, 2 cannot run."""
from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

INDEX = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(INDEX))
from release import docs_gate  # noqa: E402


def _names() -> re.Pattern:
    spec = importlib.util.spec_from_file_location("public_names", INDEX / "tests" / "test_public_names.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.NAMES


NAMES = _names()
ROW_ID = re.compile(r"(?<![\w-])[KEMW]-\d\d(?![\w-])")
ATTRIBUTION = re.compile(r"(?i)\bco-authored[-]by:|^\W*generated (?:with|by) \[|\b[a-z]+-session: *https?://")
#: what code may say and a commit message may not: a model identifier (name-family-version) and the assistant's settings folder
IDENTIFIER = re.compile(rf"(?i)(?:{NAMES.pattern})(?:-[a-z]+)?-\d[\w.-]*|\.(?:{NAMES.pattern})/")
MERGE_SUBJECT = re.compile(r"^Merge (?:remote-tracking )?(?:branch |tag )?\S+.*")


def git(repo: Path, *a: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *a], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise ValueError(f"git {' '.join(a[:2])}: {r.stderr.strip()}")
    return r.stdout


def faults(text: str, plan: bool = True) -> list[str]:
    """What one line holds that a public repository must not."""
    found = []
    if plan:
        found += [f"plan code {m.group(0)}" for m in (docs_gate.PLAN.search(text), ROW_ID.search(text)) if m]
    if m := NAMES.search(text):
        found.append(f"AI name {m.group(0)}")
    if m := docs_gate.personal().search(text):
        found.append(f"personal path {m.group(0)}")
    if ATTRIBUTION.search(text):
        found.append("attribution line")
    return found


def messages(repo: Path, base: str, head: str) -> list[tuple[str, str]]:
    out = []
    for record in git(repo, "log", "--format=%x01%h%x00%P%x00%B", f"{base}..{head}").split("\x01")[1:]:
        sha, parents, body = record.split("\0", 2)
        for n, line in enumerate(body.strip().splitlines(), 1):
            merge = n == 1 and " " in parents and MERGE_SUBJECT.match(line) is not None
            out += [(f"commit {sha} line {n}", what) for what in faults(line, plan=not merge)]
    return out


def added(repo: Path, base: str, head: str, allow: list[str]) -> list[tuple[str, str]]:
    out = []
    for name in git(repo, "diff", "--name-only", "--diff-filter=AR", f"{base}...{head}").splitlines():
        out += [(name, f"file name: {what}") for what in faults(IDENTIFIER.sub("", name))]
    path, number = None, 0
    for line in git(repo, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", f"{base}...{head}").splitlines():
        if line.startswith("diff --git "):
            path = None
        elif path is None and line.startswith("+++ "):
            path = line[6:].rstrip("\t")
        elif line.startswith("@@"):
            number = int(re.search(r"\+(\d+)", line).group(1))
        elif path is not None and line.startswith("+"):
            text = line[1:]
            if not any(a in text for a in allow):
                out += [(f"{path}:{number}", what) for what in faults(IDENTIFIER.sub("", text))]
            number += 1
    return out


def check(repo: Path, base: str, head: str = "HEAD", allow: list[str] | None = None) -> list[tuple[str, str]]:
    return messages(repo, base, head) + added(repo, base, head, allow or [])


def default_base(repo: Path, release: str | None) -> str:
    for ref in ([f"origin/{release}/develop"] if release else []) + ["origin/develop"]:
        if subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", ref], capture_output=True).returncode == 0:
            return ref
    raise ValueError("no origin/develop: name the base with --base")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", type=Path, default=Path("."), help="the checkout to read")
    ap.add_argument("--base", help="what the branch is judged against")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--release", help="base becomes origin/<release>/develop")
    ap.add_argument("--allow", action="append", default=[], help="leave out added lines that hold this text (repeatable)")
    a = ap.parse_args(argv)
    try:
        found = check(a.repo, a.base or default_base(a.repo, a.release), a.head, a.allow)
    except (OSError, ValueError) as e:
        print(f"hygiene: {e}", file=sys.stderr)
        return 2
    for where, what in found:
        print(f"{where}: {what}")
    print(f"hygiene: {len(found)} finding(s)" if found else "hygiene: clean")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
