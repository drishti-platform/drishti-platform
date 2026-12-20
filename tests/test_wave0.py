# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/wave0.py on small repositories: clones at the cut's commits, a third-party seed, the pinned wheels; every refusal comes before anything is made."""
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import wave0  # noqa: E402

WHEELS = {"api": b"client", "lake": b"lake"}


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    src, lines = tmp_path / "src", ["# the cut"]
    for r in wave0.pf.CHECKOUTS:
        name = wave0.LINK if r == wave0.ENGINES else r
        d = src / name
        (d / "lib").mkdir(parents=True)
        (d / "f.txt").write_text(r)
        (d / ".gitignore").write_text("lib/wheels/\n")
        if r == "drishti":
            for k, data in WHEELS.items():
                (d / "lib" / f"{k}-wheel.pin").write_text(f"# pin\nversion=1.0.0\nsha256={hashlib.sha256(data).hexdigest()}\n")
        git(src.parent, "init", "-q", str(d))
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "cut")
        git(d, "remote", "add", "origin", f"https://example.invalid/{name}.git")
        lines.append(f"{name} {name} i12/cut {git(d, 'rev-parse', 'HEAD')} 1.0.0")
        (d / "f.txt").write_text("later")
        git(d, "commit", "-qam", "after the cut")
    w = src / "drishti" / "lib" / "wheels"
    w.mkdir()
    (w / "drishti_client-1.0.0-py3-none-any.whl").write_bytes(WHEELS["api"])
    (w / "drishti_lake-1.0.0-py3-none-any.whl").write_bytes(WHEELS["lake"])
    for f in ("org/x/1/x-1.jar", "com/ash/drishtiplatform/lake/1/lake-1.jar", "com/ash/other/1/o.jar"):
        (tmp_path / "seed" / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "seed" / f).write_text(f)
    (tmp_path / "shas.txt").write_text("\n".join(lines) + "\n")
    env = {"DRILL_ROOT": str(tmp_path / "drill"), "DRISHTI_LOCAL_MAVEN_REPO": str(tmp_path / "m2")}
    monkeypatch.setattr(wave0.pf, "load_env", lambda release, environ=None: (env, ""))
    monkeypatch.setattr(wave0.pf, "main", lambda argv=None: 0)
    return tmp_path


def run(lab, *more):
    return wave0.main(["--release", "t1", "--shas", str(lab / "shas.txt"), "--from", str(lab / "src"), "--m2-seed", str(lab / "seed"), *more])


def test_wave0_makes_the_clones_the_link_the_seed_and_the_wheels_and_goes_on_after_a_stop(lab, capsys):
    assert run(lab, "--dry-run") == 0 and not (lab / "drill").exists() and not (lab / "m2").exists()
    assert run(lab) == 0
    root = lab / "drill"
    for r in wave0.pf.CHECKOUTS:
        assert (root / r / "f.txt").read_text() == r and not git(root / r, "branch", "--show-current"), r
        assert git(root / r, "remote", "get-url", "origin").startswith("https://example.invalid/")
    assert (root / wave0.LINK).resolve() == root / wave0.ENGINES
    assert (lab / "m2/org/x/1/x-1.jar").is_file() and (lab / "m2/com/ash/other/1/o.jar").is_file() and not (lab / "m2/com/ash/drishtiplatform").exists()
    assert (root / "drishti/lib/wheels/drishti_lake-1.0.0-py3-none-any.whl").read_bytes() == b"lake"
    capsys.readouterr()
    assert run(lab) == 0 and capsys.readouterr().out.count("is there") == len(wave0.pf.CHECKOUTS)


def spoil_clone(lab):
    (lab / "drill/drishti").mkdir(parents=True)


def spoil_m2(lab):
    (lab / "m2/com/ash/drishtiplatform").mkdir(parents=True)


def spoil_wheel(lab):
    (lab / "src/drishti/lib/wheels/drishti_lake-1.0.0-py3-none-any.whl").write_bytes(b"other")


def spoil_line(lab):
    f = lab / "shas.txt"
    f.write_text("\n".join(f.read_text().splitlines()[:-1]))


def spoil_commit(lab):
    f = lab / "shas.txt"
    f.write_text(f.read_text().replace(git(lab / "src/drishti-math", "rev-parse", "HEAD~1"), "0" * 40))


@pytest.mark.parametrize("spoil,word", [(spoil_clone, "is in the way"), (spoil_m2, "would hide the drill's own"), (spoil_wheel, "is not the file that lib/lake-wheel.pin"),
                                        (spoil_line, "has no line for"), (spoil_commit, "does not hold the commit")])
def test_what_is_wrong_stops_wave0_before_anything_is_made(lab, capsys, spoil, word):
    spoil(lab)
    assert run(lab) == 1 and word in capsys.readouterr().err
    assert not (lab / "drill" / "drishti-tools").exists() and not (lab / "m2" / "org").exists()
