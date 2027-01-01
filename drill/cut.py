#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The version flip of a release cut: one table (cut-<release>.toml) applied to every repository. It never pushes and never tags.

    cut.py trees  --from DIR --parent DIR            a worktree per repository it flips or dates ([[date]] too), on the cut's branch at DIR's commit; a left-over cut branch stops it with the fix
    cut.py untrees --from DIR --parent DIR          after the release: the cut's worktrees removed and its branch deleted where DIR's HEAD holds it; the rest named
    cut.py flip   --parent DIR --dry-run             every edit in memory, all checks, the diff; writes nothing
    cut.py flip   --parent DIR [--commit]            the same, then the files, the generators that need no JVM (the generated files of each
                                                     repository, [[run]]; builtin app-rows: pending application rows on the release key) and (--commit) the commits
    cut.py check  --parent DIR                       the scans alone: no old version, no family version the table doesn't know, every pending
                                                     application row of platform.yaml on the release key
    cut.py wheels --parent DIR                       both pinned wheels, built twice from the committed checkouts; sha256 into the pins
    cut.py redate --parent DIR --date DAY [--commit] the publish day (or another day): the CHANGELOG headings and the release row of platform.yaml (and
                                                     COMPATIBILITY and README, made from it), nothing else; the old value is a day or `unreleased`
    cut.py dates  --parent DIR [--final]             every dated line of the cut: all `unreleased` (a cut made at sprint start) or all one day; --final: one day
    cut.py later                                     the steps that need a build, by name
    cut.py rehearse --parent DIR --date DAY --out DIR2   redate on scratch copies of DIR, then `dates --final` and docs rows D4 and D6 on them (D5 reads the build: the gate judges it at publish)
    options: --table FILE, --only repo,repo, --date YYYY-MM-DD or unreleased (default today; `unreleased` when the table says cut_at_start), --out DIR

A cut at sprint start (release process R4; the table says `cut_at_start = true` and `branch = "develop"`): the flip runs on develop on the sprint's first day, every
@DATE@ becomes `unreleased`, and the release row of platform.yaml says `date: unreleased`. From then on develop carries the release's versions, and a lane that brings
an old number back is red at its merge (gate0 `version literals`). The publish day is written once, by redate: documents only, no leg runs again.

Nothing is written unless every repository passes. The flip stops when a place in the table is not there exactly as often as it says, when an old
version is left anywhere that [[stays]] does not name, when a pom holds a family version under a name or with a value the table doesn't know, when a
vendored copy of Elements is not the tag's (compared file by file, not by its label), when a checkout has changes or is on another branch, or when a generator writes outside its own files.
A repository that has the cut's commit already is passed over. Needs Python 3.11 (tomllib); the generators run with the same Python."""
from __future__ import annotations

import argparse
import datetime
import shutil
import difflib
import fnmatch
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from platform_lib import release_row_date  # noqa: E402  (the index's own module: the release row's date line)
AUTHOR = ["-c", "user.name=ajsinha", "-c", "user.email=ajsinha" + "@" + "gmail.com"]
GENERATED = "documents written by their generators"
GROUPS = {"versions": "versions, pins and manifests", "landing": "every module names its start page (kernel API 1.0)"}
# not read for old versions: what records the past, copies of other products, data, lock files, pictures and mock-ups
PAST = re.compile(r"(^|/)(CHANGELOG|RELEASE_NOTES|MIGRATION)[^/]*\.md$|(^|/)vendor/|^docs/products/|(^|/)(mockups|plans|strategy)/|(^|/)data/|/capacity/"
                  r"|\.(jsonl|csv|svg|html|ipynb|lock|gz|xml\.txt)$|package-lock\.json$|merge_log|^(platform\.yaml|COMPATIBILITY\.md)$")
POM_PROPERTY = re.compile(r"<((?:[a-z][a-z-]*\.)*version)>\s*([^<$\s]+)\s*</\1>")
POM_ARTEFACT = re.compile(r"<groupId>([^<]+)</groupId>\s*<artifactId>[^<]+</artifactId>\s*<version>([^<$]+)</version>")
from platform_lib import PENDING  # noqa: E402,F811  the date of a cut made at sprint start, until redate writes the publish day
DAY = re.compile(r"\d{4}-\d\d-\d\d")
DATED = rf"(?:\d{{4}}-\d\d-\d\d|{PENDING})"
VERSIONISH = re.compile(r"v?\d+(?:\.[0-9i_]+)+(?:-SNAPSHOT|-ide\d)?|\d{4}-\d\d-\d\d")


class Stop(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"{repo.name}: git {args[0]}: {r.stderr.strip()[-300:]}")
    return r.stdout


def cut_commit(repo: Path, release: str, name: str, own: bool) -> str:
    """The subject of the repository's cut commit (its versions group), or "": `<release> cut (<name> <any version>): versions`, or `<release> cut: versions` for a
    repository without a number of its own. The version is not matched: a number changed in the sprint after the cut keeps the cut found (dates, redate, gate0)."""
    want = re.compile(rf"^{re.escape(release)} cut{rf' \({re.escape(name)} [^)]+\)' if own else ''}: {re.escape(GROUPS['versions'])}$")
    r = subprocess.run(["git", "-C", str(repo), "log", "--fixed-strings", "--grep", f"{release} cut", "--format=%s"], capture_output=True, text=True)
    return next((x for x in r.stdout.splitlines() if want.match(x)), "") if r.returncode == 0 else ""


