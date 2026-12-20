# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""No step of this repository asks a package index for one of Drishti's own names: that would publish the name, and whoever registers it there gets his code installed. Our wheels are
installed from their files; what reads a requirements file that names them says --no-index, or has the files in the same command."""
import re
import subprocess
from pathlib import Path

import pytest

import make_wheels
import platform_lib as pl

ROOT = Path(__file__).resolve().parents[1]
INSTALL = re.compile(r"\bpip3?[\"', ]+(?:install|download|wheel)\b|\buv[\"', ]+(?:pip|tool|add)\b|--with[\"', =]|\buvx\b|\bnpx\b|\b(?:npm|pnpm|yarn)[\"', ]+(?:install|i|add|exec|dlx)\b")
OURS = re.compile(r"(?<![\w./\\\\<>{-])drishti[-_][a-z][\w-]*(?![\w./\\\\-]*\.(?:whl|tgz|zip))|-r[\"', ]+\S*requirements[\w-]*\.txt", re.I)


def asks_for_ours(line: str) -> bool:
    m = INSTALL.search(line)
    return bool(m) and "--no-index" not in line and "--offline" not in line and bool(OURS.search(line[m.start():]))


@pytest.mark.parametrize("line,bad", [
    ("python -m pip install drishti-lake==0.11.0", True), ("pip install -r requirements.txt", True), ('["uv", "run", "--with", "drishti_client"]', True),
    ("pip install 'drishti-rachana[v8]'", True), ("npx drishti-rachana check", True), ("pip install --find-links lib/wheels -r ../drishti-console/requirements.txt", True),
    ("pip install --no-index --find-links w -r requirements.txt", False), ("pip install --no-index --no-deps lib/wheels/drishti_lake-0.11.0-py3-none-any.whl", False),
    ("pip install lib/wheels/drishti_lake-0.11.0-py3-none-any.whl", False), ("pip install pytest", False), ("npm install ./drishti-rachana-1.10.0.tgz", False),
    ("the drishti-lake wheel is built by cut.py", False)])
def test_the_rule(line, bad):
    assert asks_for_ours(line) is bad


def test_no_line_of_the_repository_asks_an_index_for_our_names():
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
    found = []
    for f in files:
        if not f or f.startswith("tests/") or Path(f).suffix in (".pdf", ".png", ".svg", ".ico") or not (ROOT / f).is_file():
            continue
        text = re.sub(r"\\\n\s*", " ", (ROOT / f).read_text(encoding="utf-8", errors="replace"))          # a command over several lines is one line
        found += [f"{f}: {x.strip()[:160]}" for x in text.splitlines() if asks_for_ours(x)]
    assert found == []


def test_the_wheel_pack_gives_pip_our_wheels_as_files_or_refuses(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(make_wheels, "pip_command", lambda: ["pip"])
    monkeypatch.setattr(make_wheels.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    req = tmp_path / "requirements.txt"
    req.write_text("fastapi>=0.1\ndrishti-lake==0.11.0\ndrishti_client==1.0.0\n")
    both = [str(tmp_path / "drishti_lake-0.11.0-py3-none-any.whl"), str(tmp_path / "drishti_client-1.0.0-py3-none-any.whl")]
    make_wheels.pip_download([*both, "-r", str(req)], tmp_path, "linux-x64", "3.13")
    assert len(calls) == 1 and set(both) <= set(calls[0])
    for args in ([both[0], "-r", str(req)], ["drishti-lake==0.11.0"]):
        with pytest.raises(pl.PlatformError, match="would ask the package index"):
            make_wheels.pip_download(args, tmp_path, "linux-x64", "3.13")
    assert len(calls) == 1
