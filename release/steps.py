# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""dry-run, publish, lists and the journal. The tagging and page work is drill/release-i12.sh (dry run by default; --execute publishes); these
functions set its environment from the settings, check what must be true before it, and write ONE journal line per run."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

import platform_lib as pl  # noqa: E402
from . import plan as planmod
from .settings import ReleaseError, Settings

GATES = ("GATE_OK", "OWNER_OK", "DRILL_GREEN", "UPGRADE_PROOF_OK", "FRESH_INSTALL_OK")


def digest(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def journal(s: Settings, command: str, release: str, rc: int, shas: str | None, summary: str) -> str:
    line = f"{time.strftime('%F %T')} | {command} | {release} | rc={rc} | list {digest(shas) if shas else '-'} | {summary}"
    f = s.journal_file
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as h:
        h.write(line + "\n")
    return line


def last_green(s: Settings, command: str, release: str, shas: str) -> bool:
    f = s.journal_file
    if not f.is_file():
        return False
    mine = [l for l in f.read_text(encoding="utf-8").splitlines() if f" | {command} | {release} | " in l]
    return bool(mine) and "| rc=0 |" in mine[-1] and f"| list {digest(shas)} |" in mine[-1]


def run_plan(s: Settings, shas: str, cut: str | None, release: str, say=print, fetch: bool = True, rehearsal: bool = False):
    s.need("sources")
    rows, problems = planmod.plan(Path(s.sources).expanduser(), Path(shas).read_text(encoding="utf-8"), release,
                                  Path(cut).read_text(encoding="utf-8") if cut else None, fetch, rehearsal)
    for r in rows:
        say(r.line())
    tagged = [r.dir for r in rows if r.already_tagged]
    say(f"already tagged: {', '.join(tagged) or 'none'}")
    for p in problems:
        say("STOP " + p)
    say("PLAN: clean" if not problems else f"PLAN: {len(problems)} problem(s)")
    return rows, problems


def _env(s: Settings, release: str) -> dict:
    s.need("sources", "work", "java_home")
    env = {k: v for k, v in os.environ.items() if k != "HEAVY_SLOT"}
    env.update(TMPDIR=str(s.tmp_dir), DRILL_BENCH_ROOT=str(s.work_dir), SRC_ROOT=str(Path(s.sources).expanduser()), JAVA_HOME=s.java_home,
               RELEASE=release, DRISHTI_PYTHON=s.python)
    s.tmp_dir.mkdir(parents=True, exist_ok=True)
    return env


def release_script(s: Settings, shas: str, cut: str | None, release: str, execute: bool, out: Path, gates: list[str], log: Path, extra: dict | None = None) -> int:
    cmd = ["bash", str(Path(s.index) / "drill" / "release-i12.sh"), "--shas", shas, "--out", str(out)]
    if cut:
        cmd += ["--cut", cut]
    cmd += ["--execute"] if execute else ["--with-wheels"]
    env = _env(s, release)
    for g in gates:
        env[g] = "1"
    env.update(extra or {})
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "w", encoding="utf-8") as f:
        return subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT).returncode


def first_stop(log: Path) -> str:
    for l in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if l.startswith("STOP"):
            return l[:300]
    return ""


def dry_run(s: Settings, shas: str, cut: str | None, release: str, say=print, rehearsal: bool = False) -> int:
    """Nothing is tagged, pushed or published. The plan must be clean first (in a rehearsal, its final dates are proven on scratch copies)."""
    _, problems = run_plan(s, shas, cut, release, say, rehearsal=rehearsal)
    if problems:
        journal(s, "dry-run", release, 1, shas, f"STOP plan: {problems[0][:200]}")
        return 1
    out = s.work_dir / f"release-{release}-dry"
    log = s.work_dir / "logs" / f"release-{release}-dry.log"
    # a rehearsal proved the final dates on scratch copies above (run_plan): the script's publish-day check is left to the publication
    rc = release_script(s, shas, cut, release, False, out, [], log, {"RELEASE_DATES_REHEARSED": "1"} if rehearsal else None)
    n = len(list((out / "bundles").glob("*"))) if (out / "bundles").is_dir() else 0
    journal(s, "dry-run", release, rc, shas, f"{first_stop(log)} files: {n}")
    return rc