def olds(entry: list[str]) -> list[str]:
    """The numbers of a product scanned as left over: the one before the cut, and those it had in the sprint after it (entries after the new one)."""
    return [entry[0], *entry[2:]]


class Cut:
    def __init__(self, table: dict, parent: Path, date: str, only: set[str] | None = None):
        self.t, self.parent, self.date, self.only = table, parent, date, only or set()
        self.versions = table["versions"]
        self.repos = {n: r for n, r in table["repos"].items() if not only or n in only}
        self.problems: list[str] = []
        self.unknown = sorted((only or set()) - set(table["repos"]) - {d["repo"] for d in table.get("date", [])})
        self._files: dict[str, list[str]] = {}

    # ---- the repositories
    def folder(self, name: str) -> Path:
        dirs = self.t["repos"].get(name, {}).get("dirs", [name])      # a [[date]] repository need not be flipped, so need not be in [repos]
        for d in dirs:
            if (self.parent / d / ".git").exists():
                return self.parent / d
        raise Stop(f"{name}: no checkout in {self.parent} (tried {', '.join(dirs)})")

    def message(self, name: str, group: str) -> str:
        own = self.t["repos"].get(name, {}).get("own")
        return f"{self.t['release']} cut{' (' + name + ' ' + self.versions[own][1] + ')' if own else ''}: {GROUPS.get(group, group)}"

    def flipped(self, name: str) -> bool:
        return bool(cut_commit(self.folder(name), self.t["release"], name, bool(self.t["repos"][name]["own"])))

    def files(self, name: str) -> list[str]:
        if name not in self._files:
            self._files[name] = git(self.folder(name), "ls-files").splitlines()
        return self._files[name]

    def fill(self, text: str, new: bool) -> str:
        def one(m):
            if m.group(1) == "DATE":
                return self.date
            if m.group(1) not in self.versions:
                raise Stop(f"the table names @{m.group(1)}@, which [versions] does not have")
            return self.versions[m.group(1)][1 if new else 0]
        return re.sub(r"@([A-Za-z]+)@", one, text)

    # ---- the edits, in memory
    def edit(self, name: str, group: str, text_of: dict[str, str]) -> None:
        repo = self.folder(name)
        for e in self.t["edit"]:
            if e["repo"] != name or e.get("group", "versions") != group:
                continue
            files = [f for f in self.files(name) if any(fnmatch.fnmatchcase(f, g) for g in e["files"]) and not ("text" in e and e["count"] == "some" and PAST.search(f))]
            pat = re.compile(e["regex"]) if "regex" in e else re.compile(re.escape(self.fill(e.get("find", e.get("text", "")), False)))
            sub = self.fill(e.get("sub", e.get("put", e.get("text", ""))), True)
            n = 0
            for f in files:
                p = repo / f
                if f not in text_of:
                    if p.is_symlink() or not p.is_file():
                        continue
                    try:
                        with open(p, encoding="utf-8", newline="") as h:
                            text_of[f] = h.read()
                    except UnicodeDecodeError:
                        continue
                text_of[f], k = pat.subn(sub if "regex" in e else lambda m: sub, text_of[f])
                n += k
            if n != e["count"] and not (e["count"] == "some" and n):
                what = e.get("regex") or e.get("find") or e["text"]
                self.problems.append(f"{name}: {', '.join(e['files'])}: {what.strip()[:110]!r} is there {n} time(s), the table says {e['count']}")

    # ---- the scans
    def scan(self, name: str, text_of: dict[str, str]) -> None:
        repo = self.folder(name)
        own = self.t["repos"][name]["own"]
        used = {v for e in self.t["edit"] if e["repo"] == name for k in ("text", "find", "put", "sub") for v in re.findall(r"@([a-z]+)@", e.get(k, ""))}
        moved = {v for v in used if self.versions[v][0] != self.versions[v][1]}
        old = sorted({o for v in moved for o in olds(self.versions[v]) if o != self.versions[v][1]})
        names = {v: re.compile(p) for v, p in self.t["names"].items()}

        def is_left(line: str) -> bool:
            """An old number of a product the line names (in its own repository: of any line), unless it is the new number of one the line names."""
            for got in left.findall(line):
                if not any(e[1] == got and names[v].search(line) for v, e in self.versions.items() if v in names) \
                        and any(got in olds(self.versions[v]) and (v == own or v not in names or names[v].search(line)) for v in moved):
                    return True
            return False
        left = re.compile(r"(?<![\w.])v?(" + "|".join(map(re.escape, old)) + r")(?![\w]|\.\d|-rc)") if old else None
        stays = [(s["files"], re.compile(s["line"])) for s in self.t.get("stays", []) if s["repo"] == name]
        for f in self.files(name):
            if PAST.search(f) and not f.endswith("pom.xml"):
                continue
            p = repo / f
            if f in text_of:
                text = text_of[f]
            else:
                if p.is_symlink() or not p.is_file() or p.stat().st_size > 3 * 2**20:
                    continue
                try:
                    text = p.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
            if left and left.search(text):
                for i, line in enumerate(text.splitlines(), 1):
                    if is_left(line) and not any(any(fnmatch.fnmatchcase(f, g) for g in gs) and pat.search(line) for gs, pat in stays):
                        self.problems.append(f"{name}: {f}:{i}: an old version is left: {line.strip()[:150]}")
            if f.endswith("pom.xml"):
                self.pom(name, f, text)

    def vendored(self) -> None:
        """The vendored copies of Elements by content: against the tag, and what the tag doesn't hold (built files) against the reference's copy."""
        v = self.t.get("vendored")
        if not v or not set(v["places"]) & set(self.repos):
            return
        want, source = self.versions[v["product"]][1], self.parent / v["repo"]
        if not source.exists():
            raise Stop(f"{v['repo']}: no checkout in {self.parent}; the vendored copies are compared with its tag {v['tag']}")
        tag = {p: meta.split()[2] for meta, p in (x.split("\t", 1) for x in git(source, "-c", "core.quotePath=off", "ls-tree", "-r", v["tag"]).splitlines())}
        built: dict[str, str] = {}
        for name in [v["reference"], *(n for n in v["places"] if n != v["reference"])]:
            if name not in self.repos and name != v["reference"]:
                continue
            if name not in self.repos and not any((self.parent / d / ".git").exists() for d in self.t["repos"][name]["dirs"]):
                print(f"note: {name} is not in {self.parent}: built files of the vendored copies are not compared with its copy")
                continue
            repo, place = self.folder(name), v["places"][name] + "/"
            copy = {f[len(place):] for f in self.files(name) if f.startswith(place)}
            folders = sorted({f.split("/", 1)[0] for f in copy if "/" in f})
            if folders != [want]:
                self.problems.append(f"{name}: {place} holds {', '.join(folders) or 'nothing'}; the table says {want} (the re-vendor comes before the flip)")
                continue
            hashes = {}
            for f in sorted(copy):
                data = (repo / place / f).read_bytes()
                hashes[f.split("/", 1)[1]] = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()      # git's own name of the content
            if name == v["reference"]:
                built = {f: h for f, h in hashes.items() if f not in tag}
            for what, ref in ((f"the tag {v['tag']}", tag), (f"the copy in {v['reference']}", built)):
                differ = [f for f, h in hashes.items() if f in ref and ref[f] != h]
                if differ:
                    self.problems.append(f"{name}: {place}{want}: {len(differ)} file(s) are not those of {what}, e.g. {', '.join(differ[:3])}")

    def pom(self, name: str, f: str, text: str) -> None:
        props, groups = self.t["pom-properties"], self.t["pom-groups"]
        family = re.compile(r"^(drishti|rachana|lake|engines?|risk|kit)\.")
        for k, v in POM_PROPERTY.findall(text):
            if k in props and v != self.versions[props[k]][1]:
                self.problems.append(f"{name}: {f}: {k} is {v}, the table's {props[k]} is {self.versions[props[k]][1]}")
            elif k not in props and k not in self.t.get("pom-stays", {}) and family.match(k) and re.match(r"\d", v):
                self.problems.append(f"{name}: {f}: {k} = {v} is a version that the table doesn't know")
        stays = [re.compile(s["line"]) for s in self.t.get("stays", []) if s["repo"] == name and any(fnmatch.fnmatchcase(f, g) for g in s["files"])]
        for g, v in POM_ARTEFACT.findall(text):
            if any(s.search(f"{g} {v.strip()}") for s in stays):
                continue
            if g in groups and "." in v and v.strip() != self.versions[groups[g]][1]:
                self.problems.append(f"{name}: {f}: an artefact of {g} is at {v.strip()}, the table's {groups[g]} is {self.versions[groups[g]][1]}")
        for line in text.splitlines():
            if "SNAPSHOT</" in line:
                self.problems.append(f"{name}: {f}: a snapshot is left: {line.strip()[:120]}")

    # ---- the generators that need no JVM
    def generate(self, name: str) -> list[str]:
        repo, ran = self.folder(name), []
        for r in self.t.get("run", []):
            if r["repo"] != name:
                continue
            before = status(repo)
            if r.get("builtin") == "kernel-surface":
                d = repo / "java/drishti-kernel-api/src/test/resources"
                live = (d / "kernel-api-surface.txt").read_text(encoding="utf-8").splitlines(keepends=True)
                (d / "kernel-api-surface-1.0.txt").write_text("".join(x for x in live if not x.startswith(("preview.", "  preview."))), encoding="utf-8")
                ran.append("kernel-api-surface-1.0.txt")
                continue
            if r.get("builtin") == "app-rows":
                f = repo / "platform.yaml"
                text, moved = app_rows(f.read_text(encoding="utf-8"), self.t["release"])
                f.write_text(text, encoding="utf-8")
                ran.append(f"platform.yaml: {len(moved)} pending application row(s) on framework {self.t['release']}" + (f" ({', '.join(moved)})" if moved else ""))
                continue
            cmd = [sys.executable if c == "{py}" else c for c in r["cmd"].split()]
            got = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            if got.returncode:
                raise Stop(f"{name}: {r['cmd']}: {(got.stdout + got.stderr).strip()[-600:]}")
            strange = [f for f in status(repo) - before if not any(fnmatch.fnmatchcase(f, g) for g in r["writes"])]
            if strange:
                raise Stop(f"{name}: {r['cmd']} wrote outside its files: {', '.join(sorted(strange)[:5])}")
            ran.append(r["cmd"])
        return ran


