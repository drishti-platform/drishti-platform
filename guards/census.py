#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The door census: every door a person or a program uses, listed from checkouts of the platform's repositories, so that a later tree can be held to it.

  guards/census.py take --parent DIR [--out FILE] [--check]         DIR holds the clones, each named as its repository and checked out at the ref to list
  guards/census.py compare OLD NEW [--moved FILE]                   rc 1 when a door of OLD is not in NEW and no forward names it

A census is a sorted table of kind, door and the repository/file that declares it, with no date in it: the same trees give the same bytes (--check takes it
twice). Only files git tracks are read, test folders left out. A forward (--moved: kind, old door, new door, tab-separated) accepts a door that moved, if the
new door is in NEW. Kinds: console-page, server-api, command-word, cli-command, setting, env-var, panel-kind, element-library, connector-type, lake-store,
engine, ai-tool, module, role-power. File formats read and written are not listed: nothing declares them in one place. cli-command runs the parser of
the framework's tools/drishti.py (with the drishti-api and drishti-lake clones beside it for the pinned Python packages); everything else is read, not run. Needs PyYAML (the console's interpreter has it)."""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from size_ledger import is_test  # noqa: E402

FRAMEWORK = "drishti"
LAKE_SUPPORT = {"api", "bom", "config", "contracts", "guards", "io", "load", "tck"}


def tracked(repo: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True).stdout
    return sorted(x for x in out.decode("utf-8", "surrogateescape").split("\0") if x)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load(path: Path):
    try:
        return yaml.safe_load(read(path))
    except yaml.YAMLError as e:
        raise ValueError(f"{path}: {e}") from e


def pages(source: str):
    """"METHOD /path" for every route a console route file declares."""
    module = ast.parse(source)
    prefix = {}
    for node in ast.walk(module):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and getattr(node.value.func, "id", "") == "APIRouter":
            for k in node.value.keywords:
                if k.arg == "prefix" and isinstance(k.value, ast.Constant):
                    prefix.update({t.id: k.value.value for t in node.targets if isinstance(t, ast.Name)})
    for node in ast.walk(module):
        for d in getattr(node, "decorator_list", []):
            if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and isinstance(d.func.value, ast.Name) and d.args):
                continue
            how = d.func.attr
            if not d.func.value.id.endswith(("router", "app")) or how not in ("get", "post", "put", "patch", "delete", "api_route", "websocket"):
                continue
            path = d.args[0]
            text = path.value if isinstance(path, ast.Constant) else ast.unparse(path)
            methods = [how]
            if how == "api_route":
                methods = [x for k in d.keywords if k.arg == "methods" for x in ast.literal_eval(k.value)] or ["get"]
            for m in methods:
                yield f"{m.upper()} {prefix.get(d.func.value.id, '')}{text}"


def table_names(markdown: str, heading: str):
    """(section, name) for every row of every table whose first column is headed so: the row's first `name`, and the file the last "###" heading names."""
    wanted, section = False, ""
    for line in markdown.splitlines():
        if line.startswith("### "):
            named = re.search(r"`([^`]+)`", line)
            section = named.group(1) if named else line[4:].strip()
        if not line.startswith("|"):
            wanted = False
            continue
        cell = line.split("|")[1].strip()
        if cell == heading:
            wanted = True
        elif wanted and (name := re.match(r"`([^`]+)`", cell)):
            yield section, name.group(1)


