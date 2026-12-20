#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Every module package runs on the server jar it is released with.

A package that uses the kernel's internals (Rupaka, Banking) is stamped with the one kernel build it loads on (``kernel-build`` in its module.yaml:
version and build time), and the server refuses it on any other build, also on one of the same commit. So the order of a release is: the jar, the SDK,
Rupaka, Banking, Genomics, the other modules, the zip; a new jar means all of them again. This check reads the files alone and refuses a package of
another jar::

    python check_packages.py --jar <home>/lib/drishti-server-exec.jar <package or folder> ...
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from pathlib import Path

BUILD_INFO = "META-INF/build-info.properties"


def jar_build(jar: Path) -> str:
    """``<version>+<build time>`` of the drishti-server jar inside the exec jar (what the server compares, KernelFacts)."""
    with zipfile.ZipFile(jar) as z:
        inner = [n for n in z.namelist() if re.fullmatch(r"BOOT-INF/lib/drishti-server-[^/]+\.jar", n)]
        if len(inner) != 1:
            raise SystemExit(f"{jar} carries {len(inner)} drishti-server jars: it is not a server's exec jar")
        with zipfile.ZipFile(io.BytesIO(z.read(inner[0]))) as s:
            text = s.read(BUILD_INFO).decode("utf-8")
    p = dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))
    return p["build.version"].replace("\\:", ":") + "+" + p["build.time"].replace("\\:", ":")


def package_build(package: Path) -> str | None:
    """The kernel build a package is bound to, or None for one that loads on every kernel of its range."""
    with zipfile.ZipFile(package) as z:
        m = re.search(r"^kernel-build:\s*['\"]?([^'\"\s]+)", z.read("module.yaml").decode("utf-8"), re.M)
    return m.group(1) if m else None


def packages(named: list[Path]) -> list[Path]:
    out = []
    for p in named:
        out += sorted(p.glob("*.dmod")) if p.is_dir() else [p]
    return out


def foreign(jar: Path, found: list[Path]) -> list[str]:
    """One line for each package that is bound to another build than ``jar``'s."""
    build = jar_build(jar)
    return [f"{p.name} is packed for {b}, the jar is {build}: pack it again" for p in found if (b := package_build(p)) not in (None, build)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--jar", type=Path, required=True, help="the server's exec jar of the release")
    ap.add_argument("packages", type=Path, nargs="+", help=".dmod files, or folders that hold them")
    a = ap.parse_args(argv)
    found = packages(a.packages)
    if not found:
        print("FAIL no .dmod in " + ", ".join(map(str, a.packages)))
        return 1
    bad = foreign(a.jar, found)
    for line in bad:
        print("FAIL " + line)
    bound = sum(package_build(p) is not None for p in found)
    print(f"{'FAIL' if bad else 'OK'}: {len(found)} packages, {bound} bound to one build, {len(bad)} to another than {jar_build(a.jar)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
