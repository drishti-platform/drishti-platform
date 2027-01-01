#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Reconciliation: what was planned or built and is not on the integration branch (git and the standard library only; no branch is changed).

    python3 tools/reconcile.py --release s16 --parent <integration clones> [--lanes <lane folder>] [--plan <plan.md>]
        [--prefix s15] [--known <file>] [--since 2026-12-20] [--fetch]

The integration clones (--parent) are one clone per repository; their origin refs are "what is published". A repository's integration branch is
origin/<release>/develop, else origin/develop, else origin/main. Lane clones (--lanes, searched three folders deep) are matched to one by the name
of their origin repository. One table, five checks; exit 1 when any finds something, 2 when it cannot run:

  remote     an origin/<release>/* or origin/wip/<release>* branch holds patches the integration branch does not (git cherry)
  local      a local branch of a lane clone holds commits that are on no origin branch and not on the integration branch by patch
  plan       a plan row in building, gated, merged or proven lacks its evidence: a branch of its own on origin, not an integration branch (building,
             gated), or a sha that is an ancestor of an integration head (merged, proven). Rows are read from tables that have the columns "id" and "state"
  forward    origin/develop holds commits not yet merged into the integration branch
  worktree   the worktree of a branch a merged or proven row names is still on disk

Without --fetch the answers are as of the clones' last fetch, and the output says so. --prefix adds an older release whose branches count too. --known is a tab-separated file, one acknowledged finding per line:
repository, branch or tip sha, reason. --since leaves out branches whose tip is older. A repository that cannot be read is a finding, never a pass."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

BUILDING = ("building", "gated")
DONE = ("merged", "proven")
BRANCH = re.compile(r"(?<![\w/.-])(?:wip|s\d+[a-z]?)/[\w./-]*\w")
SHA = re.compile(r"(?<![\w/.-])[0-9a-f]{7,40}(?![\w/-])")


def git(repo: Path, *a: str, env: dict | None = None) -> str | None:
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, errors="replace", env=env)
    return r.stdout.strip() if r.returncode == 0 else None


@dataclass(frozen=True)
class Finding:
    check: str
    repo: str
    what: str
    detail: str


@dataclass
class Hub:
    """An integration clone."""
    name: str
    path: Path
    integration: str | None                       # the ref that counts as "on the integration branch"

    def remote_branches(self) -> list[str]:
        out = git(self.path, "for-each-ref", "--format=%(refname:lstrip=3)", "refs/remotes/origin") or ""
        return [b for b in out.splitlines() if b and b != "HEAD"]


def repo_name(repo: Path) -> str:
    url = git(repo, "config", "--get", "remote.origin.url")
    name = url.rstrip("/").removesuffix("/.git").split("/")[-1].split(":")[-1] if url else repo.resolve().name
    return name[:-4] if name.endswith(".git") else name


def clones(root: Path, depth: int) -> list[Path]:
    """Git clones and worktrees under root, at most depth folders down."""
    if (root / ".git").exists():
        return [root]
    if depth == 0 or not root.is_dir():
        return []
    return [c for d in sorted(root.iterdir()) if d.is_dir() and not d.is_symlink() for c in clones(d, depth - 1)]


def hubs(parent: Path, release: str) -> dict[str, Hub]:
    out: dict[str, Hub] = {}
    for path in clones(parent, 1):
        integ = next((r for r in (f"origin/{release}/develop", "origin/develop", "origin/main")
                      if git(path, "rev-parse", "--verify", "-q", r + "^{commit}") is not None), None)
        out[repo_name(path)] = Hub(repo_name(path), path, integ)
    return out


def of_release(branch: str, prefixes: list[str]) -> bool:
    return any(branch.startswith(f"{p}/") or re.match(rf"wip/{re.escape(p)}(?![a-z0-9])", branch) for p in prefixes)


def older(repo: Path, ref: str, since: str | None, env: dict | None = None) -> bool:
    return bool(since) and (git(repo, "log", "-1", "--format=%cs", ref, env=env) or "9999") < since


def missing_patches(repo: Path, upstream: str, ref: str, env: dict | None = None) -> list[str] | None:
    out = git(repo, "cherry", upstream, ref, env=env)
    return None if out is None else [x[2:] for x in out.splitlines() if x.startswith("+ ")]


def check_remote(hub: Hub, prefixes: list[str], since: str | None) -> list[Finding]:
    out = []
    for b in hub.remote_branches():
        ref = f"origin/{b}"
        if not of_release(b, prefixes) or ref == hub.integration or older(hub.path, ref, since):
            continue
        missing = missing_patches(hub.path, hub.integration, ref)
        if missing is None:
            out.append(Finding("remote", hub.name, b, "git cherry failed"))
        elif missing:
            out.append(Finding("remote", hub.name, b, f"{len(missing)} patch(es) not on {hub.integration}, tip {git(hub.path, 'rev-parse', '--short', ref)}"))
    return out


def check_local(hub: Hub, clone: Path, since: str | None) -> list[Finding]:
    """Local branches of one lane clone. The hub's objects are lent to the clone (alternates), so the two are compared without a push or a fetch."""
    common = git(hub.path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    branches = git(clone, "for-each-ref", "--format=%(refname:short)", "refs/heads")
    if common is None or branches is None:
        return [Finding("local", hub.name, str(clone), "this clone or its integration clone cannot be read")]
    env = {**os.environ, "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(Path(common) / "objects")}
    published = (git(hub.path, "for-each-ref", "--format=%(objectname)", "refs/remotes/origin") or "").split()
    integ = git(hub.path, "rev-parse", hub.integration)
    out = []
    for b in branches.splitlines():
        if b.startswith("backup/") or older(clone, b, since, env):
            continue
        ahead = git(clone, "rev-list", b, "--not", *published, env=env)
        if ahead is None:
            out.append(Finding("local", hub.name, b, f"cannot be compared with origin ({clone})"))
        elif ahead:
            missing = missing_patches(clone, integ, b, env)
            unpublished = set(ahead.split()) & set(ahead.split() if missing is None else missing)
            if unpublished:
                out.append(Finding("local", hub.name, b, f"{len(unpublished)} commit(s) on no origin branch, tip {git(clone, 'rev-parse', '--short', b)} in {clone}"))
    return out


def check_forward(hub: Hub, release: str) -> list[Finding]:
    if hub.integration != f"origin/{release}/develop" or git(hub.path, "rev-parse", "--verify", "-q", "origin/develop") is None:
        return []
    n = git(hub.path, "rev-list", "--count", f"{hub.integration}..origin/develop")
    if n is None:
        return [Finding("forward", hub.name, "develop", "cannot be compared")]
    return [] if n == "0" else [Finding("forward", hub.name, "develop", f"{n} commit(s) not merged into {hub.integration}")]


def plan_rows(text: str) -> list[tuple[str, str, str]]:
    """(id, state, whole row) of every row of a table whose header has the columns id and state."""
    rows, cols = [], None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cols is None:
            cols = [c.lower() for c in cells]
        elif "id" in cols and "state" in cols and not set(line) <= set("|-: \t") and len(cells) == len(cols):
            rows.append((cells[cols.index("id")], cells[cols.index("state")].lower(), line))
    return rows


def check_plan(rows: list[tuple[str, str, str]], all_hubs: dict[str, Hub]) -> list[Finding]:
    out = []
    remote = {b for h in all_hubs.values() for b in h.remote_branches()}
    for ident, state, line in rows:
        if state in BUILDING:
            named = [b for b in BRANCH.findall(line) if not b.endswith("/develop")]      # the integration branch is no evidence of a row's work
            if not any(b in remote for b in named):
                out.append(Finding("plan", "-", ident, f"{state}, but " + (f"no origin branch {', '.join(named)}" if named else "the row names no branch")))
        elif state in DONE:
            merged = any(git(h.path, "merge-base", "--is-ancestor", s, h.integration) is not None
                         for s in SHA.findall(line) for h in all_hubs.values() if h.integration)
            if not merged:
                out.append(Finding("plan", "-", ident, f"{state}, but the row names no sha that is on an integration branch"))
    return out


def check_worktrees(rows: list[tuple[str, str, str]], repos: list[Path]) -> list[Finding]:
    done = {b: ident for ident, state, line in rows if state in DONE for b in BRANCH.findall(line) if not b.endswith("/develop")}
    out, seen = [], set()
    for repo in repos:
        path = None
        for line in (git(repo, "worktree", "list", "--porcelain") or "").splitlines():
            if line.startswith("worktree "):
                path = line[9:]
            elif line.startswith("branch refs/heads/"):
                b = line[18:]
                if b in done and path not in seen and Path(path).is_dir():
                    seen.add(path)
                    out.append(Finding("worktree", repo_name(repo), done[b], f"{path} ({b}) is still on disk"))
    return out


def known_rows(path: Path | None) -> set[tuple[str, str]]:
    if path is None:
        return set()
    rows = [x.split("\t") for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    bad = [r for r in rows if len(r) < 3 or not all(c.strip() for c in r[:3])]
    if bad:
        raise ValueError(f"{path}: a row needs repository, branch and reason, tab-separated: {bad[0]}")
    return {(r[0].strip(), r[1].strip()) for r in rows}


def acknowledged(f: Finding, known: set[tuple[str, str]]) -> bool:
    """A known row silences the finding of that repository about that branch, or about the tip the detail names."""
    return any(r == f.repo and (k == f.what or (SHA.fullmatch(k) is not None and f"tip {k[:7]}" in f.detail)) for r, k in known)


def reconcile(release: str, parent: Path, lanes: Path | None = None, plan: Path | None = None, prefixes: list[str] | None = None,
              since: str | None = None, known: Path | None = None, fetch: bool = False) -> list[Finding]:
    all_hubs = hubs(parent, release)
    if not all_hubs:
        raise ValueError(f"no git clone under {parent}")
    wanted = [release, *(prefixes or [])]
    out: list[Finding] = []
    for h in all_hubs.values():
        if fetch and git(h.path, "fetch", "--prune", "-q", "origin") is None:
            out.append(Finding("remote", h.name, "fetch", "failed: the answers below may be stale"))
        if h.integration is None:
            out.append(Finding("remote", h.name, "-", "no origin integration branch: not judged"))
            continue
        out += check_remote(h, wanted, since) + check_forward(h, release)
    found = clones(lanes, 3) if lanes else []
    done_dirs: set[str] = set()
    for clone in found:
        common = git(clone, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if common is None:
            out.append(Finding("local", "-", str(clone), "not a readable clone"))
            continue
        if common in done_dirs:
            continue
        done_dirs.add(common)
        hub = all_hubs.get(repo_name(clone))
        if hub is None or hub.integration is None:
            out.append(Finding("local", repo_name(clone), str(clone), "no integration clone for this repository: not judged"))
        else:
            out += check_local(hub, clone, since)
    if plan:
        rows = plan_rows(plan.read_text(encoding="utf-8"))
        if not rows:
            out.append(Finding("plan", "-", plan.name, "no table with the columns id and state: rows and worktrees not judged"))
        out += check_plan(rows, all_hubs) + check_worktrees(rows, [*(h.path for h in all_hubs.values()), *found])
    acks = known_rows(known)
    return [f for f in dict.fromkeys(out) if not acknowledged(f, acks)]


def table(findings: list[Finding]) -> str:
    rows = [("check", "repository", "what", "detail"), *((f.check, f.repo, f.what, f.detail) for f in findings)]
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    return "\n".join("  ".join(r[i].ljust(widths[i]) for i in range(3)) + "  " + r[3] for r in rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--release", required=True, help="the release whose branches are judged, e.g. s16")
    ap.add_argument("--parent", required=True, type=Path, help="the folder of integration clones")
    ap.add_argument("--lanes", type=Path, help="the folder of lane clones and worktrees")
    ap.add_argument("--plan", type=Path, help="the release's plan")
    ap.add_argument("--prefix", action="append", help="an older release whose branches count too (repeatable)")
    ap.add_argument("--since", help="leave out branches whose tip is older than this day (YYYY-MM-DD)")
    ap.add_argument("--known", type=Path, help="acknowledged findings: repository, branch or tip sha, reason")
    ap.add_argument("--fetch", action="store_true", help="fetch and prune the integration clones first")
    a = ap.parse_args(argv)
    try:
        findings = reconcile(a.release, a.parent, a.lanes, a.plan, a.prefix, a.since, a.known, a.fetch)
    except (OSError, ValueError) as e:
        print(f"reconcile: {e}", file=sys.stderr)
        return 2
    print(table(findings) if findings else "reconcile: clean")
    if not a.fetch:
        print("reconcile: answers are as of the last fetch of the integration clones (--fetch fetches first)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