APP_ROW = re.compile(r"^      (\S+):\s*$")


def app_rows(text: str, release: str) -> tuple[str, list[str]]:
    """platform.yaml with every PENDING application release naming the cut's release key as its framework (the key of ``releases:``, never the
    framework's version label): (the text, the rows changed as application@release). Only the ``framework:`` line of a pending row changes."""
    lines, moved = text.splitlines(keepends=True), []
    start = next((i for i, x in enumerate(lines) if x.rstrip() == "applications:"), len(lines))
    app, row, pending = "", "", False
    for i in range(start + 1, len(lines)):
        x = lines[i]
        if re.match(r"^\S", x):
            break
        if m := re.match(r"^  (\S+):\s*$", x):
            app, row, pending = m[1], "", False
        elif m := APP_ROW.match(x):
            row, pending = m[1], False
        elif row and re.match(r"^        status:\s*pending\s*$", x):
            pending = True
        elif row and pending and (m := re.match(r"^(        framework:\s*)(\S+)(\s*)$", x)) and m[2] != release:
            lines[i] = f"{m[1]}{release}{m[3]}"
            moved.append(f"{app}@{row}: {m[2]} -> {release}")
    return "".join(lines), moved


def app_row_problems(text: str, release: str) -> list[str]:
    """The pending application rows of platform.yaml that do not name the release key as their framework (cut.py check)."""
    return [f"drishti-platform: platform.yaml: the pending application row {m} (the release key is {release})" for m in app_rows(text, release)[1]]


