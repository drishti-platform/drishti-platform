# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""make_wheels.py --wheels-from: the wheels pack from an earlier release's, no network: pip itself decides whether every requirement and pin is covered."""
import hashlib
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import make_wheels  # noqa: E402
import platform_lib as pl  # noqa: E402


def wheel(path, name, version, requires=""):
    f = path / f"{name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr(f"{name}.py", "")
        z.writestr(f"{name}-{version}.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n" + (f"Requires-Dist: {requires}\n" if requires else ""))
        z.writestr(f"{name}-{version}.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: t\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr(f"{name}-{version}.dist-info/RECORD", "")
    return f


@pytest.fixture
def world(tmp_path, monkeypatch):
    src, old, parent = tmp_path / "src", tmp_path / "old", tmp_path / "parent"
    for d in (src, old, parent / "drishti"):
        d.mkdir(parents=True)
    files = [wheel(src, "aaa", "1.0", "bbb"), wheel(src, "bbb", "2.0"), wheel(src, "unused", "1.0"), wheel(src, "drishti_lake", "0.1")]
    with zipfile.ZipFile(old / "drishti-platform-old-wheels-linux-x64-py313.zip", "w") as z:
        for f in files:
            z.write(f, f.name)
        z.writestr("SHA256SUMS", "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files))
    text = {make_wheels.REQUIREMENTS: "--find-links ../lib/wheels\naaa>=1\ndrishti-lake==0.2\n", make_wheels.LOCK: "bbb==2.0 \\\n    --hash=sha256:0\n"}
    monkeypatch.setattr(pl, "refs_for", lambda *a: {"drishti": "v1"})
    monkeypatch.setattr(pl, "git_show", lambda repo, ref, path: text[path])
    monkeypatch.setattr(pl, "build_pinned_wheels", lambda cfg, refs, parent, out: [wheel(out, "drishti_lake", "0.2")])
    return lambda: make_wheels.build({"repos": {"drishti": {"repo": "drishti"}}}, "new", parent, tmp_path / "out", ["linux-x64"], "3.13", old), text, old


def test_the_pack_holds_what_this_release_asks_for_from_the_earlier_pack_and_our_wheel_of_this_one(world):
    build, _, _ = world
    with zipfile.ZipFile(build()[0]) as z:
        wheels = sorted(n for n in z.namelist() if n.endswith(".whl"))
        assert wheels == ["aaa-1.0-py3-none-any.whl", "bbb-2.0-py3-none-any.whl", "drishti_lake-0.2-py3-none-any.whl"]
        assert z.read("SHA256SUMS").decode().splitlines() == [f"{hashlib.sha256(z.read(n)).hexdigest()}  {n}" for n in wheels]


def test_a_pin_the_earlier_pack_does_not_cover_is_refused_and_no_zip_is_left(world, tmp_path):
    build, text, _ = world
    text[make_wheels.LOCK] = "bbb==2.1 \\\n    --hash=sha256:0\n"
    with pytest.raises(pl.PlatformError, match=r"bbb==2\.1"):
        build()
    assert not (tmp_path / "out").exists()


def test_a_file_that_is_not_as_the_earlier_sums_say_and_a_missing_pack_are_refused(world):
    build, _, old = world
    pack = next(old.glob("*.zip"))
    with zipfile.ZipFile(pack, "a") as z:
        z.writestr("more-1.0-py3-none-any.whl", "x")
    with pytest.raises(pl.PlatformError, match="not as its SHA256SUMS says: more-1.0"):
        build()
    pack.unlink()
    with pytest.raises(pl.PlatformError, match="it holds 0"):
        build()
