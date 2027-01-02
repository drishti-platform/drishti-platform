#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The released packages the reuse proof consumes, made from the tags of pin.json and nothing else.

Elements: the tag's own release tree (`tools/elements/cli.py dist`), taken from its ZIP, the form it is handed over in.
Rachana: the wheel's layout as the tag's python/pyproject.toml declares it (its packages and force-include tables). The wheel is not
built because hatchling is not a dependency of this platform; the table is read, not copied, so a file the wheel gains is gained here.
GenUI sample: its tag, as it is.

The checkouts are deleted once the packages are made: the consumer can then only see what a customer would be handed.
Nothing is installed; the only network use is cloning the tags, and `--from DIR` (a folder of checkouts) uses none."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


class PackageError(Exception):
    """A package that cannot be made, in words."""


def pins() -> dict:
    return {k: v for k, v in json.loads((HERE / "pin.json").read_text(encoding="utf-8")).items() if isinstance(v, dict)}


def run(*cmd: str, cwd: Path | None = None) -> str:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise PackageError(f"{' '.join(cmd)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def checkout(name: str, pin: dict, source: Path | None, into: Path) -> Path:
    """A clean clone of the tag (from `source`/<repository name> when given, else from the pinned address)."""
    repo = pin["repo"].rsplit("/", 1)[-1]
    origin = (source / repo).resolve().as_uri() if source else pin["repo"]
    out = into / name
    run("git", "clone", "-q", "--depth", "1", "--branch", pin["tag"], origin, str(out))
    return out


def elements_package(src: Path, out: Path, scratch: Path) -> None:
    run(sys.executable, str(src / "tools" / "elements" / "cli.py"), "dist", "--out", str(scratch), cwd=src)
    zips = list(scratch.glob("drishti-elements-*.zip"))
    if len(zips) != 1:
        raise PackageError(f"Elements dist wrote {len(zips)} zips, expected one")
    with zipfile.ZipFile(zips[0]) as z:
        z.extractall(scratch / "unzipped")
    tops = list((scratch / "unzipped").iterdir())
    if len(tops) != 1:
        raise PackageError("the Elements zip does not hold one folder")
    shutil.move(str(tops[0]), str(out))


def rachana_package(src: Path, out: Path) -> None:
    project = src / "python"
    wheel = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"]["targets"]["wheel"]
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    for pkg in wheel["packages"]:
        shutil.copytree(project / pkg, out / Path(pkg).name, ignore=skip)
    for source, target in wheel.get("force-include", {}).items():
        from_, to = (project / source).resolve(), out / target
        if not from_.exists():
            raise PackageError(f"the wheel includes {source}, which the tag does not have")
        shutil.copytree(from_, to, ignore=skip) if from_.is_dir() else shutil.copy2(from_, to)


def build(work: Path, source: Path | None = None) -> dict[str, Path]:
    """The three packages under `work`, made once per pin (a stamp says which pin they are)."""
    chosen = pins()
    stamp = json.dumps(chosen, sort_keys=True)
    out = {name: work / "packages" / name for name in ("elements", "rachana", "genui")}
    mark = work / "packages" / "pin.stamp"
    if mark.is_file() and mark.read_text(encoding="utf-8") == stamp:
        return out
    shutil.rmtree(work / "packages", ignore_errors=True)
    scratch = work / "checkouts"
    shutil.rmtree(scratch, ignore_errors=True)
    (work / "packages").mkdir(parents=True)
    scratch.mkdir()
    try:
        elements_package(checkout("elements", chosen["elements"], source, scratch), out["elements"], scratch / "dist")
        rachana_package(checkout("rachana", chosen["rachana"], source, scratch), out["rachana"])
        genui = checkout("genui", chosen["genui"], source, scratch)
        shutil.copytree(genui, out["genui"], ignore=shutil.ignore_patterns(".git", "__pycache__"))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    mark.write_text(stamp, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--from", dest="source", type=Path, help="a folder holding checkouts of the three repositories (with the tags)")
    a = ap.parse_args(argv)
    try:
        for name, path in build(a.work.resolve(), a.source).items():
            print(f"{name}\t{path}")
    except PackageError as e:
        print(f"reuse packages: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
