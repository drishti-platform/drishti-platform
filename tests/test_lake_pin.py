# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The Lake wheel pin (platform_lib.build_lake_wheel): a tag-form ref builds from the tag; before the tag exists only a develop set may build from the
Lake HEAD; the pinned sha256 always decides. `uv build` is mocked (it writes a wheel whose bytes name the source tree it was given)."""
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import platform_lib as pl  # noqa: E402

CFG = {"repos": {"drishti": {"repo": "drishti"}, "lake": {"repo": "drishti-lake"}}}
REAL_RUN = subprocess.run


def git(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=d, check=True, capture_output=True, text=True).stdout.strip()


def digest(marker):
    return hashlib.sha256(b"wheel:" + marker.encode()).hexdigest()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """parent/drishti-lake with a python/ marker file at commits c1 (tag v0.10.0) and c2 (HEAD); parent/drishti holds the pin (set by pin())."""
    parent = tmp_path / "parent"
    lake, fw = parent / "drishti-lake", parent / "drishti"
    for d in (lake / "python", fw / "lib"):
        d.mkdir(parents=True)
    git(lake, "init", "-q")
    (lake / "python" / "marker").write_text("one")
    git(lake, "add", ".")
    git(lake, "commit", "-q", "-m", "c1")
    c1 = git(lake, "rev-parse", "HEAD")
    git(fw, "init", "-q")

    def fake_run(cmd, **kw):
        if cmd[0] != "uv":
            return REAL_RUN(cmd, **kw)
        out = Path(cmd[cmd.index("--out-dir") + 1])
        out.mkdir(parents=True)
        (out / "drishti_lake-0.10.0-py3-none-any.whl").write_bytes(b"wheel:" + (Path(cmd[-3]) / "marker").read_text().encode())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(pl.subprocess, "run", fake_run)

    def pin(text):
        (fw / "lib" / "lake-wheel.pin").write_text(text)
        git(fw, "add", ".")
        git(fw, "commit", "-q", "--allow-empty", "-m", "pin")
        for t in ("v1", "v2.9.11.i_11"):
            git(fw, "tag", "-f", t)

    def advance():
        (lake / "python" / "marker").write_text("two")
        git(lake, "commit", "-qam", "c2")
        return git(lake, "rev-parse", "HEAD")

    return {"parent": parent, "lake": lake, "c1": c1, "pin": pin, "advance": advance, "out": tmp_path / "out"}


def build(w, drishti_ref):
    return pl.build_lake_wheel(CFG, {"drishti": drishti_ref}, w["parent"], w["out"])


def test_tag_present_builds_from_the_tag_even_when_head_has_moved(world):
    git(world["lake"], "tag", "v0.10.0")
    world["advance"]()
    world["pin"](f"ref=v0.10.0\nversion=0.10.0\nsha256={digest('one')}\n")
    assert build(world, "v1").read_bytes() == b"wheel:one"          # a release caller; HEAD is "two"


def test_tag_absent_develop_set_builds_from_head_when_sha_matches(world, capsys):
    world["pin"](f"ref=v0.10.0\nversion=0.10.0\nsha256={digest('one')}\n")
    assert build(world, "HEAD").read_bytes() == b"wheel:one"
    assert f"built from HEAD {world['c1'][:10]}; tag v0.10.0 not cut yet" in capsys.readouterr().out


def test_tag_absent_develop_set_wrong_sha_is_refused_naming_the_head(world):
    world["advance"]()
    world["pin"](f"ref=v0.10.0\nversion=0.10.0\nsha256={digest('one')}\n")
    with pytest.raises(pl.PlatformError, match=r"built from HEAD .*tag v0.10.0 not cut yet.*not the one Drishti pins"):
        build(world, "HEAD")


def test_tag_absent_release_caller_is_refused(world):
    world["pin"](f"ref=v0.10.0\nversion=0.10.0\nsha256={digest('one')}\n")
    with pytest.raises(pl.PlatformError, match="tag or not at all"):
        build(world, "v2.9.11.i_11")


def test_commit_form_ref_absent_is_refused_even_for_a_develop_set(world):
    world["pin"](f"ref={'ab' * 20}\nversion=0.10.0\nsha256={digest('one')}\n")
    with pytest.raises(pl.PlatformError, match="does not exist"):
        build(world, "HEAD")


@pytest.mark.parametrize("text", ["version=0.10.0\nsha256=ab\n", "ref=v0.10.0\nsha256=ab\n", "ref=v0.10.0\nversion=0.10.0\n"])
def test_a_pin_lacking_ref_version_or_sha256_is_a_platform_error(world, text):
    world["pin"](text)
    with pytest.raises(pl.PlatformError, match="never built unchecked"):
        build(world, "HEAD")


def test_drill_ready_release_lake_pin_row_needs_ref_equal_v_plus_version(tmp_path):
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "drill"))
    import drill_ready
    (tmp_path / "drishti" / "lib").mkdir(parents=True)
    (tmp_path / "drishti-lake" / "java").mkdir(parents=True)
    (tmp_path / "drishti-lake" / "java" / "pom.xml").write_text("<project><version>0.10.0</version></project>")

    def row(ref, release):
        (tmp_path / "drishti" / "lib" / "lake-wheel.pin").write_text(f"ref={ref}\nversion=0.10.0\nsha256=ab\n")
        return drill_ready.lake_pin(SimpleNamespace(fw=tmp_path / "drishti", src=tmp_path, release=release, heads={}))[0]

    assert row("v0.10.0", True) == "PASS"
    assert row("0.10.0", True) == "FAIL" and row("v0.9.1", True) == "FAIL" and row("ab" * 20, True) == "FAIL"
    assert row("ab" * 20, False) == "PASS"