def cli_commands(repo: Path) -> list[str]:
    code = ("import argparse,json,sys\nsys.path.insert(0,'tools')\nimport drishti\n"
            "def walk(p,at):\n    for a in p._actions:\n        if isinstance(a,argparse._SubParsersAction):\n"
            "            for n,s in a.choices.items():\n                yield ' '.join(at+[n]); yield from walk(s,at+[n])\n"
            "print('\\n@@'+json.dumps(sorted(set(walk(drishti.build_parser(),[])))))\n")
    env = dict(os.environ)
    sdk = repo.parent / "drishti-api"                       # the pinned wheels are not in a fresh clone: the sibling clones stand in
    if sdk.is_dir():
        env.setdefault("DRISHTI_API_HOME", str(sdk))
    lake = repo.parent / "drishti-lake" / "python"
    if lake.is_dir():
        env.setdefault("LAKE_PYTHON", str(lake))
    p = subprocess.run([sys.executable, "-B", "-c", code], cwd=repo, env=env, capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise ValueError(f"the parser of tools/drishti.py did not build: {p.stderr.strip()[-600:]}")
    return json.loads(p.stdout.rsplit("\n@@", 1)[1])


def framework_doors(repo: Path, name: str):
    """The doors only the framework repository declares: (kind, door, file)."""
    for rel in tracked(repo):
        if rel.startswith("drishti-console/routes/") and rel.endswith(".py"):
            for door in pages(read(repo / rel)):
                yield "console-page", door, rel
    rel = "docs/admin/CONFIGURATION.md"
    text = read(repo / rel)
    generated = text.split("<!-- generated: settings begin -->", 1)[-1]
    for section, key in table_names(generated, "Key"):
        yield "setting", f"{section}: {key}", rel
    for _, var in table_names(generated, "Variable"):
        yield "env-var", var, rel
    rel = "tools/drishti.py"
    for command in cli_commands(repo):
        yield "cli-command", command, rel
    rel = "tools/commands.builtin.yaml"
    for form in load(repo / rel)["forms"]:
        yield "command-word", form["form"], rel
    rel = "kernel/drishti-engine/src/main/resources/drishti/plugin-settings.yaml"
    for plugin in load(repo / rel)["plugins"]:
        yield "connector-type", plugin, rel
    rel = "kernel/drishti-server/src/main/resources/engines/catalogue.yaml"
    for engine in load(repo / rel)["engines"]:
        yield "engine", engine["id"], rel
    rel = "kernel/drishti-server/src/main/resources/application.yaml"
    for doc in yaml.safe_load_all(read(repo / rel)):
        for role, powers in (((doc or {}).get("drishti") or {}).get("security") or {}).get("roles", {}).items():
            yield "role-power", role, rel
            for power in powers:
                yield "role-power", f"{role}.{power}", rel


def repository_doors(repo: Path, name: str):
    """The doors any repository may declare."""
    for rel in tracked(repo):
        if is_test(rel) or "archetype-resources/" in rel:     # an archetype holds templates, not doors
            continue
        last = rel.rsplit("/", 1)[-1]
        if last in ("pack.yaml", "module.yaml"):
            doc = load(repo / rel) or {}
            if last == "module.yaml" and "id" in doc:
                yield "module", str(doc["id"]), rel
            for word in (doc.get("mnemonics") or {}) if last == "pack.yaml" else ():
                yield "command-word", str(word), rel
            if last == "pack.yaml" and doc.get("code"):
                yield "command-word", str(doc["code"]), rel
        elif last == "sutra.schema.json" and rel.startswith("spec/"):
            kind = json.loads(read(repo / rel))["$defs"]["panel"]["properties"]["kind"]
            for choice in kind["anyOf"]:
                for value in choice.get("enum", []) + ([choice["const"]] if "const" in choice else []):
                    yield "panel-kind", value, rel
        elif rel == "elements/drishti_elements.json":
            for library in json.loads(read(repo / rel))["libraries"]:
                yield "element-library", library, rel
        elif rel == "spec/http/surface-1.0.txt":
            for line in read(repo / rel).splitlines():
                if line and not line.startswith("#"):
                    yield "server-api", line.split("  ")[0], rel
        elif rel == "tools/sajha/docs/TOOLS.md":
            text = read(repo / rel)
            heads = " ".join(re.findall(r"(?m)^## ([a-z_, ]+)\(", text))
            for tool in re.findall(r"[a-z]+(?:_[a-z]+)+", heads):
                yield "ai-tool", tool, rel
            for line in text.splitlines():
                if line.startswith("| `"):
                    for tool in re.findall(r"`([a-z]+(?:_[a-z]+)+)[` {]", line.split("|")[1]):
                        yield "ai-tool", tool, rel
        elif rel.startswith("java/lake-") and rel.endswith("/pom.xml") and rel.count("/") == 2:
            store = rel.split("/")[1].removeprefix("lake-")
            if store not in LAKE_SUPPORT:
                yield "lake-store", store, rel


def take(parent: Path) -> str:
    repos = sorted(d for d in parent.iterdir() if (d / ".git").exists())
    if not any(d.name == FRAMEWORK for d in repos):
        raise ValueError(f"{parent}: no {FRAMEWORK} clone in it")
    head, doors = [], {}
    for repo in repos:
        commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        head.append(f"# {repo.name} {commit[:10]}")
        found = list(repository_doors(repo, repo.name))
        if repo.name == FRAMEWORK:
            found += framework_doors(repo, repo.name)
        for kind, door, rel in found:
            doors.setdefault((kind, door.replace("\t", " ")), set()).add(f"{repo.name}/{rel}")
    rows = [f"{kind}\t{door}\t{' '.join(sorted(where))}" for (kind, door), where in sorted(doors.items())]
    return "\n".join([*head, "kind\tdoor\tdeclared in", *rows]) + "\n"


def entries(text: str) -> set[tuple[str, str]]:
    return {tuple(x.split("\t")[:2]) for x in text.splitlines() if x and not x.startswith(("#", "kind\t"))}


def missing(old: str, new: str, moved: str = "") -> list[tuple[str, str]]:
    now = entries(new)
    forwards = {(f[0], f[1]) for f in (x.split("\t") for x in moved.splitlines() if x and not x.startswith("#")) if len(f) >= 3 and (f[0], f[2]) in now}
    return sorted(entries(old) - now - forwards)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="census.py", description="Take or compare the census of the platform's doors.")
    sub = ap.add_subparsers(dest="what", required=True)
    t = sub.add_parser("take")
    t.add_argument("--parent", type=Path, required=True)
    t.add_argument("--out", type=Path)
    t.add_argument("--check", action="store_true", help="take it twice; fail unless both are the same")
    c = sub.add_parser("compare")
    c.add_argument("old", type=Path)
    c.add_argument("new", type=Path)
    c.add_argument("--moved", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.what == "compare":
            gone = missing(read(a.old), read(a.new), read(a.moved) if a.moved else "")
            for kind, door in gone:
                print(f"missing\t{kind}\t{door}")
            added = len(entries(read(a.new)) - entries(read(a.old)))
            print(f"census: {len(gone)} missing, {added} added", file=sys.stderr)
            return 1 if gone else 0
        text = take(a.parent.resolve())
        if a.check and take(a.parent.resolve()) != text:
            print("census: the same trees gave different censuses", file=sys.stderr)
            return 1
    except (OSError, ValueError, KeyError, SyntaxError, yaml.YAMLError, subprocess.SubprocessError) as e:
        print(f"census: {e!r}", file=sys.stderr)
        return 2
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