def status(repo: Path) -> set[str]:
    return {f for line in git(repo, "status", "--porcelain", "-uall", "--no-renames").splitlines() for f in [line[3:].strip('"')]}


def patch(name: str, before: dict[str, str], after: dict[str, str]) -> tuple[str, int, list[str]]:
    """The diff, how many changed lines differ in a version alone, and the changed lines that hold something else."""
    out, pure, other = [], 0, []
    for f in sorted(after):
        if before[f] == after[f]:
            continue
        a, b = before[f].splitlines(keepends=True), after[f].splitlines(keepends=True)
        out += [x if x.endswith("\n") else x + "\n" for x in difflib.unified_diff(a, b, f"a/{f}", f"b/{f}", n=1)]
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            if i2 - i1 == j2 - j1 and all(VERSIONISH.sub("#", x) == VERSIONISH.sub("#", y) for x, y in zip(a[i1:i2], b[j1:j2])):
                pure += i2 - i1
            else:
                other += [f"{f}: {y.strip()[:170]}" for y in b[j1:j2]]
    return "".join(out), pure, other


def cmd_flip(cut: Cut, a) -> int:
    write = not a.dry_run
    plan = []
    cut.vendored()
    for name in cut.repos:
        repo = cut.folder(name)
        if cut.flipped(name):
            print(f"{name}: has the cut's commit already")
            continue
        if write:
            dirty = [x for x in git(repo, "status", "--porcelain").splitlines() if not x.startswith("??")]
            if dirty:
                raise Stop(f"{name}: the checkout has changes: {dirty[0]}")
            branch = git(repo, "branch", "--show-current").strip()
            if branch != cut.t["branch"]:
                raise Stop(f"{name}: is on {branch or 'a detached commit'}, not on {cut.t['branch']} (cut.py trees makes the worktrees)")
        text_of: dict[str, str] = {}
        stages = []
        for group in GROUPS:
            prior = dict(text_of)
            cut.edit(name, group, text_of)
            before = {f: prior[f] if f in prior else open(repo / f, encoding="utf-8", newline="").read() for f in text_of}
            stages.append((group, before, dict(text_of)))
        cut.scan(name, text_of)
        plan.append((name, repo, stages))
    out = Path(a.out) if a.out else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    for name, _, stages in plan:
        for group, before, after in stages:
            text, pure, other = patch(name, before, after)
            if not text:
                continue
            n = sum(before[f] != after[f] for f in after)
            print(f"{name} [{group}]: {n} file(s), {pure} line(s) differ in a version alone, {len(other)} hold more:")
            for x in other:
                print(f"    {x}")
            if out:
                (out / f"{name}.{group}.patch").write_text(text, encoding="utf-8")
            else:
                print(text)
    if cut.problems:
        print(f"\nSTOP: {len(cut.problems)} problem(s); nothing was written", file=sys.stderr)
        for p in cut.problems:
            print(f"  {p}", file=sys.stderr)
        return 1
    if not write:
        runs = [f"{r['repo']}: {r.get('cmd') or r['builtin']}" for r in cut.t.get("run", []) if r["repo"] in cut.repos]
        print("\ndry run: all checks passed, nothing written. The flip would then run:\n  " + "\n  ".join(runs))
        return 0
    for name, repo, stages in plan:
        start = git(repo, "rev-parse", "HEAD").strip()
        untracked = set(git(repo, "ls-files", "-o", "--exclude-standard").splitlines())
        try:
            put(cut, a, name, repo, stages)
        except Exception as e:
            if a.commit:                                                      # the tracked files were clean at the start: only this run's work is taken back
                git(repo, "reset", "-q", "--hard", start)
                for f in set(git(repo, "ls-files", "-o", "--exclude-standard").splitlines()) - untracked:
                    (repo / f).unlink()
                raise Stop(f"{e}\n{name} is as it was; the repositories before it have their commits. Put it right and run the same command again") from e
            raise
    print("\nflipped; nothing pushed, nothing tagged. Next: cut.py later")
    return 0


