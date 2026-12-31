# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""`plan`: reads the versions-and-tags table and every precondition of the release script, by reading only (git fetch and ls-remote at most). Nothing is built, tagged or pushed.

Inputs: the commit list (one line a repository: folder repository branch commit [version]), optionally the cut list (same columns: the commits the
test run used), the index repository's platform.yaml at the listed index commit (its row for the release names every tag), and the clones.
Checks, one table row per repository:
  list     every live repository of platform.yaml is listed exactly once, nothing else, each line has a full 40-character commit and at most five columns
  head     the branch head on origin is the listed commit (a moved branch stops the release)
  main     origin/main is an ancestor of the commit (publishing main is a fast-forward), or origin has no main yet: "new" (a first release)
  cut      same as the cut list, or only documents (*.md *.pdf *.pptx *.png *.svg *.jpg) changed since it; anything else stops. In the index, docs/*.xlsx
           (the Jira workbook) and tools/jira/ids.json count as documents too, and platform.yaml may differ only in the release row's date line, from `unreleased` to a day (drill/cut.py redate at publish)
  dates    with a cut table for the release (drill/cut-<release>.toml): `cut.py dates --final` on the clones, every dated line on the publish day
  tag      new / already on this commit (reported as already tagged) / ELSEWHERE (stops: a tag is never moved). The index tag may also sit on the
           release's own index commit, whose parent is the listed commit (a rerun after the index was tagged); its main and branch head may then be that commit
  version  the version the repository carries at the commit equals its tag, and its notes section exists (versions.py)
``problems`` is empty when the release may go on."""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import platform_lib as pl  # noqa: E402
from .settings import ReleaseError
from .versions import check_version

DOC = re.compile(r"\.(md|pdf|pptx|png|svg|jpg)$")
#: the index's Jira workbook and its permanent ids: written at every release, after the cut list too; documents, though not by their suffix
INDEX_DOC = re.compile(r"^(docs/[^/]+\.xlsx|tools/jira/ids\.json)$")
NO_VERSION = {"drishti-platform", "drishti-publication", "drishti-modules"}     # index, publication, catalogue: no version of their own


@dataclass
class Entry:
    dir: str
    repo: str
    branch: str
    sha: str
    version: str = "-"


@dataclass
class Row:
    dir: str
    head: str = ""
    main: str = ""
    cut: str = ""
    tag: str = ""
    version: str = ""
    problems: list = field(default_factory=list)
    already_tagged: bool = False

    def line(self) -> str:
        return f"{self.dir} | {self.head} | main {self.main} | cut {self.cut} | {self.tag} | {self.version}"


def parse_list(text: str, name: str = "list") -> list[Entry]:
    out, seen = [], set()
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        c = line.split()
        if len(c) not in (4, 5):
            raise ReleaseError(f"{name}:{n}: {len(c)} columns, expected: folder repository branch commit [version]")
        if not re.fullmatch(r"[0-9a-f]{40}", c[3]):
            raise ReleaseError(f"{name}:{n}: {c[0]} has no full 40-character commit id")
        d = "drishti-platform-engines" if c[0] == "drishti-engines" else c[0]
        if d in seen:
            raise ReleaseError(f"{name}:{n}: {d} is listed twice")
        seen.add(d)
        out.append(Entry(d, c[1], c[2], c[3], c[4] if len(c) == 5 else "-"))
    return out


def git(clone, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(clone), *args], capture_output=True, text=True)


def clone_of(sources: Path, d: str) -> Path:
    c = sources / d
    if not c.is_dir() and d == "drishti-platform-engines" and (sources / "drishti-engines").is_dir():
        c = sources / "drishti-engines"
    if not c.is_dir():
        raise ReleaseError(f"no clone {c}")
    return c


def tags_of(cfg: dict, release: str, index_sha_text: str | None = None) -> dict[str, str]:
    """folder -> tag for the release row (the index itself gets the release's own name)."""
    tags = {p["repo"]: p["ref"] for p in pl.pinned(cfg, release)}
    tags[pl.index_repo(cfg)] = release
    return tags


def index_config(index_clone: Path, sha: str) -> dict:
    r = git(index_clone, "show", f"{sha}:platform.yaml")
    if r.returncode:
        raise ReleaseError(f"{index_clone}: no platform.yaml at {sha[:10]}")
    return pl.parse_yaml(r.stdout)


def list_problems(cfg: dict, entries: list[Entry]) -> list[str]:
    have = {e.dir for e in entries}
    live = [r for r in cfg.get("mirror") or {} if r not in (cfg.get("archived") or {})]
    return [f"list: {r} is a live repository but not in the list" for r in live if r not in have] +            [f"list: {d} is in the list but is not a live repository of platform.yaml" for d in sorted(have) if d not in live]


#: the subject of the index commit the release script makes on the listed index commit (drill/release-i12.sh, step 3; a kit test holds both equal)
INDEX_SUBJECT = "Index: {release} released; COMPATIBILITY and README regenerated"


def remote_tag(clone: Path, tag: str) -> str:
    return git(clone, "ls-remote", "origin", f"refs/tags/{tag}^{{}}").stdout[:40] or git(clone, "ls-remote", "origin", f"refs/tags/{tag}").stdout[:40]


def own_index_commit(clone: Path, release: str, listed: str, tag: str | None = None) -> str:
    """The release's own index commit, when the index tag already sits on it: a rerun after the index was tagged and pushed (the release goes on).
    It is that commit only when its first parent is the listed commit and its subject is the release script's; '' otherwise (then the tag is elsewhere)."""
    had = remote_tag(clone, tag or release)
    if not had or had == listed:
        return ""
    if git(clone, "cat-file", "-e", f"{had}^{{commit}}").returncode:
        git(clone, "fetch", "-q", "origin", f"refs/tags/{tag or release}:refs/tags/{tag or release}")
    parent = git(clone, "rev-parse", "-q", "--verify", f"{had}^1").stdout.strip()
    subject = git(clone, "log", "-1", "--format=%s", had).stdout.strip()
    return had if parent == listed and subject == INDEX_SUBJECT.format(release=release) else ""


def main_state(clone: Path, sha: str, name: str = "") -> tuple[str, str | None]:
    """(the main column, a problem or None): "ff" when origin/main is an ancestor of the commit; "new" when origin has no main branch at all (a repository's
    first release, Drishti Events in s15: publishing main creates it); a main of origin that the clone has not fetched is a problem, never "new"."""
    name = name or clone.name
    if git(clone, "rev-parse", "-q", "--verify", "refs/remotes/origin/main").returncode:
        heads = git(clone, "ls-remote", "--heads", "origin", "main")
        if heads.returncode:
            return "UNKNOWN", f"{name}: no origin/main in the clone and origin cannot be asked ({heads.stderr.strip()[:80]})"
        if heads.stdout.strip():
            return "NOT FETCHED", f"{name}: origin has a main branch that the clone has not fetched (git fetch origin main)"
        return "new (no main yet: the release creates it)", None
    if git(clone, "merge-base", "--is-ancestor", "origin/main", sha).returncode == 0:
        return "ff", None
    return "NO", f"{name}: origin/main is not an ancestor of {sha[:10]} (main would not fast-forward)"


def check_entry(clone: Path, e: Entry, cut: str | None, tag: str | None, fetch: bool = True, release: str = "") -> Row:
    r = Row(e.dir)
    if fetch:
        f = git(clone, "fetch", "-q", "origin")
        if f.returncode:
            r.problems.append(f"{e.dir}: cannot fetch origin ({f.stderr.strip()[:80]})")
    own = own_index_commit(clone, release, e.sha, tag) if e.dir == "drishti-platform" and release and tag else ""
    head = git(clone, "ls-remote", "origin", f"refs/heads/{e.branch}").stdout[:40]
    r.head = "== " + e.sha[:10] if head == e.sha else f"== the release's index commit {own[:10]}" if own and head == own else \
        f"!= {head[:8] or 'no such branch'} (list {e.sha[:10]})"
    if head != e.sha and not (own and head == own):
        r.problems.append(f"{e.dir}: {e.branch} is {head[:10] or 'missing'} on origin, the list has {e.sha[:10]}")
    if git(clone, "cat-file", "-e", f"{e.sha}^{{commit}}").returncode:
        r.main = "NO COMMIT"
        r.problems.append(f"{e.dir}: commit {e.sha[:10]} is not in the clone")
        return r
    r.main, problem = main_state(clone, own or e.sha, e.dir)
    if problem:
        r.problems.append(problem)
    k = cut or e.sha
    if k == e.sha:
        r.cut = "same"
    elif git(clone, "merge-base", "--is-ancestor", k, e.sha).returncode == 0:
        non = [f for f in git(clone, "diff", "--name-only", k, e.sha).stdout.split() if not DOC.search(f) and not (e.dir == "drishti-platform" and INDEX_DOC.search(f))]
        if non == ["platform.yaml"] and e.dir == "drishti-platform" and \
                pl.publish_date_only(git(clone, "show", f"{k}:platform.yaml").stdout, git(clone, "show", f"{e.sha}:platform.yaml").stdout, release):
            non = []                         # the publish day of the release row, written by cut.py redate: the only change of platform.yaml since the cut
        r.cut = f"docs since {k[:8]}" + (f", NON-DOC: {' '.join(non)}" if non else "")
        if non:
            r.problems.append(f"{e.dir}: files other than documents changed since the cut {k[:8]}: {' '.join(non[:5])}")
    else:
        r.cut = f"NOT AFTER {k[:8]}"
        r.problems.append(f"{e.dir}: {e.sha[:10]} is not after the cut {k[:8]}")
    if not tag:
        r.tag = "no tag in platform.yaml"
        r.problems.append(f"{e.dir}: the release row names no tag")
        return r
    had = remote_tag(clone, tag)
    if not had:
        r.tag = f"tag {tag} new"
    elif own and had == own:
        r.tag = f"tag {tag} on the release's own index commit {own[:10]} (its parent is the listed commit: the release goes on)"
        r.already_tagged = True
    elif had == e.sha:
        r.tag = f"tag {tag} on this commit (already tagged)"
        r.already_tagged = True
    else:
        r.tag = f"tag {tag} ELSEWHERE {had[:8]}"
        r.problems.append(f"{e.dir}: tag {tag} exists on {had[:8]}, not on {e.sha[:10]}; a tag is never moved")
    if e.dir in NO_VERSION:
        r.version = "no version check (index/catalogue/publication)"
    else:
        try:
            v, _ = check_version(clone, e.sha, e.dir, tag, e.version)
            r.version = f"version = tag ({v}), notes ok"
        except ReleaseError as x:
            r.version = str(x)
            r.problems.append(str(x))
    return r


def plan(sources: Path, shas_text: str, release: str, cut_text: str | None = None, fetch: bool = True, rehearsal: bool = False) -> tuple[list[Row], list[str]]:
    entries = parse_list(shas_text, "shas")
    cuts = {e.dir: e.sha for e in parse_list(cut_text, "cut")} if cut_text else {}
    ix = next((e for e in entries if e.dir == "drishti-platform"), None)
    if not ix:
        raise ReleaseError("the list has no line for the index repository (drishti-platform)")
    cfg = index_config(clone_of(sources, "drishti-platform"), ix.sha)
    if release not in cfg.get("releases", {}):
        raise ReleaseError(f"platform.yaml at the index commit has no release row {release}")
    tags = tags_of(cfg, release)
    problems = list_problems(cfg, entries) + [f"platform.yaml: {x}" for x in pl.app_row_problems(cfg)]
    rows = []
    for e in entries:
        try:
            clone = clone_of(sources, e.dir)
        except ReleaseError as x:
            rows.append(Row(e.dir, problems=[str(x)]))
            continue
        rows.append(check_entry(clone, e, cuts.get(e.dir), tags.get(e.repo) or tags.get(e.dir), fetch, release))
    for r in rows:
        problems += r.problems
    return rows, problems + dates_problems(sources, release, rehearsal)


def dates_problems(sources: Path, release: str, rehearsal: bool = False) -> list[str]:
    """`cut.py dates --final` when the release has a cut table: no dated line may still say `unreleased`, and all hold one day (the release page prints it).
    A rehearsal (before the publish day, whose redate has not happened yet) proves the same on scratch copies instead: `cut.py rehearse` dates them
    with today and runs `dates --final` and the documents rows there; the sources are never written."""
    table = Path(__file__).resolve().parents[1] / "drill" / f"cut-{release}.toml"
    if not table.is_file():
        return []
    if rehearsal:
        import tempfile
        import time
        with tempfile.TemporaryDirectory(prefix=f"rehearse-dates-{release}-") as tmp:
            r = subprocess.run([sys.executable, str(table.parent / "cut.py"), "rehearse", "--table", str(table), "--parent", str(sources),
                                "--date", time.strftime("%F"), "--out", str(Path(tmp) / "copies")], capture_output=True, text=True)
        if r.returncode == 0:
            return []
        said = [x for x in (r.stdout + r.stderr).splitlines() if x.startswith(("rehearse: FAIL", "dates: FAIL", "STOP"))]
        return [f"dates (rehearsed on copies): {(said[-1] if said else (r.stdout + r.stderr).strip()[-200:])} (drill/cut.py rehearse)"]
    r = subprocess.run([sys.executable, str(table.parent / "cut.py"), "dates", "--final", "--table", str(table), "--parent", str(sources)], capture_output=True, text=True)
    if r.returncode == 0:
        return []
    said = [x for x in (r.stdout + r.stderr).splitlines() if x.startswith(("dates: FAIL", "STOP"))]
    return [f"dates: {(said[-1] if said else (r.stdout + r.stderr).strip()[-200:]).removeprefix('dates: ')} (drill/cut.py dates --final)"]
