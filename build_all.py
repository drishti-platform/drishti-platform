# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Build and install every platform repository in order (tools, Rachana, Lake, Drishti Engine), then build Drishti. Uses each repository's mvnw / mvnw.cmd.

python build_all.py --release i7b [--parent <folder>] [--repo-local] [--skip-tests] [--dry-run]
python build_all.py --develop [--parent <folder>]     every repository on the branch clone_all.py --develop left (no tag check)
python build_all.py [--skip-tests]            (no option, run from an unzipped source bundle: the same as --bundle .)
python build_all.py --bundle <unzipped source bundle folder> [--skip-tests]
Tests are opt-out and explicit: they run unless --skip-tests is given.
--release   checks that each repository is at the release's tag (clone_all.py puts it there); --bundle builds what is in the folder.
--repo-local  a dedicated Maven repository <parent>/.m2-drishti instead of ~/.m2.
Python 3.10+, JDK 25 (JAVA_HOME). No bash, no .exe, no Maven install (each repository's wrapper). The same build as the
platform pom's IntelliJ launcher platform-clean-install: on Windows the Windows certificate store and py, the format check skipped.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import platform_lib as pl


def is_bundle(folder: Path) -> bool:
    """platform.yaml with the product folders beside it and no git checkout of the index repository: an unzipped source bundle."""
    if not (folder / "platform.yaml").is_file() or (folder / ".git").exists():
        return False
    try:
        cfg = pl.load(folder / "platform.yaml")
    except Exception:
        return False
    return all((folder / spec["repo"]).is_dir() for spec in cfg["repos"].values() if "since" not in spec)   # a repository added later may be absent (an older release)


def current_ref(folder: Path) -> str:
    out = subprocess.run(["git", "describe", "--tags", "--exact-match"], cwd=folder, capture_output=True, text=True)
    if out.returncode == 0:
        return out.stdout.strip()
    out = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=folder, capture_output=True, text=True)
    return out.stdout.strip() or "?"


def api_version(parent: Path, cfg: dict) -> str | None:
    """The version of the Drishti API checkout beside the others (its pom's own <version>), or None when there is none."""
    spec = cfg["repos"].get("api")
    pom = parent / spec["repo"] / spec["build_dir"] / "pom.xml" if spec else None
    if pom is None or not pom.is_file():
        return None
    import xml.etree.ElementTree as ET
    root = ET.parse(pom).getroot()
    node = root.find("{http://maven.apache.org/POM/4.0.0}version")
    return node.text.strip() if node is not None and node.text else None


def maven_command(build_dir: Path, goal: str, skip_tests: bool, repo_local: Path | None, extra: list[str] | None = None) -> list[str]:
    wrapper = build_dir / ("mvnw.cmd" if os.name == "nt" else "mvnw")
    if not wrapper.is_file():
        raise pl.PlatformError(f"{wrapper} not found (is the repository complete?)")
    cmd = [str(wrapper), "-B", "clean", goal, "-Dspotless.check.skip=true"]   # as the platform pom: a zip has no git for the format check
    cmd.append(f"-Dpython3={sys.executable}")  # Rachana's build runs a small Python step: the Python running this script, never a bare python3 on the PATH
    if os.name == "nt":                     # as the pom's Windows profile: the company proxy's root certificate
        cmd.append("-Djavax.net.ssl.trustStoreType=Windows-ROOT")
    if skip_tests:
        cmd += ["-DskipTests", "-DskipITs"]   # the second: the engines' integration tests read only this one
    if repo_local:
        cmd.append(f"-Dmaven.repo.local={repo_local}")
    return cmd + list(extra or [])