def put(cut: Cut, a, name: str, repo: Path, stages: list) -> None:
    for group, before, after in stages:
        changed = [f for f in after if before[f] != after[f]]
        for f in changed:
            with open(repo / f, "w", encoding="utf-8", newline="") as h:
                h.write(after[f])
        commit(cut, a, name, repo, group)
        if group == "versions":
            ran = cut.generate(name)
            if ran:
                print(f"{name} [generated]: {'; '.join(ran)}")
                commit(cut, a, name, repo, GENERATED)


def commit(cut: Cut, a, name: str, repo: Path, group: str) -> None:
    """The group's commit. The versions commit is made even when the repository has nothing to change (its numbers moved to the release's during the
    sprint, a Lake that prepared its patch on develop): it records that the repository is cut, which gate0 and `dates` look for."""
    if not a.commit:
        return
    if not status(repo):
        if group == "versions":
            git(repo, *AUTHOR, "commit", "-q", "--allow-empty", "-m", cut.message(name, group))
            print(f"{name}: {git(repo, 'log', '-1', '--format=%h %s').strip()} (its numbers were the release's already)")
        return
    git(repo, "add", "-u")
    new = [f for f in git(repo, "ls-files", "-o", "--exclude-standard").splitlines()
           if any(fnmatch.fnmatchcase(f, g) for r in cut.t.get("run", []) if r["repo"] == name for g in r.get("writes", []))]
    if new:
        git(repo, "add", "--", *new)
    if git(repo, "diff", "--cached", "--name-only").strip():
        git(repo, *AUTHOR, "commit", "-q", "-m", cut.message(name, group))
        print(f"{name}: {git(repo, 'log', '-1', '--format=%h %s').strip()}")


def dated_lines(cut: Cut, a) -> list[tuple[str, Path, str, str, str, object]]:
    """Every dated line of the cut outside the early repositories: (repository, checkout, file, text, its date (a day or `unreleased`), DAY -> the text with that day)."""
    early = [] if a.only else [n for n in cut.t.get("early", []) if n in cut.repos]
    for n in early:
        print(f"{n}: has its own date, left alone (name it in --only to change it)")
    out = []
    for e in cut.t["edit"]:
        name = e["repo"]
        line = next((x for x in e.get("put", "").splitlines() if "@DATE@" in x), None)
        if line is None or name not in cut.repos or name in early:
            continue
        repo = cut.folder(name)
        if not cut.flipped(name):
            raise Stop(f"{name}: is not flipped yet: cut.py flip")
        head, tail = (re.escape(cut.fill(x, 1)) for x in line.split("@DATE@"))
        f = e["files"][0]
        with open(repo / f, encoding="utf-8", newline="") as h:
            text = h.read()
        pat = re.compile("(?m)^(" + head + ")(" + DATED + ")(" + tail + ")$")
        found = [m[2] for m in pat.finditer(text)]
        # the release row comes first in its file, and older rows have the same form; a CHANGELOG heading names its version and is there once
        if not found or (len(found) > 1 and f != "platform.yaml"):
            raise Stop(f"{name}: {f}: the dated line is there {len(found)} time(s), expected 1: {line}")
        out.append((name, repo, f, text, found[0], lambda day, pat=pat, text=text: pat.sub(lambda m: m.group(1) + day + m.group(3), text, count=1)))
    for d in cut.t.get("date", []):              # a heading of a repository the flip leaves alone: no cut commit is asked for
        name, f = d["repo"], d["file"]
        if a.only and name not in a.only.split(","):
            continue
        repo = cut.folder(name)
        head, tail = (re.escape(cut.fill(x, 1)) for x in d["line"].split("@DATE@"))
        text = (repo / f).read_text(encoding="utf-8") if (repo / f).is_file() else ""
        pat = re.compile("(?m)^(" + head + ")(" + DATED + ")(" + tail + ")$")
        found = [m[2] for m in pat.finditer(text)]
        if len(found) != 1:
            raise Stop(f"{name}: {f}: the dated line is there {len(found)} time(s), expected 1: {d['line']}")
        out.append((name, repo, f, text, found[0], lambda day, pat=pat, text=text: pat.sub(lambda m: m.group(1) + day + m.group(3), text, count=1)))
    if "drishti-platform" in cut.repos and "drishti-platform" not in early:
        repo = cut.folder("drishti-platform")
        f = repo / "platform.yaml"
        text = f.read_text(encoding="utf-8") if f.is_file() else ""
        if (m := release_row_date(text, cut.t["release"])) is None:
            raise Stop(f"drishti-platform: platform.yaml: the row of {cut.t['release']} has no date line (write it with the row: date: {PENDING})")
        if not re.fullmatch(DATED, m[2]):
            raise Stop(f"drishti-platform: platform.yaml: the row of {cut.t['release']} says date: {m[2]} (a day or {PENDING})")
        if not any(x[1] == repo and x[2] == "platform.yaml" for x in out):         # a table that dates the row itself has it above
            out.append(("drishti-platform", repo, "platform.yaml", text, m[2], lambda day, m=m, text=text: text[:m.start(2)] + day + text[m.end(2):]))
    return out


