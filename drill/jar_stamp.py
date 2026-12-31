# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Which commit a server jar was built from: the file that the framework's own build (drishti.py build all, build jar) writes beside it, <jar>.build.json, judged against the jar and a commit."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

JAR = "drishti-server-exec.jar"


def stamp_of(jar: Path) -> Path:
    return jar.with_name(jar.name + ".build.json")


def sha256(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def only_changelogs_since(repo: Path, built: str, commit: str) -> bool:
    """commit comes after built and differs from it in CHANGELOG.md files alone (what cut.py redate writes): the jar's code is the commit's."""
    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    if git("merge-base", "--is-ancestor", built, commit).returncode != 0:
        return False
    changed = git("diff", "--name-only", "--no-renames", built, commit)
    return changed.returncode == 0 and all(Path(f).name == "CHANGELOG.md" for f in changed.stdout.splitlines())


def judge(jar: Path, commit: str, repo: Path | None = None) -> str:
    """"" when the jar is proved to be built from this commit, else what is wrong. With the checkout (repo), a jar built from an earlier commit that differs
    only in CHANGELOG.md files passes too (the documents gate after redate); without it the commit must be the same."""
    at = stamp_of(jar)
    if not jar.is_file():
        return f"no server jar {jar}"
    try:
        d = json.loads(at.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return f"{at} does not say what the jar was built from ({type(e).__name__}): build it with tools/drishti.py build jar"
    if d.get("commit") != commit and not (repo and only_changelogs_since(repo, str(d.get("commit")), commit)):
        return f"{jar} was built from {str(d.get('commit'))[:12]}, the clone is at {commit[:12]}"
    if d.get("clean") is not True:
        return f"{jar} was built from a tree with changes on {commit[:12]}: {', '.join(map(str, (d.get('changedFiles') or [])[:5]))}"
    if d.get("sha256") != sha256(jar):
        return f"{jar} is not the jar that {at.name} describes"
    return ""
