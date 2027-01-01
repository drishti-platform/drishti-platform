# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The clean room and the rehearsal.

clean_room: the everything zip unpacked on a NEW user home, built and started by the documented commands (drill/fresh_start.py: a sandbox with its own
home, no network, no variable of the caller) with a Maven folder that holds third-party files only: the seed is copied without com/ash, so no jar of
ours and no mirror that holds them is anywhere. A failure is the first FAIL line of the run's log.

rehearse: plan, then dry run, then after-publish on the dry run's local zip (against the dry run's own clones), then the clean room. One journal line. This is what the nightly timer runs."""
from __future__ import annotations

import time
import subprocess
import sys
from pathlib import Path

import platform_lib as pl  # noqa: E402
from .settings import ReleaseError, Settings


def clean_room(s: Settings, zip_path: Path, assets: Path, release: str, patch_banking: bool = False, say=print) -> list[str]:
    s.need("m2_seed", "py313", "java_home")
    wheels = sorted(assets.glob("*wheels-linux-x64*.zip"))
    if not wheels:
        return [f"no wheels zip (*wheels-linux-x64*.zip) in {assets}"]
    work = s.work_dir / f"clean-room-{release}"
    if work.exists():
        pl.remove_tree(work)
    work.mkdir(parents=True)
    cmd = [s.python, str(Path(s.index) / "drill" / "fresh_start.py"), "--zip", str(zip_path), "--wheels", str(wheels[0]), "--work", str(work),
           "--m2-seed", str(Path(s.m2_seed).expanduser()), "--python", str(Path(s.py313).expanduser()), "--java-home", s.java_home]
    if patch_banking:
        cmd.append("--patch-banking")
    if s.heavy:
        cmd = [*s.heavy.split(), *cmd]
    log = s.work_dir / "logs" / f"clean-room-{release}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "w", encoding="utf-8") as f:
        rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode
    text = log.read_text(encoding="utf-8", errors="replace")
    ok = sum(1 for l in text.splitlines() if l.startswith("  ok"))
    say(f"       clean room: {ok} steps ok, log {log}")
    if rc == 0:
        return []
    fail = next((l.strip() for l in text.splitlines() if l.startswith("  FAIL")), (text.strip().splitlines() or ["no output"])[-1])
    return [fail[:200]]


def dry_sources(dry: Path) -> Path:
    """The clones the dry run made (<dry>/parent/<repository>, the index in <dry>/ix): the only clones that hold its flip commits and the index
    tag's commit, so the local after-publish compares the zips with them (the sources setting holds the clones before the flip). Links in <dry>/sources."""
    out = dry / "sources"
    if out.exists():
        pl.remove_tree(out)
    out.mkdir(parents=True)
    for c in sorted((dry / "parent").iterdir()) if (dry / "parent").is_dir() else []:
        if c.is_dir():
            (out / c.name).symlink_to(c)
    if (dry / "ix").is_dir():
        (out / "drishti-platform").symlink_to(dry / "ix")
    return out


def rehearse(s: Settings, shas: str, cut: str | None, release: str, say=print) -> int:
    """plan -> dry run -> after-publish on the dry run's local zips (sums, zip against the clones) -> clean room. Exit 0 only when all are green."""
    from . import after_publish
    from . import steps
    t0 = time.time()
    phase = Path(s.work_dir) / "rehearse.phase"          # read by drill/rolling.py: the build weighs 2 on the machine, the rest 1
    phase.parent.mkdir(parents=True, exist_ok=True)
    phase.write_text("build\n", encoding="utf-8")
    rc = steps.dry_run(s, shas, cut, release, say, rehearsal=True)
    summary = "dry run red" if rc else ""
    if rc == 0:
        phase.write_text("install\n", encoding="utf-8")
        out = s.work_dir / f"release-{release}-dry" / "bundles"
        failed = after_publish.run(s, release, out, local=True, sources=dry_sources(out.parent), say=say)
        rc = 1 if failed else 0
        summary = f"{failed} after-publish step(s) failed" if failed else "dry run, local zip check and clean room green"
    steps.journal(s, "rehearse", release, rc, shas, f"{summary}; {int((time.time() - t0) / 60)} min")
    return rc
