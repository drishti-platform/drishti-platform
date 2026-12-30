#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The pre-push hook that shifts the gate left, and the removal of a finished lane's Maven repository.

    hooks.py install --parent DIR --bench DIR [--python EXE]     pre-push in every repository under DIR (a hook that is not ours is left alone, rc 1). Run it from a
                                                                 LASTING develop checkout of the index: the hook holds this file's path
    hooks.py pre-push --siblings DIR                             (the hook) a push to develop or */develop runs gate0 --tree on the pushed commit, its range judged whole
    hooks.py lane-done --m2 DIR --parent DIR [--branch REF] [--into REF] [--dry]     the lead's step at lane close: delete <lane>-m2 once every branch of that lane, in every
                                                                 repository under DIR, is in INTO (default develop) and no process uses it

No hook deletes anything. Nothing is ever killed: a repository in use stays, and the line says who holds it."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import gate0  # noqa: E402
import platform_lib as pl  # noqa: E402

OURS = "# hook of drill/hooks.py"
ZERO = "0" * 40


def git(repo: Path, *a: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"hooks: {repo}: git {' '.join(a[:2])}: {r.stderr.strip()[-200:]}")
    return r.stdout.strip()


def is_develop(ref: str) -> bool:
    return ref.startswith("refs/heads/") and (ref == "refs/heads/develop" or ref.endswith("/develop"))


# ------------------------------------------------------------------------------------------------ install
def script(python: str, parent: Path, bench: Path) -> str:
    return (f"#!/bin/sh\n{OURS}: written by `hooks.py install`; write it again, do not edit\n"
            f"DRISHTI_PYTHON=\"${{DRISHTI_PYTHON:-{python}}}\"; export DRISHTI_PYTHON\n"
            f"TMPDIR={shlex.quote(str(bench / 'tmp'))}; export TMPDIR; mkdir -p \"$TMPDIR\"      # never /tmp: it is memory\n"
            f"exec \"$DRISHTI_PYTHON\" -B {shlex.quote(str(HERE / 'hooks.py'))} pre-push --siblings {shlex.quote(str(parent))}\n")


def repositories(parent: Path) -> list[Path]:
    return [d for d in sorted(parent.iterdir()) if (d / ".git").exists() and not d.is_symlink()]


def install(parent: Path, python: str, bench: Path) -> int:
    rc = 0
    repos = repositories(parent)
    for repo in repos:
        if not (repo / "tools" / "gates.yaml").is_file():
            print(f"hooks: {repo.name}: no tools/gates.yaml: the push checks caps, manifests, skips and literals only")
        hooks = Path(git(repo, "rev-parse", "--git-path", "hooks"))
        hooks = hooks if hooks.is_absolute() else repo / hooks
        hooks.mkdir(parents=True, exist_ok=True)
        f = hooks / "pre-push"
        if f.exists() and OURS not in f.read_text(encoding="utf-8", errors="replace"):
            print(f"hooks: {repo.name}: {f} is another hook: left alone")
            rc = 1
            continue
        f.write_text(script(python, parent, bench), encoding="utf-8")
        f.chmod(0o755)
        print(f"hooks: {repo.name}: pre-push written")
    if not repos:
        print(f"hooks: no repository under {parent}")
        rc = 1
    return rc


# ------------------------------------------------------------------------------------------------ pre-push
def pre_push(repo: Path, refs: list[str], siblings: Path | None = None) -> int:
    rc = 0
    for line in refs:
        cols = line.split()
        if len(cols) != 4 or not is_develop(cols[2]) or cols[1] == ZERO:
            continue
        _, sha, ref, old = cols
        known_old = old != ZERO and subprocess.run(["git", "-C", str(repo), "cat-file", "-e", old], capture_output=True).returncode == 0
        base = old if known_old else git(repo, "merge-base", "origin/main", sha)
        here = git(repo, "rev-parse", "HEAD") == sha and not git(repo, "status", "--porcelain", "--untracked-files=no")
        work = None if here else Path(tempfile.mkdtemp(prefix="gate0-push-"))
        try:
            if work:          # the checked-out tree is not what is pushed: the gate reads a worktree of the pushed commit
                git(repo, "worktree", "add", "-q", "--detach", str(work / "tree"), sha)
            red = gate0.main(["--tree", "--repo", str(work / "tree" if work else repo), "--parent", str(siblings or repo.parent), "--since", base])
        finally:
            if work:
                subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(work / "tree")], capture_output=True)
                pl.remove_tree(work)
        if red:
            print(f"hooks: {ref} is NOT pushed")
            rc = 1
    return rc