def maven_env(build_dir: Path, environ: dict | None = None) -> dict:
    """The environment of one Maven run. On Linux and macOS the tools' and Lake's wrappers put Maven's temporary folder under the build folder
    in MAVEN_OPTS, unquoted: a folder name with a space then breaks Maven's start ("Could not find or load main class"). Such a path gets a
    temporary folder of the system's instead, given here, so the wrapper keeps it."""
    env = dict(os.environ if environ is None else environ)
    if os.name != "nt" and " " in str(build_dir) and "-Djava.io.tmpdir=" not in env.get("MAVEN_OPTS", ""):
        import tempfile
        tmp = Path(tempfile.gettempdir()) / f"drishti-maven-{os.getuid()}"
        tmp.mkdir(parents=True, exist_ok=True)
        env["MAVEN_OPTS"] = f"-Djava.io.tmpdir={tmp} " + env.get("MAVEN_OPTS", "")
    return env


def plan(cfg: dict, parent: Path, skip_tests: bool, repo_local: Path | None, names: list[str] | None = None) -> list[tuple[str, Path, list[str]]]:
    """The builds in install order. names = the repositories of the release (default: those whose folder exists, so a bundle of an older
    release leaves out a repository added later)."""
    steps = []
    for name, spec in cfg["repos"].items():
        if spec["build_dir"] == "-" or (names is not None and name not in names):
            continue
        if names is None and "since" in spec and not (parent / spec["repo"]).is_dir():
            continue
        folder = parent / spec["repo"]
        build_dir = folder / spec["build_dir"] if spec["build_dir"] else folder
        extra = []
        if "follows_api" in spec and api_version(parent, cfg):          # the library builds against the API checkout beside it, not the version its pom names (the drill does the same: DRILL_API_VERSION)
            extra.append(f"-D{spec['follows_api']}={api_version(parent, cfg)}")
        steps.append((name, build_dir, maven_command(build_dir, "install" if spec["install"] else "verify", skip_tests, repo_local, extra)))
    return steps


def check_refs(cfg: dict, parent: Path, refs: dict) -> None:
    for name, ref in refs.items():
        folder = parent / cfg["repos"][name]["repo"]
        if not folder.is_dir():
            raise pl.PlatformError(f"{folder} not found: run clone_all.py first")
        found = current_ref(folder)
        if found != ref:
            raise pl.PlatformError(f"{name} is at '{found}' but the release needs '{ref}': run clone_all.py --release ...")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", help="a release name from platform.yaml")
    p.add_argument("--develop", action="store_true", help="build the repositories as they are (cloned with clone_all.py --develop): no tag check")
    p.add_argument("--bundle", type=Path, help="folder of an unzipped source bundle")
    p.add_argument("--parent", type=Path, default=pl.default_parent())
    p.add_argument("--repo-local", action="store_true", help="dedicated Maven repository <parent>/.m2-drishti")
    p.add_argument("--skip-tests", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="print the commands only")
    a = p.parse_args(argv)
    if not a.bundle and not a.release and not a.develop and is_bundle(pl.HERE):     # run from an unzipped source bundle: build what is beside this file
        a.bundle = pl.HERE
    elif not a.bundle and not a.release and not a.develop and not (pl.HERE / ".git").exists() and is_bundle(pl.HERE.parent):     # the copy in the everything zip's drishti-platform/: the same build
        a.bundle = pl.HERE.parent
    names = None
    try:
        if a.bundle:
            parent = a.bundle.resolve()
            cfg = pl.load(parent / "platform.yaml")
        else:
            parent = a.parent.resolve()
            cfg = pl.load()
            refs = pl.refs_for(cfg, a.release, a.develop)
            if not a.develop:
                check_refs(cfg, parent, refs)
            names = list(refs)
        local = parent / ".m2-drishti" if a.repo_local else None
        steps = plan(cfg, parent, a.skip_tests, local, names)
        for name, build_dir, cmd in steps:
            print(f"== {name}: {' '.join(cmd)}   (in {build_dir})")
            if a.dry_run:
                continue
            if subprocess.run(cmd, cwd=build_dir, env=maven_env(build_dir)).returncode != 0:
                raise pl.PlatformError(f"the build of {name} failed; fix it and run again (finished repositories are not repeated if you start from it manually)")
    except pl.PlatformError as e:
        return pl.fail(e)
    print("all built")
    return 0


if __name__ == "__main__":
    sys.exit(main())