def cmd_redate(cut: Cut, a) -> int:
    """The publish day (or another day) for the release: the dated lines of the table (CHANGELOG headings), the release row of platform.yaml and what is
    generated from it; nothing else. A line may hold a day or `unreleased` (a cut made at sprint start)."""
    if not DAY.fullmatch(a.date):
        raise Stop(f"--date {a.date}: not YYYY-MM-DD")
    work = []
    for name, repo, f, text, _, redo in dated_lines(cut, a):
        dirty = [x for x in git(repo, "status", "--porcelain").splitlines() if not x.startswith("??")]
        if dirty:
            raise Stop(f"{name}: the checkout has changes: {dirty[0]}")
        work.append((name, repo, f, text, redo(a.date)))
    for name, repo, f, old, new in work:
        print(f"{name}: {f}: {'dated ' + a.date if old != new else 'has that date already'}")
        if a.dry_run or old == new:
            continue
        with open(repo / f, "w", encoding="utf-8", newline="") as h:
            h.write(new)
        if f == "platform.yaml":
            cut.generate(name)
        commit(cut, a, name, repo, f"dated {a.date}")
    return 0


def cmd_dates(cut: Cut, a) -> int:
    """Every dated line in one state: all `unreleased` (sprint) or all one day (after redate); --final: one day, no `unreleased` (before any tag)."""
    lines = dated_lines(cut, a)
    seen: dict[str, list[str]] = {}
    for name, _, f, _, value, _ in lines:
        seen.setdefault(value, []).append(f"{name}:{f}")
    for value, where in sorted(seen.items()):
        print(f"dates: {value}: {len(where)} line(s): {', '.join(where[:6])}{' ...' if len(where) > 6 else ''}")
    bad = "no dated line" if not seen else f"{len(seen)} different dates" if len(seen) > 1 else \
        f"still {PENDING}: cut.py redate --date DAY --commit before any tag" if a.final and PENDING in seen else ""
    print(f"dates: {'FAIL, ' + bad if bad else 'PASS, ' + next(iter(seen))}")
    return 1 if bad else 0


