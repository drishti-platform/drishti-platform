# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Publishes the organisation page (the .github repository's profile/README.md) for one release: DRY RUN BY DEFAULT (writes the page in its own clone,
prints the change; commits and pushes nothing).

python publish_profile.py --release s15 --work <folder> [--execute]

  1 the clone: <work>/dot-github (cloned the first time; fetched after). A commit of an earlier run that did not reach GitHub is kept and pushed (the step
    goes on); anything else not on GitHub stops it. Otherwise the clone is set to GitHub's main.
  2 the page: make_compatibility.write_profile: the current-release section and the Recent releases table between their markers (a page without them gets
    them around its own two sections); the rest of the page is the page's own and stays as it is.
  3 with --execute: one commit as ajsinha ("Organisation page: <release> is the current release") and a fast-forward push of main, retried with back-off;
    never forced. A page that already names the release is left as it is.
  4 the live page (GitHub's copy, read back through `gh api`, looked at again while GitHub's copy lags) must name the release as the current one: exit 1 if not.
The release must be platform.yaml's newest released row. Tests give a stand-in origin and a stand-in reader: the real repository is refused under pytest.
Standard library plus git and the `gh` command (GET)."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import make_compatibility as mc
import platform_lib as pl

ORG = "drishti-platform"
PAGE = "profile/README.md"
SUBJECT = "Organisation page: {release} is the current release"
DELAYS = (10, 30, 90)        # seconds between the attempts of the push and between the looks at the live page
G = ["git", "-c", "user.name=ajsinha", "-c", "user.email=ajsinha@gmail.com"]
CURRENT = re.compile(r"(?m)^### Current release: (\S+)")
ROADMAP_CURRENT = re.compile(r"(?m)^\*\*Current release: \[?([^\]*\s]+)")


def real_url(cfg: dict) -> str:
    return f"{cfg['url_base']}/.github.git"


def gh_get(path: str):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def content_of(answer) -> str | None:
    """The text of a `repos/<o>/<r>/contents/<path>` answer (base64)."""
    if not isinstance(answer, dict) or "content" not in answer:
        return None
    return base64.b64decode(answer["content"]).decode("utf-8", errors="replace")


def live_profile_release(get=gh_get) -> str | None:
    """The release the live organisation page names as current (GitHub's copy), or None when it cannot be read or names none."""
    text = content_of(get(f"repos/{ORG}/.github/contents/{PAGE}"))
    m = CURRENT.search(text or "")
    return m.group(1) if m else None


def live_roadmap_release(get=gh_get) -> str | None:
    """The release the index's ROADMAP.md on main names as current."""
    text = content_of(get(f"repos/{ORG}/drishti-platform/contents/ROADMAP.md?ref=main"))
    m = ROADMAP_CURRENT.search(text or "")
    return m.group(1) if m else None


def live_readme_release(get=gh_get) -> str | None:
    """The release the index's README.md on main names as current."""
    text = content_of(get(f"repos/{ORG}/drishti-platform/contents/README.md?ref=main"))
    m = ROADMAP_CURRENT.search(text or "")
    return m.group(1) if m else None


def git(clone: Path, *a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(clone), *a], capture_output=True, text=True)


