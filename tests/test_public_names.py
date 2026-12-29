# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""This public index names no AI model or assistant: not in code, documents or tests. The names are listed here (this file is the only place
they appear) and not in config/names-not-used.txt, because that list is also every other repository's default, and the AI provider code there
names the provider's model ids on purpose. Allowed: the secret patterns of evidence_check.py and the IDE folder pattern of the drill preflight."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = re.compile(r"(?<![a-z])(?:fable|opus|sonnet|haiku|claude)(?![a-z])", re.I)
ALLOW = {"tests/test_public_names.py": None,                                   # this list
         "evidence_check.py": ("a Claude, GitHub or AWS key", "a Claude key or token", "CLAUDE_CODE[A-Z_]*TOKEN"),   # what a leaked secret looks like
         "drill/preflight.py": ("/\\.claude/",)}                               # the IDE and editor folders of processes it ignores
BINARY = {".pdf", ".png", ".jpg", ".svg", ".ico", ".xlsx", ".pptx", ".docx", ".zip", ".gz", ".whl"}


def test_no_ai_model_or_assistant_name_in_the_index():
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
    found = []
    for f in files:
        if not f or Path(f).suffix.lower() in BINARY or not (ROOT / f).is_file() or (f in ALLOW and ALLOW[f] is None):
            continue
        for n, line in enumerate((ROOT / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if NAMES.search(line) and not any(a in line for a in ALLOW.get(f) or ()):
                found.append(f"{f}:{n}: {line.strip()[:120]}")
    assert found == []


def test_the_rule_catches_the_names_and_spares_lookalikes():
    assert NAMES.search("the Fable gate") and NAMES.search("claude-sonnet-5-6") and NAMES.search("HAIKU") and NAMES.search("magnum_opus")
    assert not NAMES.search("fables") and not NAMES.search("opuses") and not NAMES.search("claudette")