def cmd_rehearse(table: dict, a) -> int:
    """The publish minute on scratch copies: every repository of --parent cloned into --out, redate committed there, `dates --final`, then the documents rows
    D4 and D6 of release/docs_gate.py on the copies. Nothing is written outside --out and nothing is pushed: a red here would be a red at publish."""
    parent, out = Path(a.parent).resolve(), Path(a.out).resolve()
    if out.exists() and any(out.iterdir()):
        raise Stop(f"--out {out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    for d in sorted(parent.iterdir()):
        if (d / ".git").exists():
            git(out, "clone", "-q", str(d), str(out / d.name))
    for jar in (parent / "drishti" / "lib").glob("drishti-server*exec.jar*"):      # lib/ is not tracked
        (out / "drishti" / "lib").mkdir(parents=True, exist_ok=True)
        shutil.copy2(jar, out / "drishti" / "lib" / jar.name)
    cut = Cut(table, out, a.date)
    cmd_redate(cut, argparse.Namespace(date=a.date, only="", dry_run=False, commit=True))
    bad = cmd_dates(cut, argparse.Namespace(only="", final=True))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from release import docs_gate
    # D5 judges what a build leaves (the server jar of this commit, the settings catalogue through Java): the clean room rehearses from minute 0, beside
    # the waves (release process R1), when that build is not there yet or is still being made. The documents gate judges D5 at publish
    rows = docs_gate.run_rows(docs_gate.Ctx(table["release"], out), ["D4", "D6"])
    print("rehearse: D5 not judged here (it reads the build; the documents gate judges it at publish)")
    failed = [f"{rid} {name}" for rid, name, ok, _ in rows if not ok]
    print(f"rehearse: {'FAIL, ' + ', '.join(failed) if failed else 'dates FAIL' if bad else 'PASS'} (copies in {out})")
    return 1 if bad or failed else 0


def stray_unreleased(cut: Cut, name: str) -> list[str]:
    """A heading that says unreleased above the cut's dated heading of a CHANGELOG (a lane merged after the cut opened a section of its own): its entries
    belong under the release heading."""
    out = []
    for e in cut.t["edit"]:
        line = next((x for x in e.get("put", "").splitlines() if "@DATE@" in x), None)
        if e["repo"] != name or line is None or not e["files"][0].endswith(".md"):
            continue
        f = cut.folder(name) / e["files"][0]
        text = f.read_text(encoding="utf-8") if f.is_file() else ""
        head, tail = (re.escape(cut.fill(x, 1)) for x in line.split("@DATE@"))
        m = re.search("(?m)^" + head + DATED + tail + "$", text)
        if m and (x := re.search(r"(?mi)^#+ .*\bunreleased\b.*$", text[:m.start()])):
            out.append(f"{name}: {e['files'][0]}: a heading above the release heading says unreleased (move its entries under the release): {x[0][:100]}")
    return out


def cmd_check(cut: Cut) -> int:
    cut.vendored()
    for name in cut.repos:
        cut.scan(name, {})
        if cut.flipped(name):
            cut.problems += stray_unreleased(cut, name)
        if name == "drishti-platform" and (cut.folder(name) / "platform.yaml").is_file():
            cut.problems += app_row_problems((cut.folder(name) / "platform.yaml").read_text(encoding="utf-8"), cut.t["release"])
    for p in cut.problems:
        print(p, file=sys.stderr)
    print(f"check: {'FAIL, ' + str(len(cut.problems)) + ' finding(s)' if cut.problems else 'PASS'}")
    return 1 if cut.problems else 0


def tree_repos(cut: Cut, source: Path) -> list[tuple[str, Path, Path]]:
    """(name, its checkout in source, its folder in the cut) for every repository the flip or the redate writes: [repos] and the [[date]] ones."""
    dated = {d["repo"]: {"dirs": cut.t["repos"].get(d["repo"], {}).get("dirs", [d["repo"]])} for d in cut.t.get("date", [])
             if d["repo"] not in cut.t["repos"] and (not cut.only or d["repo"] in cut.only)}
    out = []
    for name, r in {**cut.repos, **dated}.items():
        src = next((source / d for d in r["dirs"] if (source / d / ".git").exists()), None)
        if src is None:
            raise Stop(f"{name}: no checkout in {source}")
        out.append((name, src, cut.parent / r["dirs"][0]))
    return out


def cmd_untrees(cut: Cut, source: Path) -> int:
    """After the release: each cut worktree removed when it has no changed file, and the cut's branch deleted when the source clone's HEAD holds it
    (git branch -d); a branch with commits HEAD lacks, or a worktree with changes, is kept and named. Exit 1 when anything is kept."""
    branch, kept = cut.t["branch"], 0
    for name, src, target in tree_repos(cut, source):
        if target.is_symlink():
            target.unlink()
        elif (target / ".git").is_file():
            if git(target, "status", "--porcelain").strip():
                print(f"{name}: {target} has changed files: kept", file=sys.stderr)
                kept += 1
                continue
            git(src, "worktree", "remove", str(target))
        if not git(src, "branch", "--list", branch).strip():
            continue
        r = subprocess.run(["git", "-C", str(src), "branch", "-d", branch], capture_output=True, text=True)
        if r.returncode:
            ahead = git(src, "rev-list", "--count", f"HEAD..{branch}").strip()
            there = re.findall(r"(?m)^worktree (.+)\nHEAD \w+\nbranch refs/heads/" + re.escape(branch) + "$", git(src, "worktree", "list", "--porcelain"))
            why = (f"is checked out in the worktree {there[0]}: kept (remove that worktree, then untrees again)" if there and ahead == "0" else
                   f"has {ahead} commit(s) {src}'s HEAD lacks: kept (merge it, or git -C {src} branch -D {branch})")
            print(f"{name}: {branch} {why}", file=sys.stderr)
            kept += 1
        else:
            print(f"{name}: {branch} deleted")
    return 1 if kept else 0


def cmd_trees(cut: Cut, source: Path) -> int:
    """A worktree on the cut's branch for every repository the flip or the redate writes: those of [repos] and the [[date]] ones the flip
    leaves alone (redate --commit commits in each, so none is a link to its source clone)."""
    branch = cut.t["branch"]
    cut.parent.mkdir(parents=True, exist_ok=True)
    for name, src, target in tree_repos(cut, source):
        if target.exists():
            print(f"{name}: {target} is there already")
            continue
        there = re.findall(r"(?m)^worktree (.+)\nHEAD \w+\nbranch refs/heads/" + re.escape(branch) + "$", git(src, "worktree", "list", "--porcelain"))
        if there and Path(there[0]).resolve() == src.resolve():
            raise Stop(f"{name}: the source clone {src} is on {branch} itself, and a link to it would let redate --commit commit in the source clone: "
                       f"put it back on its own branch (git -C {src} switch <its branch>), then run trees again")
        if there:                                    # flipped early in a worktree of its own: the same worktree serves, the branch cannot be checked out twice
            target.symlink_to(there[0])
            print(f"{name}: {target} is a link to {there[0]}, which is on {branch} already")
            continue
        head = git(src, "rev-parse", "HEAD").strip()
        if git(src, "branch", "--list", branch).strip():
            ahead = int(git(src, "rev-list", "--count", f"HEAD..{branch}").strip())
            fix = (f"nothing on it is missing from {src}'s HEAD: remove it (git -C {src} branch -d {branch})" if ahead == 0 else
                   f"{ahead} commit{'s' if ahead != 1 else ''} on it that {src}'s HEAD lacks: to go on with it, git -C {src} worktree add {target} {branch}; "
                   f"to drop it, git -C {src} branch -D {branch}")
            raise Stop(f"{name}: a left over branch {branch} (an earlier cut's) that no worktree is on: {fix}; then run trees again")
        git(src, "worktree", "add", "-q", "-b", branch, str(target), head)
        print(f"{name}: {target} on {branch} at {head[:10]}")
    elements = cut.parent / "drishti-elements"     # not dated by this cut: frozen, read only, for its tag
    if (source / "drishti-elements").exists() and not elements.exists():
        elements.symlink_to((source / "drishti-elements").resolve())
    link = cut.parent / "drishti-engines"          # drishti's tools and the guards look for this name
    if (cut.parent / "drishti-platform-engines").exists() and not link.exists():
        link.symlink_to("drishti-platform-engines")
    return 0


def wheel(repo: Path, work: Path) -> Path:
    """python/ of the checkout's HEAD as a wheel, built twice; the two must be the same bytes."""
    got = []
    for i in (1, 2):
        src, dist = work / f"src{i}", work / f"dist{i}"
        src.mkdir(parents=True)
        tar = subprocess.run(["git", "-C", str(repo), "archive", "HEAD", "python"], capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(src)], input=tar, check=True)
        r = subprocess.run(["uv", "build", "--wheel", "--offline", str(src / "python"), "--out-dir", str(dist)], capture_output=True, text=True)
        if r.returncode:
            raise Stop(f"{repo.name}: uv build: {r.stderr.strip()[-400:]}")
        got += dist.glob("*.whl")
    if len(got) != 2 or got[0].name != got[1].name or got[0].read_bytes() != got[1].read_bytes():
        raise Stop(f"{repo.name}: two builds of the wheel differ: {[g.name for g in got]}")
    return got[0]


