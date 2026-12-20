# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""check_packages.py: a package bound to another server jar is refused, also when the version is the same."""
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_packages as cp  # noqa: E402


def _jar(path, time, version="2.9.11.i12"):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr(cp.BUILD_INFO, f"#x\nbuild.time={time.replace(':', chr(92) + ':')}\nbuild.version={version}\n")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"BOOT-INF/lib/drishti-server-{version}.jar", inner.getvalue())
        z.writestr("BOOT-INF/lib/drishti-common-1.jar", b"")
    return path


def _dmod(path, build=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("module.yaml", "id: x\n" + (f"kernel-build: '{build}'\n" if build else ""))
    return path


def test_a_package_of_another_jar_is_refused_by_name(tmp_path, capsys):
    jar = _jar(tmp_path / "exec.jar", "2026-12-20T04:32:41.683Z")
    d = tmp_path / "dmod"
    d.mkdir()
    _dmod(d / "free.dmod")
    _dmod(d / "bound.dmod", "2.9.11.i12+2026-12-20T04:32:41.683Z")
    assert cp.main(["--jar", str(jar), str(d)]) == 0
    assert "2 packages, 1 bound to one build, 0 to another" in capsys.readouterr().out
    _dmod(d / "old.dmod", "2.9.11.i12+2026-12-19T23:00:00Z")
    assert cp.main(["--jar", str(jar), str(d)]) == 1
    assert "old.dmod is packed for 2.9.11.i12+2026-12-19T23:00:00Z" in capsys.readouterr().out


def test_no_package_and_no_server_jar_are_refused(tmp_path):
    jar = _jar(tmp_path / "exec.jar", "2026-12-20T04:32:41.683Z")
    assert cp.main(["--jar", str(jar), str(tmp_path)]) == 1
    other = tmp_path / "other.jar"
    zipfile.ZipFile(other, "w").close()
    with pytest.raises(SystemExit, match="not a server's exec jar"):
        cp.jar_build(other)