def docs_problems(s: Settings, release: str, shas: str | None, only: list[str] | None = None, say=print) -> list[str]:
    """The release's documents, rows D1-D10 of release/docs_gate.py, on the sources (the cut checkouts) and the release folder (the work folder's parent):
    the failing rows, each one line."""
    from . import docs_gate
    s.need("sources", "work")
    ctx = docs_gate.Ctx(release, Path(s.sources).expanduser(), work=s.work_dir, rdir=s.work_dir.parent, shas=Path(shas) if shas else None, python=s.python)
    return [f"{rid} {name}: {detail}" for rid, name, ok, detail in docs_gate.run_rows(ctx, only, say) if not ok]


def publish(s: Settings, shas: str, cut: str | None, release: str, gates: list[str], known_limitations: str | None, say=print) -> int:
    """The publication: only with every gate named, only for the commits of the last green dry run, only when no branch head moved, only when every
    documents row (docs_problems: D1-D10) passes.
    The Known limitations block (known_limitations, default known-limitations.md beside the work folder: release-<release>/) goes to
    publish_release.py, which writes it into the page body on every run; a rerun resumes and never erases it."""
    missing = [g for g in GATES if g not in gates]
    if missing:
        raise ReleaseError("publish needs every gate named with --gate: missing " + ", ".join(missing))
    if not last_green(s, "dry-run", release, shas) and not last_green(s, "rehearse", release, shas):
        raise ReleaseError("the last dry run or rehearsal of this list is not green in the journal; run dry-run first (a changed list needs a new dry run)")
    _, problems = run_plan(s, shas, cut, release, say)
    if problems:
        raise ReleaseError(problems[0])
    bad = docs_problems(s, release, shas, say=say)
    if bad:
        journal(s, "publish", release, 1, shas, f"STOP docs: {len(bad)} row(s) FAIL, first {bad[0][:160]}")
        raise ReleaseError(f"the release's documents are not ready ({len(bad)} docs row(s) FAIL; python -m release docs lists them): {bad[0][:300]}")
    out = s.work_dir / f"release-{release}-exec"
    log = s.work_dir / "logs" / f"release-{release}-exec.log"
    kl = Path(known_limitations).expanduser() if known_limitations else s.work_dir.parent / "known-limitations.md"
    if known_limitations and not kl.is_file():
        raise ReleaseError(f"--known-limitations {kl} does not exist")
    rc = release_script(s, shas, cut, release, True, out, gates, log, {"KNOWN_LIMITATIONS": str(kl)} if kl.is_file() else {})
    say(f"Known limitations: {kl if kl.is_file() else 'no file (' + str(kl) + '): the block on the page, if any, is kept'}")
    journal(s, "publish", release, rc, shas, first_stop(log))
    return rc


def make_lists(s: Settings, release: str, branches: dict[str, str], default_branch: str = "main", index_branch: str | None = None) -> tuple[str, str]:
    """A commit list from the heads on origin: every live repository of the index at <default_branch> (or its entry of branches), the index at index_branch.
    Returns (shas text, cut text); the cut starts equal to the list, change it by hand where the test run used another commit."""
    s.need("sources")
    src = Path(s.sources).expanduser()
    cfg = pl.load(planmod.clone_of(src, "drishti-platform") / "platform.yaml")
    lines = []
    for d in cfg["mirror"]:
        if d in (cfg.get("archived") or {}):
            continue
        br = branches.get(d) or (index_branch if d == "drishti-platform" and index_branch else default_branch)
        c = planmod.clone_of(src, d)
        sha = planmod.git(c, "ls-remote", "origin", f"refs/heads/{br}").stdout[:40]
        if not sha:
            raise ReleaseError(f"{d}: no branch {br} on origin")
        lines.append(f"{d} {d} {br} {sha}")
    text = "\n".join(lines) + "\n"
    return text, text