def cmd_wheels(cut: Cut) -> int:
    home = cut.folder("drishti")
    for name, pin, dist in (("drishti-lake", "lake-wheel.pin", "drishti_lake"), ("drishti-api", "api-wheel.pin", "drishti_client")):
        f = home / "lib" / pin
        text = f.read_text(encoding="utf-8")
        version = re.search(r"(?m)^version=(.+)$", text).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            w = wheel(cut.folder(name), Path(tmp))
            if w.name != f"{dist}-{version}-py3-none-any.whl":
                raise Stop(f"{name} builds {w.name}; lib/{pin} says version {version}")
            data = w.read_bytes()
            (home / "lib" / "wheels").mkdir(parents=True, exist_ok=True)
            (home / "lib" / "wheels" / w.name).write_bytes(data)
        sha = hashlib.sha256(data).hexdigest()
        f.write_text(re.sub(r"(?m)^sha256=.*$", f"sha256={sha}", text), encoding="utf-8")
        print(f"{w.name}: sha256 {sha} in lib/{pin}, the wheel in lib/wheels")
    print("commit both pins in drishti")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["trees", "untrees", "flip", "check", "wheels", "redate", "dates", "later", "rehearse"])
    ap.add_argument("--table", required=True, help="the release's cut table (drill/cut-<release>.toml): never a default")
    ap.add_argument("--parent", help="the folder that holds the repositories")
    ap.add_argument("--from", dest="source", help="trees: the folder whose checkouts give the commits")
    ap.add_argument("--only", default="")
    ap.add_argument("--date", default=None)
    ap.add_argument("--final", action="store_true", help="dates: one day, no `unreleased` (the publish step, before any tag)")
    ap.add_argument("--out", help="flip: the patches go here instead of the screen; rehearse: the folder of the scratch copies (empty or new)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args(argv)
    table = tomllib.loads(Path(a.table).read_text(encoding="utf-8"))
    if a.command == "later":
        for i, s in enumerate(table["later"], 1):
            print(f"{i}. {s['name']}: {s['do']}")
        return 0
    a.date = a.date or (PENDING if table.get("cut_at_start") else datetime.date.today().isoformat())
    if a.command == "flip" and not (DAY.fullmatch(a.date) or a.date == PENDING):
        ap.error(f"--date {a.date}: YYYY-MM-DD or {PENDING}")
    if not a.parent or (a.command in ("trees", "untrees") and not a.source):
        ap.error("--parent is needed" + (", and --from" if a.command in ("trees", "untrees") else ""))
    try:
        if a.command == "rehearse":
            if not (a.out and DAY.fullmatch(a.date)):
                ap.error("rehearse needs --out and --date YYYY-MM-DD")
            return cmd_rehearse(table, a)
        cut = Cut(table, Path(a.parent).resolve(), a.date, {x for x in a.only.split(",") if x} or None)
        if cut.unknown:
            raise Stop(f"--only: the table has no {', '.join(cut.unknown)}")
        return {"trees": lambda: cmd_trees(cut, Path(a.source).resolve()), "untrees": lambda: cmd_untrees(cut, Path(a.source).resolve()), "flip": lambda: cmd_flip(cut, a), "check": lambda: cmd_check(cut), "wheels": lambda: cmd_wheels(cut), "redate": lambda: cmd_redate(cut, a),
                "dates": lambda: cmd_dates(cut, a)}[a.command]()
    except Stop as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