def publish(cfg: dict, release: str, work: Path, url: str | None = None, execute: bool = False, get=gh_get, sleep=time.sleep,
            delays=DELAYS, say=print) -> int:
    url = url or real_url(cfg)
    if url == real_url(cfg) and "PYTEST_CURRENT_TEST" in os.environ:
        raise pl.PlatformError("publish_profile: the real organisation repository is never used by a test (give a stand-in origin)")
    newest = mc.released(cfg)[0]
    if release != newest:
        raise pl.PlatformError(f"the organisation page names the newest released row; platform.yaml's is {newest}, not {release}")
    clone, subject = work / "dot-github", SUBJECT.format(release=release)
    work.mkdir(parents=True, exist_ok=True)
    if not (clone / ".git").is_dir():
        r = subprocess.run(["git", "clone", "-q", url, str(clone)], capture_output=True, text=True)
        if r.returncode:
            raise pl.PlatformError(f"cannot clone {url}: {r.stderr.strip()[:200]}")
    elif git(clone, "remote", "get-url", "origin").stdout.strip() != url:
        raise pl.PlatformError(f"{clone} is a clone of {git(clone, 'remote', 'get-url', 'origin').stdout.strip()}, not of {url}: give another --work")
    if git(clone, "fetch", "-q", "origin").returncode:
        raise pl.PlatformError(f"cannot fetch {url}")
    ahead = git(clone, "log", "--format=%s", "origin/main..HEAD").stdout.split("\n") if git(clone, "rev-parse", "-q", "--verify", "HEAD").returncode == 0 else []
    ahead = [x for x in ahead if x]
    if ahead and set(ahead) != {subject}:
        raise pl.PlatformError(f"{clone} holds commits that are not on GitHub and not this step's: {ahead[:3]}: look at them, then give another --work")
    if not ahead:
        git(clone, "checkout", "-q", "-f", "-B", "main", "origin/main")
    page = clone / PAGE
    if not page.is_file():
        raise pl.PlatformError(f"{url} has no {PAGE}")
    old = page.read_text(encoding="utf-8")
    new = mc.write_profile(cfg, old)
    if new != old:
        page.write_text(new, encoding="utf-8", newline="\n")
        say(f"  organisation page: written for {release} ({len(old.splitlines())} -> {len(new.splitlines())} lines)")
    else:
        say(f"  organisation page: already written for {release}" + (" (its commit is not on GitHub yet)" if ahead else ""))
    if not execute:
        say(git(clone, "diff", "--stat").stdout.strip() or "  no change")
        say("dry run: nothing committed or pushed (add --execute)")
        return 0
    if new != old:
        git(clone, "add", PAGE)
        c = subprocess.run([*G, "-C", str(clone), "commit", "-q", "-m", subject], capture_output=True, text=True)
        if c.returncode:
            raise pl.PlatformError(f"commit failed: {(c.stdout + c.stderr).strip()[:200]}")
    if git(clone, "rev-list", "--count", "origin/main..HEAD").stdout.strip() != "0":
        pushed = False
        for i in range(len(delays) + 1):
            if git(clone, "push", "-q", "origin", "HEAD:refs/heads/main").returncode == 0:
                pushed = True
                break
            git(clone, "fetch", "-q", "origin")
            if git(clone, "merge-base", "--is-ancestor", "HEAD", "origin/main").returncode == 0:        # the push landed, its answer was lost
                pushed = True
                break
            if i < len(delays):
                say(f"  push attempt {i + 1} failed, again in {delays[i]} s")
                sleep(delays[i])
        if not pushed:
            say(f"FAILED the organisation page: the push of main failed after {len(delays) + 1} attempts (rerun the same command: it goes on)")
            return 1
        say(f"  organisation page: pushed ({git(clone, 'rev-parse', '--short', 'HEAD').stdout.strip()})")
    for i in range(len(delays) + 1):
        live = live_profile_release(get)
        if live == release:
            say(f"  organisation page: the live page names {release} as the current release")
            return 0
        if i < len(delays):
            sleep(delays[i])
    say(f"FAILED the organisation page: the live page names {live or 'no release'} as the current release, not {release}")
    return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", required=True)
    p.add_argument("--work", type=Path, required=True, help="the folder of the step's own clone of .github (kept between runs: a rerun goes on)")
    p.add_argument("--execute", action="store_true", help="commit and push (never by default)")
    a = p.parse_args(argv)
    try:
        cfg = pl.load()
        return publish(cfg, pl.resolve_release(cfg, a.release), a.work, execute=a.execute)
    except pl.PlatformError as e:
        return pl.fail(e)


if __name__ == "__main__":
    sys.exit(main())
