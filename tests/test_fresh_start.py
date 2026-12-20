# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The fresh start (drill/fresh_start.py): what it unpacks and copies, what its sandbox shows, and that a failed step stops what was started."""
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "drill"))
import fresh_start as F  # noqa: E402

needs_bwrap = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap (bwrap) is not installed")


def make_zip(path, files, spoil=None):
    with zipfile.ZipFile(path, "w") as z:
        for n, (data, mode) in files.items():
            i = zipfile.ZipInfo(n)
            i.external_attr = mode << 16
            z.writestr(i, data)
        z.writestr("SHA-256SUMS", "".join(f"{hashlib.sha256(b'other' if n == spoil else d).hexdigest()}  {n}\n" for n, (d, _) in files.items()))
    return path


def seed(tmp_path):
    for f in ("org/x/x.jar", "com/other/o.jar", "com/ash/drishtiplatform/ours.jar"):
        (tmp_path / "seed" / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "seed" / f).write_text("x")
    return tmp_path / "seed"


def args(tmp_path, *more):
    z = tmp_path / "e.zip"
    if not z.exists():
        make_zip(z, {"build_all.py": (b"print('hello')", 0o644), "drishti/mvnw": (b"#!/bin/sh\n", 0o755)})
    return ["--zip", str(z), "--work", str(tmp_path / "work"), "--m2-seed", str(seed(tmp_path)), "--python", sys.executable, "--java-home", "/usr/lib/jvm/x", "--maven-dist", str(tmp_path / "none"), *more]


def test_the_folder_holds_the_zip_with_its_modes_and_third_party_maven_files_only(tmp_path):
    assert F.main(args(tmp_path, "--prepare-only")) == 0
    home = tmp_path / "work" / "home"
    assert (home / F.UNPACKED / "drishti" / "mvnw").stat().st_mode & 0o777 == 0o755
    m2 = home / ".m2" / "repository"
    assert (m2 / "org/x/x.jar").is_file() and (m2 / "com/other/o.jar").is_file() and not (m2 / "com" / "ash").exists()


def test_a_used_folder_the_owner_s_ports_and_a_changed_zip_are_refused(tmp_path, capsys):
    assert F.main(args(tmp_path, "--prepare-only", "--server-port", "18480")) == 1 and "ports" in capsys.readouterr().out
    assert F.main(args(tmp_path, "--prepare-only")) == 0
    assert F.main(args(tmp_path, "--prepare-only")) == 1 and "not empty" in capsys.readouterr().out
    bad = make_zip(tmp_path / "bad.zip", {"a.txt": (b"a", 0o644)}, spoil="a.txt")
    with pytest.raises(F.Stop, match="SHA-256SUMS"):
        F.unpack(bad, tmp_path / "out")
    with pytest.raises(F.Stop, match="outside its folder"):
        F.unpack(make_zip(tmp_path / "up.zip", {"../a.txt": (b"a", 0o644)}), tmp_path / "out")


@needs_bwrap
def test_the_sandbox_shows_the_rehearsal_s_home_only_no_network_and_no_variable_of_the_caller(tmp_path, monkeypatch):
    monkeypatch.setenv("DRISHTI_API_HOME", "/somewhere")
    a = F.argparse.Namespace(python=Path(sys.executable), java_home=Path("/usr/lib/jvm/x"), server_port=28480, console_port=27480)
    home = tmp_path / "home"
    (home / "tmp").mkdir(parents=True)
    probe = "import os,socket; print(sorted(os.listdir(os.path.expanduser('~')))); print(sorted(k for k in os.environ if k.startswith('DRISHTI_'))); print([n for _, n in socket.if_nameindex()])"
    (home / "fresh_start.py").write_text(probe)
    out = subprocess.run(F.sandbox(a, home, []), capture_output=True, text=True, check=True).stdout.splitlines()
    shown = eval(out[0])
    assert {"fresh_start.py", "tmp"} <= set(shown) and not {"drishti-envs", ".m2", ".ssh", "Downloads"} & set(shown)
    assert eval(out[1]) == ["DRISHTI_CONSOLE_PORT", "DRISHTI_ENVS", "DRISHTI_PORT"] and eval(out[2]) == ["lo"]


def test_a_failed_step_is_told_and_what_runs_is_stopped(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "logs").mkdir()
    (tmp_path / F.UNPACKED / "drishti").mkdir(parents=True)

    def framework(r):
        r.up = ([sys.executable, "-c", "print('stopped it')"], {})
        r.step("start", [sys.executable, "-c", "import sys; print('no jar'); sys.exit(3)"], tmp_path)

    monkeypatch.setattr(F.Run, "framework", framework)
    assert F.main(["--inside", "--server-port", "28480", "--console-port", "27480"]) == 1
    out = capsys.readouterr().out
    assert "start failed (rc 3)" in out and "no jar" in out
    assert "stopped it" in (tmp_path / "logs" / "stop-after-failure.log").read_text()
    with pytest.raises(F.Stop):
        F.Run(1, 2).step("quiet", [sys.executable, "-c", "print('PASS kernel only')"], tmp_path, want="VaR 99%")
