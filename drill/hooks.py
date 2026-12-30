#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The git hooks that shift the gate left, and the removal of a merged lane's Maven repository.

    hooks.py install --parent DIR [--bench DIR] [--python EXE]     pre-push and post-merge in every repository under DIR (a hook that is not ours is left alone, rc 1)
    hooks.py pre-push                                              (the hook) a push to develop or */develop runs gate0 --tree on the pushed commit; a commit that adds a
                                                                   skip brings the skip's row in the SAME commit
    hooks.py lane-done --m2 DIR --repo DIR --branch REF [--into REF] [--dry]     delete a lane's Maven repository once REF is in INTO (default HEAD) and no process uses it
    hooks.py post-merge --bench DIR                                (the hook) after `git merge <lane>` on develop: lane-done for <bench>/<last part of the branch>-m2

Nothing is ever killed: a repository in use stays, and the line says who holds it."""
from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import gate0  # noqa: E402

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
def script(kind: str, python: str, bench: str | None) -> str:
    args = f" --bench {shlex.quote(bench)}" if kind == "post-merge" else ""
    return (f"#!/bin/sh\n{OURS}: written by `hooks.py install`; write it again, do not edit\n"
            f"DRISHTI_PYTHON=\"${{DRISHTI_PYTHON:-{python}}}\"; export DRISHTI_PYTHON\n"
            f"exec \"$DRISHTI_PYTHON\" -B {shlex.quote(str(HERE / 'hooks.py'))} {kind}{args}\n")


def install(parent: Path, python: str, bench: str | None) -> int:
    rc = 0
    repos = [d for d in sorted(parent.iterdir()) if (d / ".git").exists() and not d.is_symlink()]
    for repo in repos:
        if not ((repo / "tools" / "gates.yaml").is_file() or (repo / "gates.yaml").is_file()):
            print(f"hooks: {repo.name}: no gates.yaml: the pre-push checks caps, manifests and skips only")
        hooks = Path(git(repo, "rev-parse", "--git-path", "hooks"))
        hooks = hooks if hooks.is_absolute() else repo / hooks
        hooks.mkdir(parents=True, exist_ok=True)
        for kind in ("pre-push", *(("post-merge",) if bench else ())):
            f = hooks / kind
            if f.exists() and OURS not in f.read_text(encoding="utf-8", errors="replace"):
                print(f"hooks: {repo.name}: {f} is another hook: left alone")
                rc = 1
                continue
            f.write_text(script(kind, python, bench), encoding="utf-8")
            f.chmod(0o755)
            print(f"hooks: {repo.name}: {kind} written")
    if not repos:
        print(f"hooks: no repository under {parent}")
        rc = 1
    return rc


# ------------------------------------------------------------------------------------------------ pre-push
def pre_push(repo: Path, refs: list[str]) -> int:
    rc = 0
    for line in refs:
        cols = line.split()
        if len(cols) != 4 or not is_develop(cols[2]) or cols[1] == ZERO:
            continue
        _, sha, ref, old = cols
        known_old = old != ZERO and subprocess.run(["git", "-C", str(repo), "cat-file", "-e", old], capture_output=True).returncode == 0
        base = old if known_old else git(repo, "merge-base", "origin/main", sha)
        ctx = types.SimpleNamespace(repo=repo, root=repo.parent, since=base)
        for commit in git(repo, "rev-list", "--no-merges", f"{base}..{sha}").split():
            for path in gate0.new_skips(ctx, repo, f"{commit}^", commit):
                print(f"hooks: {commit[:10]} adds a skip in {path} with no row in the same commit (tools/skips-known.txt or the index's drill/lib-skips-known.tsv)")
                rc = 1
        here = git(repo, "rev-parse", "HEAD") == sha and not git(repo, "status", "--porcelain", "--untracked-files=no")
        work = None if here else Path(tempfile.mkdtemp(prefix="gate0-push-"))
        try:
            if work:          # the checked-out tree is not what is pushed: the gate reads a worktree of the pushed commit
                git(repo, "worktree", "add", "-q", "--detach", str(work / "tree"), sha)
            rc |= gate0.main(["--tree", "--repo", str(work / "tree" if work else repo), "--parent", str(repo.parent), "--since", base])
        finally:
            if work:
                subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(work / "tree")], capture_output=True)
                shutil.rmtree(work, ignore_errors=True)
        if rc:
            print(f"hooks: {ref} is NOT pushed")
    return rc


# ------------------------------------------------------------------------------------------------ a merged lane's repository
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


def lane_done(m2: Path, repo: Path, branch: str, into: str = "HEAD", dry: bool = False) -> int:
    m2 = m2.resolve()
    if not m2.name.endswith("-m2"):
        print(f"hooks: {m2} is no lane repository (its name ends in -m2): left")
        return 1
    if not m2.is_dir():
        return 0
    if subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", branch, into], capture_output=True).returncode:
        print(f"hooks: {branch} is not in {into}: {m2} stays")
        return 1
    held = users(m2)
    if held:
        print(f"hooks: {m2} is in use, it stays: {'; '.join(held[:3])}")
        return 1
    print(f"hooks: {'would delete' if dry else 'deleting'} {m2} ({branch} is merged)")
    if not dry:
        shutil.rmtree(m2)
    return 0


def post_merge(repo: Path, bench: Path) -> int:
    action = os.environ.get("GIT_REFLOG_ACTION", "").split()
    on = subprocess.run(["git", "-C", str(repo), "symbolic-ref", "-q", "HEAD"], capture_output=True, text=True).stdout.strip()
    if len(action) < 2 or action[0] != "merge" or not is_develop(on):
        return 0
    for branch in (x for x in action[1:] if not x.startswith("-")):
        lane_done(bench / f"{branch.rsplit('/', 1)[-1]}-m2", repo, branch)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["install", "pre-push", "post-merge", "lane-done"])
    for name in ("parent", "bench", "m2", "repo"):
        p.add_argument(f"--{name}", type=Path)
    p.add_argument("--branch")
    p.add_argument("--into", default="HEAD")
    p.add_argument("--python", default=os.environ.get("DRISHTI_PYTHON") or sys.executable)
    p.add_argument("--dry", action="store_true")
    a, _ = p.parse_known_args(argv)          # git hands a pre-push hook the remote's name and URL
    if a.command == "install":
        if not a.parent:
            p.error("install needs --parent")
        return install(a.parent.resolve(), a.python, str(a.bench.resolve()) if a.bench else None)
    if a.command == "lane-done":
        if not (a.m2 and a.repo and a.branch):
            p.error("lane-done needs --m2, --repo and --branch")
        return lane_done(a.m2, a.repo.resolve(), a.branch, a.into, a.dry)
    repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))
    # git sets GIT_DIR and its like for a hook: with them every `git -C other` would read this repository
    for name in git(repo, "rev-parse", "--local-env-vars").split():
        os.environ.pop(name, None)
    if a.command == "post-merge":
        if not a.bench:
            p.error("post-merge needs --bench")
        return post_merge(repo, a.bench)
    return pre_push(repo, sys.stdin.read().splitlines())


if __name__ == "__main__":
    sys.exit(main())
