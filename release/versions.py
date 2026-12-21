# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The version a repository carries at a commit, read from git, and its release notes section (the checks of the former ver.py, one place)."""
from __future__ import annotations

import json
import re
import subprocess

from .settings import ReleaseError


def show(clone, sha: str, path: str) -> str:
    r = subprocess.run(["git", "-C", str(clone), "show", f"{sha}:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def _pom(text: str) -> str:
    m = re.search(r"<version>([^<]+)</version>", re.sub(r"<parent>.*?</parent>", "", text, flags=re.S))
    return m.group(1) if m else ""


def _manifest(text: str) -> str:
    m = re.search(r"(?m)^version: (\S+)", text)
    return m.group(1) if m else ""


def carried_version(clone, sha: str, d: str) -> str:
    """The version the repository itself carries at sha (pom, manifest, train file or changelog, by repository)."""
    if d == "drishti":
        return (re.search(r"-Drevision=(\S+)", show(clone, sha, ".mvn/maven.config")) or ["", ""])[1]
    if d == "drishti-elements":
        return json.loads(show(clone, sha, "elements/drishti_train.json") or "{}").get("elements", "")
    if d == "drishti-banking":
        return _manifest(show(clone, sha, "modules/banking/module.yaml"))
    if d == "drishti-rupaka":
        return _manifest(show(clone, sha, "modules/rupaka/module.yaml"))
    if d == "drishti-genomics":
        return _pom(show(clone, sha, "pom.xml"))
    if d == "drishti-genui-sample":
        return (re.search(r"(?m)^## ([0-9][0-9.]*)", show(clone, sha, "CHANGELOG.md")) or ["", ""])[1]
    return _pom(show(clone, sha, "java/pom.xml"))


def _section(text: str, level: str, pat: str) -> str:
    ls = text.splitlines()
    i = next((n for n, l in enumerate(ls) if l.startswith(level) and re.search(pat, l)), None)
    if i is None:
        return ""
    j = next((n for n in range(i + 1, len(ls)) if ls[n].startswith(level)), len(ls))
    return "\n".join(ls[i:j]).strip() + "\n"


def check_version(clone, sha: str, d: str, tag: str, listed: str = "-") -> tuple[str, str]:
    """(version, notes body) or ReleaseError: the tag of platform.yaml matches the carried version, the commit list agrees, the version is
    not a development one, and RELEASE_NOTES.md or CHANGELOG.md has a section for it without TODO."""
    ver = carried_version(clone, sha, d)
    want = tag[1:].replace(".i_", ".i") if d == "drishti" else tag[1:]
    if ver != want and not (d == "drishti" and want.startswith(ver + ".")):
        raise ReleaseError(f"{d}: the tag {tag} of platform.yaml does not match the version the repository carries at {sha[:10]}: {ver or 'none found'}")
    if listed not in ("-", ver):
        raise ReleaseError(f"{d}: the commit list says {listed}, the repository {ver}")
    if "SNAPSHOT" in ver or "-dev" in ver:
        raise ReleaseError(f"{d}: {ver} is a development version")
    name = re.escape(want)
    body = (_section(show(clone, sha, "RELEASE_NOTES.md"), "# ", rf"(?<![0-9.]){name}(?![0-9.]): release notes")
            or _section(show(clone, sha, "CHANGELOG.md"), "## ", rf"^## v?{name}(?![0-9.]*[0-9])"))
    if not body:
        raise ReleaseError(f"{d}: neither RELEASE_NOTES.md nor CHANGELOG.md has a section for {ver} at {sha[:10]}")
    if re.search(r"\b(TODO|TBD|FIXME)\b", body):
        raise ReleaseError(f"{d}: the notes of {ver} hold a TODO")
    return ver, body
