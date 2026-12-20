# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The wheel pins of Drishti (platform_lib.build_pinned_wheel), Lake's and the Drishti API's by the same rules: a tag-form ref builds from the tag; before the tag
exists only a develop set may build from HEAD; the pinned sha256 always decides. Both wheels go into the bundle, the everything zip and the wheel packs.
`uv build` is mocked (it writes a wheel whose bytes name the source tree it was given)."""
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import platform_lib as pl  # noqa: E402

CFG = {"repos": {"drishti": {"repo": "drishti"}, "lake": {"repo": "drishti-lake"}, "api": {"repo": "drishti-api"}}}
REAL_RUN = subprocess.run


def git(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=d, check=True, capture_output=True, text=True).stdout.strip()


def digest(marker):
    return hashlib.sha256(b"wheel:" + marker.encode()).hexdigest()


@pytest.fixture(params=["lake", "api"])
def world(tmp_path, monkeypatch, request):
    """For each product (written here for Lake): parent/drishti-lake with a python/ marker file at commits c1 (tag v0.10.0) and c2 (HEAD); parent/drishti holds the pin (set by pin())."""
    parent = tmp_path / "parent"
    product = request.param
    file, stem = pl.PINNED_WHEELS[product]
    lake, fw = parent / f"drishti-{product}", parent / "drishti"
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
        (out / f"{stem}-0.10.0-py3-none-any.whl").write_bytes(b"wheel:" + (Path(cmd[-3]) / "marker").read_text().encode())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(pl.subprocess, "run", fake_run)

    def pin(text):
        (fw / "lib" / file).write_text(text)
        git(fw, "add", ".")
        git(fw, "commit", "-q", "--allow-empty", "-m", "pin")
        for t in ("v1", "v2.9.11.i_11"):
            git(fw, "tag", "-f", t)

    def advance():
        (lake / "python" / "marker").write_text("two")
        git(lake, "commit", "-qam", "c2")
        return git(lake, "rev-parse", "HEAD")

    return {"parent": parent, "lake": lake, "c1": c1, "pin": pin, "advance": advance, "out": tmp_path / "out", "product": product, "fw": fw}


def build(w, drishti_ref):
    return pl.build_pinned_wheel(CFG, {"drishti": drishti_ref}, w["parent"], w["out"], w["product"])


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


def test_no_pin_file_is_refused_except_the_apis_in_a_drishti_from_before_it(world):
    """Lake's pin is always there. The API's came with tools/sdkwheel.py: without both the Drishti is an older one; with the reader alone its console could not start."""
    (world["fw"] / "README.md").write_text("x")
    git(world["fw"], "add", ".")
    git(world["fw"], "commit", "-q", "-m", "no pin")
    if world["product"] == "lake":
        with pytest.raises(pl.PlatformError, match="lib/lake-wheel.pin not found"):
            build(world, "HEAD")
        return
    assert build(world, "HEAD") is None
    (world["fw"] / "tools").mkdir()
    (world["fw"] / "tools" / "sdkwheel.py").write_text("")
    git(world["fw"], "add", ".")
    git(world["fw"], "commit", "-q", "-m", "reads a pin that is not there")
    with pytest.raises(pl.PlatformError, match="lib/api-wheel.pin not found"):
        build(world, "HEAD")


def test_a_missing_checkout_and_a_wheel_of_another_version_are_refused(world):
    world["pin"](f"ref=v0.10.0\nversion=0.11.0\nsha256={digest('one')}\n")
    with pytest.raises(pl.PlatformError, match=r"-0.10.0-py3-none-any.whl, not the pinned .*-0.11.0-"):
        build(world, "HEAD")
    world["lake"].rename(world["lake"].with_name("elsewhere"))
    with pytest.raises(pl.PlatformError, match="is built from it"):
        build(world, "HEAD")


# ---- what a release carries
@pytest.fixture
def release(tmp_path, monkeypatch):
    """One parent folder with Drishti (both pins), Lake and the API at tag v1, one release row, and the packers."""
    import make_bundle
    parent = tmp_path / "parent"
    for product in ("lake", "api"):
        d = parent / f"drishti-{product}"
        (d / "python").mkdir(parents=True)
        (d / "python" / "marker").write_text(product)
        git(parent, "init", "-q", str(d))
        git(d, "add", ".")
        git(d, "commit", "-q", "-m", "c")
        git(d, "tag", "v1")
    fw = parent / "drishti"
    files = {"drishti-console/requirements.txt": "fastapi\n", "config/compute/locks/python.lock": "", "tools/sdkwheel.py": ""}
    files |= {f"lib/{f}": f"ref=v1\nversion=1.0.0\nsha256={digest(p)}\n" for p, (f, _) in pl.PINNED_WHEELS.items()}

    def commit(change):
        for f, text in change.items():
            (fw / f).parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                (fw / f).unlink()
            else:
                (fw / f).write_text(text)
        git(fw, "add", "-A")
        git(fw, "commit", "-q", "-m", "c")
        git(fw, "tag", "-f", "v1")

    git(parent, "init", "-q", str(fw))
    commit(files)

    def fake_run(cmd, **kw):
        if cmd[:2] == ["uv", "build"]:
            src, out = Path(cmd[3]), Path(cmd[5])
            out.mkdir(parents=True)
            marker = (src / "marker").read_text()
            (out / f"{pl.PINNED_WHEELS[marker][1]}-1.0.0-py3-none-any.whl").write_bytes(b"wheel:" + marker.encode())
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0, "", "") if "pip" in cmd else REAL_RUN(cmd, **kw)

    monkeypatch.setattr(subprocess, "run", fake_run)
    cfg = {"repos": {p: {"repo": f"drishti-{p}" if p != "drishti" else p} for p in ("lake", "api", "drishti")}, "releases": {"r1": {"lake": "v1", "api": "v1", "drishti": "v1"}}, "mirror": ["drishti-platform"], "extras": {}}
    monkeypatch.setattr(pl, "refs_for", lambda c, r, d: dict(c["releases"][r]))
    return {"cfg": cfg, "parent": parent, "out": tmp_path / "out", "commit": commit, "bundle": make_bundle}


BOTH = {"drishti/lib/wheels/drishti_lake-1.0.0-py3-none-any.whl": b"wheel:lake", "drishti/lib/wheels/drishti_client-1.0.0-py3-none-any.whl": b"wheel:api"}


def wheels_in(path):
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith(".whl")]
        sums = z.read("SHA-256SUMS" if "SHA-256SUMS" in z.namelist() else "SHA256SUMS").decode()
        assert all(f"{hashlib.sha256(z.read(n)).hexdigest()}  {n}" in sums for n in names)
        return {n: z.read(n) for n in names}


def everything(r, monkeypatch):
    import bundle_everything
    monkeypatch.setattr(bundle_everything, "release_yaml", lambda *a: "")
    monkeypatch.setattr(bundle_everything.page, "page", lambda *a: "")
    monkeypatch.setattr(bundle_everything.page, "local_docs", lambda *a: {})
    monkeypatch.setattr(pl, "pinned", lambda c, rel: [{"key": p, "repo": s["repo"], "ref": "v1", "kind": "framework"} for p, s in c["repos"].items()])
    return bundle_everything.build(r["cfg"], "r1", r["parent"], r["out"])


def test_the_bundle_the_everything_zip_and_the_wheel_pack_carry_both_wheels(release, monkeypatch):
    import make_wheels
    r = release
    assert wheels_in(r["bundle"].build(r["cfg"], "r1", r["parent"], r["out"])) == BOTH
    assert wheels_in(everything(r, monkeypatch)) == BOTH
    pack = make_wheels.build(r["cfg"], "r1", r["parent"], r["out"], ["linux-x64"], "3.13")[0]
    assert wheels_in(pack) == {n.rsplit("/", 1)[1]: b for n, b in BOTH.items()}
    with zipfile.ZipFile(pack) as z:
        assert "drishti_lake==1.0.0 drishti_client==1.0.0" in z.read("README.txt").decode() or "drishti_client==1.0.0 drishti_lake==1.0.0" in z.read("README.txt").decode()


@pytest.mark.parametrize("product", ["lake", "api"])
def test_a_wheel_that_is_not_the_pinned_one_or_has_no_pin_leaves_no_zip(release, monkeypatch, product):
    import make_wheels
    r, pin = release, "lib/" + pl.PINNED_WHEELS[product][0]
    for text, word in ((f"ref=v1\nversion=1.0.0\nsha256={digest('other')}\n", "not the one Drishti pins"), (None, f"{pin} not found")):
        r["commit"]({pin: text})
        for pack in (lambda: r["bundle"].build(r["cfg"], "r1", r["parent"], r["out"]), lambda: everything(r, monkeypatch),
                     lambda: make_wheels.build(r["cfg"], "r1", r["parent"], r["out"], ["linux-x64"], "3.13")):
            with pytest.raises(pl.PlatformError, match=word):
                pack()
        assert not list(r["out"].glob("*.zip"))


def test_an_older_release_without_the_api_pin_still_packs_with_lakes_wheel_alone(release, monkeypatch):
    r = release
    r["commit"]({"lib/api-wheel.pin": None, "tools/sdkwheel.py": None})
    del r["cfg"]["releases"]["r1"]["api"]
    lake = {n: b for n, b in BOTH.items() if "lake" in n}
    assert wheels_in(r["bundle"].build(r["cfg"], "r1", r["parent"], r["out"])) == lake and wheels_in(everything(r, monkeypatch)) == lake


def test_drill_ready_wheel_pins_row_needs_ref_equal_v_plus_version_for_both(tmp_path):
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "drill"))
    import drill_ready
    (tmp_path / "drishti" / "lib").mkdir(parents=True)
    for r in ("lake", "api"):
        (tmp_path / f"drishti-{r}" / "java").mkdir(parents=True)
        (tmp_path / f"drishti-{r}" / "java" / "pom.xml").write_text("<project><version>0.10.0</version></project>")

    def row(product, ref, release):
        for p, (file, _) in pl.PINNED_WHEELS.items():
            (tmp_path / "drishti" / "lib" / file).write_text(f"ref={ref if p == product else 'v0.10.0'}\nversion=0.10.0\nsha256=ab\n")
        return drill_ready.wheel_pins(SimpleNamespace(fw=tmp_path / "drishti", src=tmp_path, release=release, heads={}))[0]

    for p in ("lake", "api"):
        assert row(p, "v0.10.0", True) == "PASS"
        assert row(p, "0.10.0", True) == "FAIL" and row(p, "v0.9.1", True) == "FAIL" and row(p, "ab" * 20, True) == "FAIL"
        assert row(p, "ab" * 20, False) == "PASS"
    (tmp_path / "drishti" / "lib" / "api-wheel.pin").unlink()
    assert drill_ready.wheel_pins(SimpleNamespace(fw=tmp_path / "drishti", src=tmp_path, release=True, heads={}))[0] == "FAIL"
