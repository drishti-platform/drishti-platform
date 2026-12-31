# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Clone or update every platform repository into a parent folder, at a release's tags or at develop.

python clone_all.py --release i7b [--parent <folder>] [--dry-run]
python clone_all.py --develop [--branch i10/develop]
python clone_all.py --mirror [--parent <folder>]    every repository of the organisation (platform.yaml mirror:) on main, side by side
python clone_all.py --application drishti.genomics [--app-release 0.1.0]    the framework release the application runs on, and its repository at its tag
Python 3.10+, git on the PATH. Works on Windows and Linux.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import platform_lib as pl


def git(args: list[str], cwd: Path | None = None, dry: bool = False) -> None:
    print("  git " + " ".join(args))
    if dry:
        return
    result = subprocess.run(["git", *args], cwd=cwd)
    if result.returncode != 0:
        raise pl.PlatformError(f"git {' '.join(args)} failed (exit {result.returncode})")


def clone_or_update(cfg: dict, name: str, ref: str, parent: Path, dry: bool, repo: str | None = None, url: str | None = None) -> Path:
    """One repository at a ref; an application's repository passes its own folder name and URL (it is not in ``repos:``)."""
    folder = parent / (repo or cfg["repos"][name]["repo"])
    print(f"{name}: {ref}")
    if not (folder / ".git").exists():
        if folder.exists() and any(folder.iterdir()):
            raise pl.PlatformError(f"{folder} exists and is not a git repository")
        git(["clone", url or pl.repo_url(cfg, name), str(folder)], dry=dry)
    else:
        git(["fetch", "--tags", "--prune", "origin"], cwd=folder, dry=dry)
    if ref in ("main", "develop") or "/" in ref:
        git(["checkout", ref], cwd=folder, dry=dry)
        git(["pull", "--ff-only", "origin", ref], cwd=folder, dry=dry)
    elif pl.is_commit(ref):     # an untagged release part, pinned by its commit (platform.yaml says why)
        git(["checkout", "--detach", ref], cwd=folder, dry=dry)
    else:
        git(["checkout", "--detach", f"refs/tags/{ref}"], cwd=folder, dry=dry)
    return folder


def mirror_ref(cfg: dict, repo: str) -> str:
    """main (= the latest release), except for a product no released row pins yet: its develop_branch (it has no main before its first release is
    published; a pending row of that release does not make one)."""
    spec = next((s for s in cfg["repos"].values() if s.get("repo") == repo), None)
    if spec is None or "since" not in spec:
        return "main"
    key = next(k for k, s in cfg["repos"].items() if s is spec)
    released = any(key in row for row in (cfg.get("releases") or {}).values() if isinstance(row, dict) and row.get("status") == "released")
    return "main" if released else str(spec.get("develop_branch") or "develop")


def place_pom(parent: Path, dry_run: bool) -> None:
    """The platform pom.xml and its IntelliJ launchers (run-configs/platform-clean-install*) beside the repositories: `mvn` in the
    parent folder builds tools, Rachana, Lake, Engine and Drishti in order."""
    src = Path(__file__).resolve().parent / "pom.xml"
    print(f"  copy {src} -> {parent / 'pom.xml'}")
    if not dry_run:
        shutil.copyfile(src, parent / "pom.xml")
        shutil.copyfile(src.parent / "IDE_GUIDE.md", parent / "IDE_GUIDE.md")
    launchers = Path(__file__).resolve().parent / "parent-run-configs"
    target = parent / "run-configs"
    for f in sorted(launchers.glob("*.run.xml")):
        print(f"  copy {f} -> {target / f.name}")
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target / f.name)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", help="a release name from platform.yaml")
    p.add_argument("--develop", action="store_true", help="every repository on one branch (develop; --branch names another), the ones the current release still pins")
    p.add_argument("--branch", default="develop", help="with --develop: the branch every repository is on (for example i10/develop)")
    p.add_argument("--mirror", action="store_true", help="every repository of the organisation (platform.yaml mirror:) on main: the folder mirrors GitHub")
    p.add_argument("--application", help="an application id from platform.yaml (drishti.genomics): its framework release and its repository at its tag")
    p.add_argument("--app-release", help="the application's release (default: the newest released)")
    p.add_argument("--parent", type=Path, default=pl.default_parent(), help="parent folder (default: the folder above this repository)")
    p.add_argument("--dry-run", action="store_true", help="print the git commands only")
    a = p.parse_args(argv)
    try:
        cfg = pl.load()
        if a.mirror:
            if not a.dry_run:
                a.parent.mkdir(parents=True, exist_ok=True)
            base = cfg["url_base"].rstrip("/")
            for repo in (cfg.get("mirror") or {}):
                clone_or_update(cfg, repo, mirror_ref(cfg, repo), a.parent, a.dry_run, repo=repo, url=f"{base}/{repo}.git")
            place_pom(a.parent, a.dry_run)
            print("done")
            return 0
        app = pl.app_for(cfg, a.application, a.app_release) if a.application else None
        refs = pl.refs_for(cfg, app["framework"] if app else a.release, a.develop and not app, a.branch)
        if not a.dry_run:
            a.parent.mkdir(parents=True, exist_ok=True)
        for name, ref in refs.items():
            clone_or_update(cfg, name, ref, a.parent, a.dry_run)
        if app:
            for name, ref in app["requires"].items():                             # what the application pins itself, such as its engine (Drishti Risk)
                clone_or_update(cfg, name, ref, a.parent, a.dry_run)
            clone_or_update(cfg, app["id"], app["module"], a.parent, a.dry_run, repo=app["repo"], url=pl.app_url(cfg, app))
        place_pom(a.parent, a.dry_run)
    except pl.PlatformError as e:
        return pl.fail(e)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
