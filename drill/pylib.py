#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The drill's own copy of our two Python packages, so that no test interpreter is installed into: the pinned Lake and Drishti API wheels
(lib/lake-wheel.pin, lib/api-wheel.pin of the framework checkout) EXTRACTED into one folder, which drill.env puts first on PYTHONPATH.

    python3 drill/pylib.py --framework <drill root>/drishti --into <DRILL_PYLIB> [--wheels DIR ...]      prints the folder to put on PYTHONPATH

The folder is <DRILL_PYLIB>/<key>, the key made of the two pins' sha256: a pin that moves makes a new folder, and a folder in use is never written
again (it is made beside, then renamed into place, so legs that start together do not race). Each wheel is taken from the framework's lib/wheels,
else from the first --wheels folder that holds it, and is used only when its sha256 is the pin's. The extracted *.dist-info is there, so
importlib.metadata reports the pinned version from this folder before anything the interpreter has installed. Standard library only.
rc 0 = printed; 1 = a wheel missing or not the pinned file (the reason on standard error)."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

#: the pin file and the wheel's distribution stem, in PYTHONPATH order
PINNED = (("lake-wheel.pin", "drishti_lake"), ("api-wheel.pin", "drishti_client"))
STAMP = "PINS"


def pin(path: Path) -> dict:
    out = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def wanted(fw: Path) -> list[tuple[str, str, str]]:
    """(wheel file name, sha256, pin file) of each pin; raises ValueError when a pin names no version or sha256."""
    out = []
    for pinfile, stem in PINNED:
        p = pin(fw / "lib" / pinfile)
        if not p.get("version") or not p.get("sha256"):
            raise ValueError(f"no version and sha256 in {fw / 'lib' / pinfile}")
        out.append((f"{stem}-{p['version']}-py3-none-any.whl", p["sha256"], pinfile))
    return out


def key(fw: Path) -> str:
    return hashlib.sha256("".join(s for _, s, _ in wanted(fw)).encode()).hexdigest()[:16]


def find(name: str, sha: str, places: list[Path]) -> Path:
    seen = []
    for d in places:
        w = d / name
        if w.is_file():
            if hashlib.sha256(w.read_bytes()).hexdigest() == sha:
                return w
            seen.append(f"{w} (sha256 is not the pin's)")
    raise ValueError(f"{name}: no file with the pinned sha256 in {', '.join(str(d) for d in places)}" + (f"; found {'; '.join(seen)}" if seen else ""))


def build(fw: Path, into: Path, more: list[Path]) -> Path:
    """The folder for the framework's pins, made when it is not there yet."""
    pins = wanted(fw)
    at = into / key(fw)
    stamp = "".join(f"{n} {s}\n" for n, s, _ in pins)
    if (at / STAMP).is_file() and (at / STAMP).read_text(encoding="utf-8") == stamp:
        return at
    wheels = [find(n, s, [fw / "lib" / "wheels", *more]) for n, s, _ in pins]
    into.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".new-", dir=into))
    try:
        for w in wheels:
            with zipfile.ZipFile(w) as z:
                for m in z.namelist():
                    if m.startswith("/") or ".." in Path(m).parts:
                        raise ValueError(f"{w.name}: unsafe member {m}")
                z.extractall(tmp)
        (tmp / STAMP).write_text(stamp, encoding="utf-8")
        try:
            os.rename(tmp, at)
        except OSError:
            if not ((at / STAMP).is_file() and (at / STAMP).read_text(encoding="utf-8") == stamp):     # made by a leg that started at the same time
                raise
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return at


def check(fw: Path, folder: Path) -> tuple[bool, str]:
    """Whether ``folder`` is the extracted copy of the framework's pinned wheels (its stamp names both pins)."""
    try:
        pins = wanted(fw)
    except ValueError as e:
        return False, str(e)
    stamp = folder / STAMP
    want = "".join(f"{n} {s}\n" for n, s, _ in pins)
    if not stamp.is_file():
        return False, f"{folder} is no extracted copy of the pinned wheels (no {STAMP} file)"
    return (True, f"{folder} = {', '.join(n for n, _, _ in pins)}") if stamp.read_text(encoding="utf-8") == want else \
        (False, f"{folder} was extracted from other wheels than lib/*-wheel.pin pin now: run drill/pylib.py again")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--framework", type=Path, required=True)
    ap.add_argument("--into", type=Path, required=True)
    ap.add_argument("--wheels", type=Path, action="append", default=[])
    a = ap.parse_args(argv)
    try:
        print(build(a.framework, a.into, [w for w in a.wheels if str(w)]))
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        print(f"pylib: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
