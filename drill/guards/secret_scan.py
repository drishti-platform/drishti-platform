#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Secrets in a repository's history: every added line, commit message and file name, a file deleted since included. Nothing is changed and no
matched text is ever printed, written or logged: a finding is its repository, commit, path, line, rule and whether the file is still at HEAD.

    python3 drill/guards/secret_scan.py --repo <checkout or mirror clone> [--repo ...]    the whole history of every ref
    python3 drill/guards/secret_scan.py --repo <checkout> --since origin/main             the commits REF..HEAD only (the gate row)

The token shapes are the ones the evidence check refuses (evidence_check.SECRETS), not a second copy; the rest are history's own. A finding that
was read and found harmless is listed in secret_accepted.tsv by commit, path, line and rule (a commit never changes; history is never
rewritten). Advisory rules (demo passwords, a key header with no key, an environment file's name) are counted and never fail.
Exit 0 clean, 1 findings (rotate the secret first, then accept the line), 2 cannot run."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import evidence_check  # noqa: E402

ACCEPTED = HERE / "secret_accepted.tsv"
ADVISORY = {"url-password-demo", "password-literal-demo", "private-key-header-only", "file-dotenv"}


def _rx(pattern: str, flags: int = 0) -> re.Pattern:
    return re.compile(pattern.encode(), flags)


def _shared() -> list[tuple[str, re.Pattern]]:
    """The evidence check's single-line token shapes under this guard's rule names (its key block needs a whole file: read line by line below)."""
    names = ((b"sk-ant", "anthropic-key"), (b"github_pat", "github-token"), (b"AKIA", "aws-access-key-id"))
    return [(next((n for mark, n in names if mark in p.pattern), "session-token"), p) for _, p in evidence_check.SECRETS if b"PRIVATE KEY" not in p.pattern]


_B = r"(?<![A-Za-z0-9_\-])"
RULES = _shared() + [
    ("aws-secret-key", _rx(r'aws_?secret_?access_?key["\']?\s*[=:]\s*["\']?[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])', re.I)),
    ("gcp-api-key", _rx(_B + r"AIza[0-9A-Za-z_\-]{35}")),
    ("gcp-oauth-token", _rx(_B + r"ya29\.[0-9A-Za-z_\-]{30,}")),
    ("gcp-service-account", _rx(r'"type"\s*:\s*"service_account"')),
    ("slack-token", _rx(_B + r"xox[abposr]-[0-9A-Za-z\-]{10,}")),
    ("slack-webhook", _rx(r"hooks\.slack\.com/services/T[A-Z0-9]{6,}/B[A-Z0-9]{6,}/[A-Za-z0-9]{18,}")),
    ("openai-key", _rx(_B + r"sk-(?!ant-)(?:proj-|svcacct-)?(?=[A-Za-z_\-]*[0-9])(?=[a-z0-9_\-]*[A-Z])[A-Za-z0-9_\-]{32,}")),
    ("pypi-token", _rx(_B + r"pypi-AgE[A-Za-z0-9_\-]{50,}")),
    ("npm-token", _rx(_B + r"npm_[A-Za-z0-9]{36}")),
    ("hf-token", _rx(_B + r"hf_[A-Za-z]{34}")),
    ("stripe-live-key", _rx(_B + r"[sr]k_live_[A-Za-z0-9]{20,}")),
    ("jwt", _rx(_B + r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{20,}")),
]
KEY_HEADER = _rx(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----")
KEY_BODY = _rx(r"[A-Za-z0-9+/]{40,}")
URL_PASSWORD = _rx(r'\b[a-z][a-z0-9+\-]{2,}://[^/\s:@"\'<>{}$]+:([^/\s@"\'<>]{3,})@[A-Za-z0-9.\-]+')
KEYWORD = _rx(r"password|passwd|pwd|secret|token|api[_\-]?key|access[_\-]?key", re.I)
ASSIGN = _rx(r'^\s*(?:-\s+|export\s+)?["\']?([A-Za-z0-9_.\-]*(?:password|passwd|pwd|secret|token|api[_\-]?key|access[_\-]?key)'
             r'(?:[_.\-]?(?:key|value))?)["\']?\s*(?:=|:)\s*(.+?)\s*,?\s*$', re.I)
XML_SECRET = _rx(r"<(password|passphrase|secret|token|apiKey)>([^<$]{3,})</", re.I)
CONFIG = re.compile(r"(\.(ini|ya?ml|properties|env|json|toml|conf|cfg|xml|sh|ps1|cmd|bat)$|(^|/)(\.env[^/]*|Dockerfile[^/]*)$)", re.I)
DEMO = re.compile(rb"(?i)^(admin\d*|password\d*|passw0rd!?|pass|test\w*|secret\d*|change[_\-]?me.*|demo\w*|example\w*|dummy\w*|sample\w*|fake\w*|"
                  rb"drishti[\w!@\-]{0,10}|postgres|root|guest|user\d*|x{3,}|123\d*|your[_\-].*|my[_\-]?\w{0,8}|s3cr3t\w*|hunter2|minio\w*|sa|not[_\-].*|replace.*)$")
NOT_A_VALUE = re.compile(rb"(?i)^(true|false|null|none|nil|undefined|string|str|int|required|optional|env:.*|file:.*|vault:.*|enc\(.*|\d{1,2}|\d+[smhd])$")
CODE_LIKE = re.compile(rb"[()]|^[A-Z][A-Z0-9_]{5,}$|^os\.|^process\.|^[a-z]+(\.[a-z_]+)+$|^/|^\./|^\.\./")
FILE_NAMES = [(n, re.compile(p, re.I)) for n, p in (
    ("file-secrets-env", r"(^|/)secrets?\.env$"), ("file-dotenv", r"(^|/)([^/]*\.env|\.env\.[^/]+)$"), ("file-pem", r"\.pem$"),
    ("file-key", r"\.key$"), ("file-ssh-key", r"(^|/)id_(rsa|dsa|ecdsa|ed25519)[^/]*$"), ("file-keystore", r"\.(p12|pfx|jks|keystore|ppk|kdbx)$"),
    ("file-credentials", r"(^|/)(credentials|client_secret[^/]*|service[_\-]?account[^/]*)\.json$"),
    ("file-credfile", r"(^|/)(\.netrc|\.pypirc|\.npmrc|\.git-credentials|\.pgpass|htpasswd)$"))]
HUNK = _rx(r"^@@ [^+]*\+(\d+)")


def literal(text: bytes) -> bytes | None:
    """The written value of an assignment, or None when it is a placeholder, a reference or code."""
    v = text.strip()
    if v[:1] in (b'"', b"'"):
        end = v.find(v[:1], 1)
        v = v[1:end] if end > 0 else v[1:]
    else:
        v = v.split(b" #")[0].strip()
    if not 3 <= len(v) <= 200 or b" " in v or v[:1] in b"$<{%[*@(#&!|>" or b"${" in v or b"{{" in v or b"***" in v:
        return None
    return None if NOT_A_VALUE.match(v) or CODE_LIKE.search(v) else v


def line_findings(body: bytes, config: bool):
    """(rule, value) of one line; the value only tells two findings apart and never leaves the process."""
    for rule, pattern in RULES:
        for m in pattern.finditer(body):
            yield rule, m.group(0)
    if b"://" in body:
        for m in URL_PASSWORD.finditer(body):
            if v := literal(m.group(1)):
                yield "url-password-demo" if DEMO.match(v) else "url-password", v
    if config and len(body) < 600:
        if KEYWORD.search(body) and (m := ASSIGN.match(body)):
            v = literal(m.group(2))
            if v and v.lower() != m.group(1).lower():
                yield "password-literal-demo" if DEMO.match(v) else "password-literal", v
        if b"</" in body:
            for m in XML_SECRET.finditer(body):
                yield "password-literal-demo" if DEMO.match(m.group(2)) else "password-literal", m.group(2)


def _lines(git: list[str], args: list[str]):
    p = subprocess.Popen(git + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    yield from p.stdout
    err = p.stderr.read().decode("utf-8", "replace").strip()
    if p.wait():
        raise ValueError(f"git {args[0]}: {err[:300]}")


def scan(repo: Path, revisions: list[str]) -> list[tuple[str, str, int, str]]:
    """(commit, path, line, rule) of every finding, the earliest commit of each value in each path."""
    git = ["git", "-C", str(repo), "-c", "core.quotePath=false"]
    log = ["log", *revisions, "--reverse", "--no-renames", "--diff-merges=first-parent", "--no-color"]
    found: list[tuple[str, str, int, str]] = []
    seen: set[tuple[str, str, int]] = set()

    def add(commit: str, path: str, line: int, rule: str, value: bytes) -> None:
        key = (rule, path, hash(value))
        if key not in seen:
            seen.add(key)
            found.append((commit, path, line, rule))

    commit = ""
    for raw in _lines(git, [*log, "--diff-filter=A", "--name-only", "--format=%x01%H", "--"]):
        name = raw.decode("utf-8", "replace").rstrip("\n")
        if name.startswith("\x01"):
            commit = name[1:]
        elif name:
            for rule, pattern in FILE_NAMES:
                if pattern.search(name):
                    add(commit, name, 0, rule, name.encode())
    path, number, in_message, in_hunk, config, header = "", 0, False, False, False, None
    for raw in _lines(git, [*log, "-p", "-U0", "--no-ext-diff", "--no-textconv", "--format=%x01%H%n%B%x02", "--"]):
        text = raw.rstrip(b"\r\n")
        if text.startswith(b"\x01"):
            commit, path, number, in_message, in_hunk, config, header = text[1:].decode(), "<commit-message>", 0, True, False, False, None
            continue
        if in_message:
            if text.startswith(b"\x02"):
                in_message = False
                continue
            number, body = number + 1, text
        elif text.startswith(b"diff --git "):
            in_hunk, header = False, None
            continue
        elif not in_hunk and text.startswith(b"+++ "):
            s = text[4:].decode("utf-8", "replace").rstrip("\t").strip('"')
            path = s.removeprefix("b/")
            config = bool(CONFIG.search(path))
            continue
        elif text.startswith(b"@@"):
            m = HUNK.match(text)
            number, in_hunk, header = int(m.group(1)) - 1 if m else 0, True, None
            continue
        elif in_hunk and text.startswith(b"+"):
            number, body = number + 1, text[1:]
        else:
            continue
        if header:                                  # a key header: the key itself is within the next lines, or there is none
            at, after = header
            if m := KEY_BODY.search(body):
                add(commit, path, at, "private-key-block", m.group(0))
                header = None
            elif after >= 4:
                add(commit, path, at, "private-key-header-only", f"{path}:{at}".encode())
                header = None
            else:
                header = (at, after + 1)
        if b"PRIVATE KEY" in body and (m := KEY_HEADER.search(body)):
            if same := KEY_BODY.search(body[m.end():]):
                add(commit, path, number, "private-key-block", same.group(0))
            else:
                header = (number, 0)
        for rule, value in line_findings(body, config):
            add(commit, path, number, rule, value)
    return found


def accepted(path: Path = ACCEPTED) -> list[tuple[str, str, str, int, str]]:
    """(repository, commit prefix, path, line, rule) of every finding that was read and found harmless."""
    if not path.is_file():
        return []
    rows = (x.split("\t") for x in path.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#"))
    return [(r[0], r[1], r[2], int(r[3]), r[4]) for r in rows]


def judged(repo: Path, name: str, revisions: list[str], known: list[tuple]) -> tuple[list[tuple[str, str, int, str]], int]:
    """The findings that fail, and the count of advisory ones."""
    bad, advisory = [], 0
    for commit, path, line, rule in scan(repo, revisions):
        if rule in ADVISORY:
            advisory += 1
        elif not any(r == name and commit.startswith(c) and p == path and n == line and k == rule for r, c, p, n, k in known):
            bad.append((commit, path, line, rule))
    return bad, advisory


def repository_name(repo: Path) -> str:
    r = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True)
    url = r.stdout.strip() if r.returncode == 0 else ""
    return (url.rstrip("/").split("/")[-1] or repo.resolve().name).removesuffix(".git")


def at_head(repo: Path) -> set[str]:
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "HEAD"], capture_output=True, text=True, errors="replace")
    return set(r.stdout.splitlines())


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", type=Path, action="append", required=True)
    p.add_argument("--since", help="only the commits REF..HEAD")
    p.add_argument("--accepted", type=Path, default=ACCEPTED)
    a = p.parse_args(argv)
    known, total = accepted(a.accepted), 0
    for repo in a.repo:
        name = repository_name(repo)
        try:
            bad, advisory = judged(repo, name, [f"{a.since}..HEAD"] if a.since else ["--all"], known)
        except (OSError, ValueError) as e:
            print(f"secret-scan: {name}: cannot run: {e}", file=sys.stderr)
            return 2
        head = at_head(repo)
        for commit, path, line, rule in bad:
            print("\t".join((name, commit[:10], path, str(line), rule, "at HEAD" if path in head else "history only")))
        print(f"secret-scan: {name}: {len(bad)} finding(s) to settle, {advisory} advisory")
        total += len(bad)
    return 1 if total else 0


def rows(c, checkouts, name_of) -> list[tuple[str, bool, str]]:
    """The gate row: the commits of each checkout that ``origin/main`` does not have (the whole history where there is no such ref)."""
    bad, known = [], accepted()
    for repo in checkouts(c):
        has = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", "origin/main"], capture_output=True).returncode == 0
        name = name_of(repo)
        got, _ = judged(repo, name, ["origin/main..HEAD"] if has else ["HEAD"], known)
        bad += [f"{name} {commit[:10]} {path}:{line} {rule}" for commit, path, line, rule in got]
    return [("secrets", not bad, "no secret in the new commits" if not bad else f"rotate, then accept in drill/guards/secret_accepted.tsv: {'; '.join(bad[:8])}")]


if __name__ == "__main__":
    sys.exit(main())
