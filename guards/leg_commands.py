#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Guard leg-commands (i11 test plan, sections 3 and 4): every ``drishti.py <group> <command>`` a drill leg names is a real command.

    python3 guards/leg_commands.py [--parent DIR] [--ref REF] [--repo NAME=PATH] [--legs FILE_OR_FOLDER ...] [--tree commands.json] [--json]

Reads the leg files of the index repository (``drill/legs.yaml``, ``drill/chain.sh``, ``drill/legs/*``; or ``--legs``), finds every
``drishti.py [--settings X|--profile X|--app X] <group> [<command>]`` and resolves it against the command tree of the framework's own parser: the
guard imports ``tools/drishti.py`` of the framework folder (the clone ``drishti`` beside the index, or ``--repo drishti=PATH``) with the test
interpreter (DRISHTI_PYTHON, else this one) and walks ``build_parser()``; ``--tree`` takes that tree as JSON (``{group: [commands]}``, a group
with no commands maps to ``[]``) and runs nothing. A group with commands whose next word is no command is a finding; a word with ``$``, ``/``,
``.`` or ``<`` in it is a variable or a path, never a command. A leg file that names such a command while the tree cannot be built is a finding too:
the check never passes by not looking."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_lib as gl  # noqa: E402

GUARD = "leg-commands"
HERE = Path(__file__).resolve().parent.parent
CALL = re.compile(r"drishti\.py((?:\s+(?:--settings|--profile|--app)(?:\s+|=)\S+)*)\s+([A-Za-z][\w-]*)(?:\s+([A-Za-z][\w-]*))?")
WALK = r"""
import json, sys, argparse, types
sys.path.insert(0, "tools")
sys.path.insert(0, "tools/lake")
sys.modules.setdefault("lakewheel", types.ModuleType("lakewheel"))   # the parser is built, no command runs: the pinned Lake wheel is not needed
import drishti
def walk(p):
    subs = [a for a in p._actions if isinstance(a, argparse._SubParsersAction)]
    return {name: walk(sp) for a in subs for name, sp in a.choices.items()}
tree = walk(drishti.build_parser())
print(json.dumps({g: sorted(c) for g, c in tree.items()}))
"""


def command_tree(framework: Path, python: str | None = None) -> dict[str, list[str]]:
    r = subprocess.run([python or os.environ.get("DRISHTI_PYTHON") or sys.executable, "-c", WALK], cwd=framework, capture_output=True, text=True, timeout=180)
    if r.returncode:
        raise RuntimeError((r.stderr.strip().splitlines() or ["build_parser() failed"])[-1])
    return json.loads(r.stdout.strip().splitlines()[-1])


def leg_calls(text: str) -> list[tuple[int, str, str | None]]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for m in CALL.finditer(line):
            g, c = m.group(2), m.group(3)
            if re.search(r"[$/.<]", g) or line[m.end(2):m.end(2) + 1] == "=":     # a shell assignment after the call (S=(... drishti.py --settings X); C=(...)) names no group
                continue
            out.append((n, g, c if c and not re.search(r"[$/.<]", c) else None))
    return out


def resolve(tree: dict[str, list[str]], group: str, cmd: str | None) -> str | None:
    if group not in tree:
        return f"drishti.py has no group {group!r} (groups: {', '.join(sorted(tree))})"
    if cmd and tree[group] and cmd not in tree[group]:
        return f"drishti.py {group} has no command {cmd!r} (commands: {', '.join(tree[group])})"
    return None


def leg_files(tree: gl.Tree) -> list[str]:
    return [p for p in tree.files() if p.startswith("drill/") and p.endswith((".sh", ".yaml", ".yml", ".env", ".template")) or p == "drill/chain.sh"]


def check_text(name: str, files: dict[str, str], tree: dict[str, list[str]]) -> list[gl.Finding]:
    out = []
    for path, text in sorted(files.items()):
        for n, g, c in leg_calls(text):
            why = resolve(tree, g, c)
            if why:
                out.append(gl.Finding(GUARD, name, f"{path}:{n}", why))
    return out


def check(repos: gl.RepoSet, legs: list[str] | None = None, tree_json: str | None = None, python: str | None = None) -> tuple[list[gl.Finding], list[str]]:
    name, files = "drishti-platform", {}
    idx = repos.get(name)
    if legs:
        for l in legs:
            p = Path(l)
            for f in ([p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file())):
                files[str(f)] = f.read_text(encoding="utf-8", errors="replace")
    elif idx is not None:
        files = {p: idx.text(p) or "" for p in leg_files(idx)}
    if not files:
        return [], ["no drill/ leg files in the index repository yet (drill/legs.yaml, drill/legs/*.sh): nothing to resolve"]
    calls = sum(len(leg_calls(t)) for t in files.values())
    if not calls:
        return [], [f"{len(files)} leg file(s), no drishti.py command in them"]
    if tree_json:
        tree = json.loads(Path(tree_json).read_text(encoding="utf-8"))
    else:
        fw = repos.folder("drishti")
        if fw is None or not (fw / "tools" / "drishti.py").is_file():
            return [gl.Finding(GUARD, name, "drill/", f"{calls} drishti.py command(s) in the legs but no framework clone 'drishti' to resolve them against (use --repo drishti=PATH or --tree)")], []
        try:
            tree = command_tree(fw, python)
        except Exception as e:  # noqa: BLE001
            return [gl.Finding(GUARD, name, "drill/", f"{calls} drishti.py command(s) in the legs; the command tree of {fw} cannot be built: {e}")], []
    return check_text(name, files, tree), [f"{calls} command(s) in {len(files)} leg file(s) resolved against {len(tree)} groups"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    gl.add_repo_args(ap)
    ap.add_argument("--legs", nargs="*", help="leg files or folders to read instead of the index's drill/")
    ap.add_argument("--tree", help="the command tree as JSON instead of importing the framework's parser")
    a = ap.parse_args(argv)
    repos = gl.repo_set(a, HERE)
    try:
        findings, notes = check(repos, a.legs, a.tree)
    finally:
        repos.close()
    return gl.report(GUARD, findings, a, notes)


if __name__ == "__main__":
    sys.exit(main())