# ------------------------------------------------------------------------------------------------ a finished lane's repository
def users(folder: Path, proc: Path = Path("/proc")) -> list[str]:
    """The processes whose command line names the folder, or that stand in it."""
    want, out = str(folder), []
    for p in proc.glob("[0-9]*"):
        if p.name == str(os.getpid()):
            continue
        try:
            args = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        try:
            cwd = os.readlink(p / "cwd")
        except OSError:
            cwd = ""
        if cwd == want or cwd.startswith(want + os.sep) or (want in args and "hooks.py" not in args):
            out.append(f"pid {p.name}: {args[:100]}")
    return out


def lane_done(m2: Path, parent: Path, branch: str | None = None, into: str = "develop", dry: bool = False) -> int:
    m2 = m2.resolve()

    def stays(why: str) -> int:
        print(f"hooks: {m2} stays: {why}")
        return 1
    if not m2.name.endswith("-m2"):
        return stays("no lane repository (its name ends in -m2)")
    own = os.environ.get("DRISHTI_LOCAL_MAVEN_REPO")
    if own and Path(own).resolve() == m2 or re.search(r"(-drill|^s\d+r?)-m2$", m2.name):
        return stays("it is a drill's own repository")
    if not m2.is_dir():
        return 0
    lane, found, open_in = m2.name[:-3], 0, []
    for repo in repositories(parent):
        for ref in git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
            if ref != branch and lane not in (ref.rsplit("/", 1)[-1], ref.replace("/", "-")):
                continue
            found += 1
            if subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", ref, into], capture_output=True).returncode:
                open_in.append(f"{repo.name}:{ref}")
    if open_in:
        return stays(f"not in {into}: {', '.join(open_in)}")
    if not found:
        return stays(f"no branch of lane {lane} under {parent}: nothing shows that it is merged (--branch names it)")
    if held := users(m2):
        return stays(f"in use: {'; '.join(held[:3])}")
    print(f"hooks: {'would delete' if dry else 'deleting'} {m2} ({found} branch(es) of the lane are in {into})")
    if not dry:
        pl.remove_tree(m2)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["install", "pre-push", "lane-done"])
    for name in ("parent", "bench", "m2", "siblings"):
        p.add_argument(f"--{name}", type=Path)
    p.add_argument("--branch")
    p.add_argument("--into", default="develop")
    p.add_argument("--python", default=os.environ.get("DRISHTI_PYTHON") or sys.executable)
    p.add_argument("--dry", action="store_true")
    a, _ = p.parse_known_args(argv)          # git hands a pre-push hook the remote's name and URL
    if a.command == "install":
        if not (a.parent and a.bench):
            p.error("install needs --parent and --bench")
        return install(a.parent.resolve(), a.python, a.bench.resolve())
    if a.command == "lane-done":
        if not (a.m2 and a.parent):
            p.error("lane-done needs --m2 and --parent")
        return lane_done(a.m2, a.parent.resolve(), a.branch, a.into, a.dry)
    repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))
    # git sets GIT_DIR and its like for a hook: with them every `git -C other` would read this repository
    for name in git(repo, "rev-parse", "--local-env-vars").split():
        os.environ.pop(name, None)
    return pre_push(repo, sys.stdin.read().splitlines(), a.siblings)


if __name__ == "__main__":
    sys.exit(main())
