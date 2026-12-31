# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/pylib.py: the pinned wheels extracted into the drill's own folder (DRILL_PYLIB), first on the legs' PYTHONPATH; and preflight's rows read our two packages
from it, so nothing is installed into the test interpreter. Small wheels of their own; no build."""
import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "drill"), str(ROOT)]
import gate0  # noqa: E402
import preflight  # noqa: E402
import pylib  # noqa: E402


def wheels(at: Path, version: str = "2.0.0", body: str = "X = 1\n", pins: Path | None = None) -> dict[str, Path]:
    """Both wheels in AT, and their pins in PINS (a framework's lib/), if given."""
    at.mkdir(parents=True, exist_ok=True)
    out = {}
    for pinfile, stem in pylib.PINNED:
        w = at / f"{stem}-{version}-py3-none-any.whl"
        with zipfile.ZipFile(w, "w") as z:
            z.writestr(f"{stem}/__init__.py", body)
            z.writestr(f"{stem}-{version}.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {stem}\nVersion: {version}\n")
            z.writestr(f"{stem}-{version}.dist-info/RECORD", f"{stem}/__init__.py,,\n{stem}-{version}.dist-info/METADATA,,\n")
        if pins:
            pins.mkdir(parents=True, exist_ok=True)
            (pins / pinfile).write_text(f"# a pin\nversion={version}\nsha256={hashlib.sha256(w.read_bytes()).hexdigest()}\n")
        out[stem] = w
    return out


def test_the_wheels_are_extracted_once_per_pin_and_a_moved_pin_makes_a_new_folder(tmp_path):
    fw, into = tmp_path / "drishti", tmp_path / "bench" / "pylib"
    wheels(fw / "lib" / "wheels", pins=fw / "lib")
    at = pylib.build(fw, into, [])
    assert at.parent == into and (at / "drishti_lake" / "__init__.py").is_file() and (at / "drishti_client-2.0.0.dist-info" / "METADATA").is_file()
    assert pylib.check(fw, at)[0]
    stamp = (at / pylib.STAMP).stat().st_mtime_ns
    assert pylib.build(fw, into, []) == at and (at / pylib.STAMP).stat().st_mtime_ns == stamp           # a folder in use is never written again
    wheels(fw / "lib" / "wheels", "2.0.1", pins=fw / "lib")
    new = pylib.build(fw, into, [])
    assert new != at and at.is_dir() and (new / "drishti_lake-2.0.1.dist-info").is_dir() and not pylib.check(fw, at)[0]
    assert not [p for p in into.iterdir() if p.name.startswith(".new-")]


def test_a_wheel_is_taken_only_with_the_pinned_sha256_from_lib_wheels_else_the_staged_folder(tmp_path):
    fw, staged = tmp_path / "drishti", tmp_path / "staged"
    wheels(staged, pins=fw / "lib")
    r = subprocess.run([sys.executable, str(ROOT / "drill" / "pylib.py"), "--framework", str(fw), "--into", str(tmp_path / "pylib")], capture_output=True, text=True)
    assert r.returncode == 1 and "no file with the pinned sha256" in r.stderr
    r = subprocess.run([sys.executable, str(ROOT / "drill" / "pylib.py"), "--framework", str(fw), "--into", str(tmp_path / "pylib"), "--wheels", str(staged)],
                       capture_output=True, text=True)
    assert r.returncode == 0 and Path(r.stdout.strip()).parent == tmp_path / "pylib", r.stderr
    wheels(fw / "lib" / "wheels", body="X = 2\n")                                  # a wrong file in lib/wheels: named, and the staged right one is used
    assert pylib.find("drishti_lake-2.0.0-py3-none-any.whl", pylib.pin(fw / "lib" / "lake-wheel.pin")["sha256"], [fw / "lib" / "wheels", staged]).parent == staged
    (fw / "lib" / "api-wheel.pin").write_text("version=2.0.0\n")
    assert pylib.main(["--framework", str(fw), "--into", str(tmp_path / "p2")]) == 1


def test_drill_env_puts_the_extracted_folder_first_and_preflight_reads_the_pinned_versions_from_it(tmp_path):
    root, bench = tmp_path / "root", tmp_path / "bench"
    fw = root / "drishti"
    wheels(fw / "lib" / "wheels", pins=fw / "lib")
    site = tmp_path / "site.env"
    site.write_text(f"export DRILL_BENCH_ROOT={bench} DRILL_LANES_ROOT={tmp_path} DRILL_PLATFORM_ROOT={tmp_path / 'p'} DRILL_ROOT={root} DRILL_RELEASE=t1 "
                    f"DRISHTI_PYTHON={sys.executable} DRILL_PYLIB={bench}/pylib DRILL_APP1_HOME=/x DRILL_APP2_HOME=/x DRILL_APP2_ENGINE_BUILD=/x\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_", "PYTHONPATH"))} | {"DRILL_SITE_ENV": str(site), "HOME": str(tmp_path)}
    got, why = preflight.load_env("t1", env)
    assert got, why
    first = got["PYTHONPATH"].split(":")[0]
    assert Path(first).parent == bench / "pylib" and pylib.check(fw, Path(first))[0], why
    # the interpreter has older copies installed: with the extracted folder first, the rows see the pinned ones
    old = tmp_path / "sp"
    for stem in ("drishti_lake", "drishti_client"):
        (old / stem).mkdir(parents=True)
        (old / stem / "__init__.py").write_text("")
        (old / f"{stem}-1.0.0.dist-info").mkdir()
        (old / f"{stem}-1.0.0.dist-info" / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {stem}\nVersion: 1.0.0\n")
    py = tmp_path / "python"
    py.write_text(f'#!/bin/sh\nPYTHONPATH="${{PYTHONPATH:+$PYTHONPATH:}}{old}" exec {sys.executable} "$@"\n')
    py.chmod(0o755)
    legs = {"DRISHTI_PYTHON": str(py), "PATH": os.environ["PATH"], "DRILL_PYLIB": str(bench / "pylib"), "DRILL_ROOT": str(root), "PYTHONPATH": first}
    rows = {n: (ok, d) for n, ok, d in preflight.installed_rows(legs, root)}
    assert all(ok for ok, _ in rows.values()) and first in rows["installed drishti_lake"][1], rows
    rows = {n: (ok, d) for n, ok, d in preflight.installed_rows({**legs, "DRILL_PYLIB": ""}, root)}
    assert not rows["installed drishti_lake"][0] and "1.0.0" in rows["installed drishti_lake"][1]        # without it: the interpreter's own copies
    assert preflight.pylib_folder(legs, root) == Path(first)


def test_the_site_file_names_the_pylib_folder_and_a_staged_wheels_folder(tmp_path):
    f = tmp_path / "site" / "site.env"
    args = ["--release", "s15", "--write-site", str(f), "--bench-root", str(tmp_path / "b"), "--lanes-root", str(tmp_path / "l"), "--platform-root", str(tmp_path / "p"),
            "--python", sys.executable, "--wheels", str(tmp_path / "w")]
    assert gate0.main(args) == 0
    text = f.read_text()
    assert "export DRILL_PYLIB=$DRILL_BENCH_ROOT/pylib" in text and f"export DRILL_WHEELS_DIR={tmp_path / 'w'}" in text
