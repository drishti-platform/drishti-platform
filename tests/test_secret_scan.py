# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The history secret scan: a seeded secret reddens, in a file deleted since too, and its value is never printed."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("secret_scan", ROOT / "drill" / "guards" / "secret_scan.py")
secret_scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secret_scan)

# put together at run time: no line of this file is itself a finding
TOKEN = "ghp_" + "Ab3" * 12
AWS = "AKIA" + "Q7" * 8
PASSWORD = "Zq9" + "mVx2Lp8Rt4"
KEY_BODY = "MIIEvQIBADANBg" + "kqhkiG9w0BAQEFAASC" * 3


def git(repo: Path, *a: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *a], check=True, capture_output=True)


def commit(repo: Path, files: dict[str, str | None], message: str = "c") -> None:
    for name, text in files.items():
        at = repo / name
        if text is None:
            at.unlink()
        else:
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message, "--allow-empty")


def fresh(tmp_path: Path) -> Path:
    repo = tmp_path / "sample"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    commit(repo, {"readme.txt": "nothing here\npassword: ${PASSWORD}\n"})
    return repo


def test_a_clean_history_passes(tmp_path, capsys):
    assert secret_scan.main(["--repo", str(fresh(tmp_path))]) == 0
    assert "0 finding(s)" in capsys.readouterr().out


def test_seeded_secrets_redden_in_deleted_files_and_are_never_printed(tmp_path, capsys):
    repo = fresh(tmp_path)
    commit(repo, {"gone.py": f't = "{TOKEN}"\n', "site.yaml": f"db:\n  password: {PASSWORD}\n",
                  "k.txt": "-----BEGIN " + f"PRIVATE KEY-----\n{KEY_BODY}\n", "secrets.env": "A=1\n"})
    commit(repo, {"gone.py": None}, f"the key was {AWS}")
    assert secret_scan.main(["--repo", str(repo)]) == 1
    out = capsys.readouterr()
    for value in (TOKEN, AWS, PASSWORD, KEY_BODY):
        assert value not in out.out + out.err
    lines = {tuple(x.split("\t")[i] for i in (2, 3, 4, 5)) for x in out.out.splitlines() if "\t" in x}
    assert ("gone.py", "1", "github-token", "history only") in lines
    assert ("site.yaml", "2", "password-literal", "at HEAD") in lines
    assert ("k.txt", "1", "private-key-block", "at HEAD") in lines
    assert ("<commit-message>", "1", "aws-access-key-id", "history only") in lines
    assert ("secrets.env", "0", "file-secrets-env", "at HEAD") in lines


def test_an_accepted_line_passes_and_the_same_value_elsewhere_does_not(tmp_path):
    repo = fresh(tmp_path)
    commit(repo, {"a.yaml": f"password: {PASSWORD}\n"})
    (found,) = secret_scan.scan(repo, ["--all"])
    known = tmp_path / "accepted.tsv"
    known.write_text(f"sample\t{found[0][:10]}\ta.yaml\t1\tpassword-literal\tread\n")
    assert secret_scan.main(["--repo", str(repo), "--accepted", str(known)]) == 0
    commit(repo, {"b.yaml": f"password: {PASSWORD}\n"})
    assert secret_scan.main(["--repo", str(repo), "--accepted", str(known)]) == 1


def test_since_judges_the_new_commits_only(tmp_path):
    repo = fresh(tmp_path)
    commit(repo, {"a.py": f't = "{TOKEN}"\n'})
    git(repo, "tag", "base")
    commit(repo, {"b.txt": "fine\n"})
    assert secret_scan.main(["--repo", str(repo), "--since", "base"]) == 0
    assert secret_scan.main(["--repo", str(repo), "--since", "no-such-ref"]) == 2


def test_advisory_findings_do_not_fail(tmp_path, capsys):
    repo = fresh(tmp_path)
    commit(repo, {"drill.env": "B=1\n", "c.yaml": "password: changeme\n"})
    assert secret_scan.main(["--repo", str(repo)]) == 0
    assert "2 advisory" in capsys.readouterr().out
