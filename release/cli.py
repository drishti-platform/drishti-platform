# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The release command set (standard library only). One list of commits, one settings file, one journal line per run.

  python -m release lists  --release R [--branch DIR=BRANCH ...] [--index-branch B] --out DIR   write shas.txt and cut.txt from the heads on origin
  python -m release plan   --release R --shas FILE [--cut FILE]     read every precondition (heads, main, cut, tags, versions, notes); changes nothing
  python -m release dry-run --release R --shas FILE [--cut FILE]    plan, then the whole release on throwaway clones; nothing tagged, pushed or published
  python -m release publish --release R --shas FILE [--cut FILE] --gate GATE_OK --gate OWNER_OK ... [--known-limitations FILE]
  python -m release docs   --release R [--shas FILE] [--only D1,D3]   the release's documents, D1-D10 (release/docs_gate.py); publish runs it first and refuses on a FAIL
  python -m release after-publish --release R [--assets DIR]        download the published assets and check them (page, sums, zip against the tags, clean room)
  python -m release rehearse --release R --shas FILE [--cut FILE]   plan + dry run + local zip check + clean room (what the nightly timer runs)
  python -m release lane-env --repo DIR [--print-env|--check|--fix]  the environment a drishti checkout's tests need (release/lane_env.py)
Run from the index repository folder. Settings (see release.example.ini): --settings FILE, DRISHTI_RELEASE_<NAME>, or release/release.ini; every path is an argument or a setting. Exit 0 = green."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import settings as st


def guard_sources(s, command: str):
    """The sources setting may be the drill clones (DRILL-CLONES.txt in DRILL_ROOT, or links into it): the command says so, refuses to run while a drill leg
    runs, and holds them to its end (drill/clones_lock.py). The lists and rehearse of a leg on these very clones (DRILL_CLONES_HELD names them) run under
    the leg's own shared lock, so they hold them shared too. Returns the held lock, or None for clones of the release's own."""
    if not s.sources:
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "drill"))
    import clones_lock
    root = clones_lock.drill_root_of(Path(s.sources))
    if root is None:
        return None
    print(f"sources: {s.sources} are the drill clones in {root} ({root / clones_lock.NAME})")
    try:
        held_by_leg = os.environ.get("DRILL_CLONES_HELD")
        shared = command in ("lists", "rehearse") and bool(held_by_leg) and Path(held_by_leg).resolve() == root
        return clones_lock.hold(root, f"release {command}", shared)
    except clones_lock.Busy as e:
        raise st.ReleaseError(str(e)) from None


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["lane-env"]:                 # the environment of a drishti checkout's tests (release/lane_env.py): no release, no settings
        from . import lane_env
        return lane_env.main(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["lists", "plan", "dry-run", "docs", "publish", "after-publish", "rehearse"])
    ap.add_argument("--release", required=True, help="the index release name, for example s13")
    ap.add_argument("--shas", help="the commit list: folder repository branch commit [version]")
    ap.add_argument("--cut", help="the commits the test run used (same columns)")
    ap.add_argument("--settings")
    for k in ("sources", "work", "python", "java_home", "m2_seed", "py313", "journal", "heavy", "index"):
        ap.add_argument("--" + k.replace("_", "-"), dest=k)
    ap.add_argument("--assets", help="after-publish: the folder for the downloaded assets (default: <work>/after-<release>)")
    ap.add_argument("--gate", action="append", default=[], help="publish: GATE_OK OWNER_OK DRILL_GREEN UPGRADE_PROOF_OK FRESH_INSTALL_OK, each named")
    ap.add_argument("--known-limitations", help="publish: the Known limitations block of the page, written on every run (default: known-limitations.md beside the work folder)")
    ap.add_argument("--patch-banking", action="store_true", help="the clean room checks the framework and Banking only")
    ap.add_argument("--no-clean-room", action="store_true")
    ap.add_argument("--branch", action="append", default=[], help="lists: DIR=BRANCH where a repository is not on the default branch")
    ap.add_argument("--default-branch", default="main")
    ap.add_argument("--index-branch")
    ap.add_argument("--out", help="lists: the folder for shas.txt and cut.txt")
    ap.add_argument("--only", help="docs: only these rows (D1,...,D10)")
    a = ap.parse_args(argv)
    try:
        s = st.load(a.settings, {k: getattr(a, k) for k in ("sources", "work", "python", "java_home", "m2_seed", "py313", "journal", "heavy", "index")})
        for k in ("sources", "work", "m2_seed", "py313", "journal", "index"):
            if getattr(s, k):
                setattr(s, k, str(Path(getattr(s, k)).expanduser()))
        held = guard_sources(s, a.command)      # kept open to the end of the command: no drill leg starts on the clones it reads or moves  # noqa: F841
        from . import steps
        if a.command == "lists":
            shas, cut = steps.make_lists(s, a.release, dict(b.split("=", 1) for b in a.branch), a.default_branch, a.index_branch)
            out = Path(a.out or s.work_dir / "lists")
            out.mkdir(parents=True, exist_ok=True)
            (out / "shas.txt").write_text(shas, encoding="utf-8")
            (out / "cut.txt").write_text(cut, encoding="utf-8")
            print(f"wrote {out}/shas.txt and cut.txt ({len(shas.splitlines())} repositories)")
            return 0
        if a.command == "after-publish":
            from . import after_publish
            assets = Path(a.assets) if a.assets else s.work_dir / f"after-{a.release}"
            failed = after_publish.run(s, a.release, assets, clean_room=not a.no_clean_room, patch_banking=a.patch_banking)
            steps.journal(s, "after-publish", a.release, 1 if failed else 0, None, f"{failed} step(s) failed")
            return 1 if failed else 0
        if a.command == "docs":
            from . import docs_gate
            try:
                only = docs_gate.parse_only(a.only)
            except ValueError as e:
                raise st.ReleaseError(str(e)) from None
            bad = steps.docs_problems(s, a.release, a.shas, only)
            steps.journal(s, "docs", a.release, 1 if bad else 0, a.shas, f"{len(bad)} row(s) FAIL" + (f" (only {a.only})" if only else ""))
            return 1 if bad else 0
        if not a.shas:
            raise st.ReleaseError("--shas FILE is required")
        if a.command == "plan":
            _, problems = steps.run_plan(s, a.shas, a.cut, a.release)
            steps.journal(s, "plan", a.release, 1 if problems else 0, a.shas, f"{len(problems)} problem(s)")
            return 1 if problems else 0
        if a.command == "dry-run":
            return steps.dry_run(s, a.shas, a.cut, a.release)
        if a.command == "publish":
            return steps.publish(s, a.shas, a.cut, a.release, a.gate, a.known_limitations)
        from . import rehearse
        return rehearse.rehearse(s, a.shas, a.cut, a.release)
    except st.ReleaseError as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
