# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/wave0.py on small repositories: clones at the cut's commits, a third-party seed, the pinned wheels; every refusal comes before anything is made."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import wave0  # noqa: E402

WHEELS = {"api": b"client", "lake": b"lake"}

# a stand-in for Maven: notes its arguments and installs one artefact of the checkout's group; red when the folder says so
MVNW = """#!/bin/sh
for a in "$@"; do case "$a" in -Dmaven.repo.local=*) m2=${a#*=};; esac; done
g=$(basename "$(dirname "$PWD")"); g=${g#drishti-}
echo "$g $*" >> "$m2/calls.txt"
[ ! -e "$m2/red" ] || { echo "[ERROR] no artifact com.example:x"; exit 1; }
mkdir -p "$m2/com/ash/drishtiplatform/$g/$g-bom/1.3.0"
"""


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def stamp(home, commit, **more):
    """What the framework's build leaves beside the jar."""
    jar = home / "lib" / wave0.jar_stamp.JAR
    jar.write_bytes(b"jar")
    wave0.jar_stamp.stamp_of(jar).write_text(json.dumps({"commit": commit, "clean": True, "sha256": hashlib.sha256(b"jar").hexdigest(), **more}))


@pytest.fixture
def lab(tmp_path, monkeypatch):
    src, lines = tmp_path / "src", ["# the cut"]
    for r in wave0.pf.CHECKOUTS:
        name = wave0.LINK if r == wave0.ENGINES else r
        d = src / name
        (d / "lib").mkdir(parents=True)
        (d / "f.txt").write_text(r)
        (d / ".gitignore").write_text("lib/wheels/\n")
        if r in ("drishti-tools", "drishti-rachana"):
            (d / "java").mkdir()
            (d / "java" / "pom.xml").write_text('<project xmlns="http://maven.apache.org/POM/4.0.0"><version>1.3.0</version></project>')
            (d / "java" / "mvnw").write_text(MVNW)
            (d / "java" / "mvnw").chmod(0o755)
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
    stamp(src / "drishti", lines[1 + wave0.pf.CHECKOUTS.index("drishti")].split()[3])
    env = {"DRILL_ROOT": str(tmp_path / "drill"), "DRISHTI_LOCAL_MAVEN_REPO": str(tmp_path / "m2"), "DRILL_WAVE0_M2": str(tmp_path / "m2"),
           "DRILL_LOG_DIR": str(tmp_path / "logs"), "DRISHTI_PYTHON": "/the/test/python", "PATH": "/usr/bin:/bin", "DRILL_TOOLS_PRINT": "tool java 25"}
    monkeypatch.setattr(wave0.pf, "load_env", lambda release, environ=None: (env, ""))
    monkeypatch.setattr(wave0.pf, "main", lambda argv=None: 0)
    monkeypatch.setattr(wave0, "static_gate", lambda env, jar: 0)                                  # its own tests: test_static_gate.py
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
    assert (lab / "m2/org/x/1/x-1.jar").is_file() and (lab / "m2/com/ash/other/1/o.jar").is_file()
    assert sorted(d.name for d in (lab / "m2/com/ash/drishtiplatform").iterdir()) == ["rachana", "tools"]          # both built here, nothing of ours from the seed
    calls = (lab / "m2/calls.txt").read_text().splitlines()
    assert [c.split()[0] for c in calls] == ["tools", "rachana"] and all(" -o " in c and "-DskipTests" in c for c in calls) and "-Dpython3=/the/test/python" in calls[1]
    assert (root / "drishti/lib/wheels/drishti_lake-1.0.0-py3-none-any.whl").read_bytes() == b"lake"
    import legkeys
    legkeys.reset()
    assert (lab / "m2/leg-keys/wave0.key").read_text().strip() == legkeys.key_of("wave0", wave0.pf.load_env("t1")[0])[0]      # wave 0 is a keyed producer
    capsys.readouterr()
    assert run(lab) == 0 and capsys.readouterr().out.count("is there") == len(wave0.pf.CHECKOUTS)


def spoil_clone(lab):
    (lab / "drill/drishti").mkdir(parents=True)


def spoil_m2(lab):
    (lab / "m2/com/ash/drishtiplatform/lake").mkdir(parents=True)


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


def test_a_library_that_does_not_build_stops_wave0_with_mavens_own_line(lab, capsys):
    (lab / "m2").mkdir()
    (lab / "m2/red").write_text("")
    assert run(lab) == 1
    err = capsys.readouterr().err
    assert "drishti-tools does not build" in err and "no artifact com.example:x" in err
    (lab / "m2/red").unlink()
    assert run(lab) == 0                                                                     # the same command goes on


def test_another_version_of_tools_in_the_drills_repository_stops_wave0(lab, capsys):
    (lab / "m2/com/ash/drishtiplatform/tools/tools-bom/1.2.0").mkdir(parents=True)
    assert run(lab) == 1 and "1.2.0 beside 1.3.0" in capsys.readouterr().err


def test_the_compile_proof_runs_leg_libs_without_tests_and_the_chain_never_does():
    leg, chain = ((ROOT / "drill" / f).read_text() for f in ("legs/libs.sh", "chain.sh"))
    assert '[ "${DRILL_LIBS_COMPILE:-0}" = 1 ] && NT="-DskipTests -DskipITs"' in leg and "clean install $NT $X" in leg
    assert "unset DRILL_LIBS_COMPILE" in chain


def test_a_jar_of_another_commit_or_of_a_changed_tree_or_without_its_file_stops_wave0(lab, capsys):
    home = lab / "src" / "drishti"
    at = wave0.jar_stamp.stamp_of(home / "lib" / wave0.jar_stamp.JAR)
    good = json.loads(at.read_text())["commit"]
    for spoil, word in ((lambda: stamp(home, "1" * 40), "was built from 111111111111"), (lambda: stamp(home, good, clean=False), "with changes"), (at.unlink, "does not say")):
        spoil()
        assert run(lab, "--dry-run") == 1 and word in capsys.readouterr().err
    assert not (lab / "drill").exists()


def test_a_drill_in_stages_starts_without_the_server_jar_and_the_gate_is_owed(lab, capsys):
    wave0.jar_stamp.stamp_of(lab / "src" / "drishti" / "lib" / wave0.jar_stamp.JAR).unlink()
    assert run(lab) == 1 and not (lab / "drill").exists()
    wave0.pf.load_env("t1")[0]["DRILL_STATE"] = str(lab / "state")
    assert run(lab, "--gate-later") == 0 and "static gate later" in capsys.readouterr().out
