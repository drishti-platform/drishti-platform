# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The documents of a release, checked before it is published (docs mode): one row group per item D1-D10 of the release checklist. Reads only.

  D1  index README     markers for the current release and Recent releases; the release's own index commit (in the dry run's everything zip) names the release
                       as current, first in Recent releases; the hand-written parts name no earlier release; regenerated with the row released, it names it
  D2  org profile      the organisation page (a checkout's profile/README.md, else GitHub's copy) regenerated with the row released names the release as current
                       and first in Recent releases; make_compatibility.py --check is clean (the live page after the publication: check_release.py)
  D3  repo READMEs     every repository whose pin moved since the previous release names its new version in its README.md, and no line calls an older one current
  D4  notes, CHANGELOGs every moved repository has notes for its version (release/versions.py) with a date in their heading; no released repository's
                       CHANGELOG or RELEASE_NOTES heading, nor its README, says "unreleased"
  D5  CONFIGURATION    the server jar in drishti/lib is built from the drishti checkout's commit (drill/jar_stamp.py), and tools/settings_catalogue.py --check passes with it
  D6  ROADMAP, COMPATIBILITY, platform.yaml   make_compatibility.py --check (and make_start_here.py --check) clean; the release row has its date and a COMPATIBILITY row;
                       ROADMAP.md carries its generated line
  D7  Jira workbook    docs/Drishti_Jira_Traceability.xlsx changed since the previous release and names the release; tools/jira/ids.json keeps every id it had there
  D8  decks            the publication's decks changed since the previous release; each has chapter openers and no release number (the publication's own lint patterns)
  D9  release zip      the dry run's everything zip holds every repository of the commit list and of the row, the release files, and a release page linking every product
  D10 docs and links   no old version literal (drill/cut.py check), no process word (drill/doors.py), no plan code or personal path in a line of a public *.md added
                       since the previous release, the documentation checks (corpus, bring-your-data pages, consolidation, boundary, caps), the doors table(s) with no red

python -m release docs --release s15 --settings R/release.ini [--shas R/lists/shas.txt] [--only D1,D3]
python check_release.py --release s15 --docs --parent <cut checkouts> [--release-dir R] [--only D1,D3]
`release publish` runs every row first and refuses on any FAIL. A row that cannot read its input is a FAIL with the reason, never a pass."""
from __future__ import annotations

import copy
import html
import importlib
import json
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

INDEX = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(INDEX), str(INDEX / "drill")]
import make_compatibility as mc  # noqa: E402
import platform_lib as pl  # noqa: E402
from . import plan as planmod  # noqa: E402
from .versions import check_version  # noqa: E402

ROWS = ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
UNRELEASED = re.compile(r"\bunreleased\b", re.I)
CURRENT_WORDS = re.compile(r"\b(current|latest|status|version)\b", re.I)
README_CURRENT = re.compile(r"(?m)^\*\*Current release: \[?([^\]*\s]+)")
WORKBOOK, IDS = "docs/Drishti_Jira_Traceability.xlsx", "tools/jira/ids.json"
ZIP_FILES = ("RELEASE.yaml", "RELEASE_PAGE.md", "DOCS.md", "SHA-256SUMS", "build_all.py", "platform.yaml")
#: plan codes: branch names of a sprint, its working files and folders
PLAN = re.compile(r"(?<![\w/.-])(?:wip/)?[si]1\d[a-z]?/[a-z][\w.-]*|\b[si]1\d[a-z]?-(?:lane|drill|cut|int|batch|wave|carry-in|plan|design|review|gate)\b"
                  r"|drishti-lanes|drishti-bench-scratch|\bcarry-in\b|\bplans/[\w.-]+\.md\b|\bS1\d\b")


def personal() -> re.Pattern:
    """Paths of one machine: this home folder, the working folders under ~, and the IDE folders under any /home/<name>."""
    home = re.escape(str(Path.home()))
    return re.compile(rf"{home}(?![\w.-])|~/(?:IdeaProjects|PycharmProjects|drishti-bench-scratch|\.cache/drishti-lanes)\b"
                      r"|/home/[a-z][\w.-]*/(?:IdeaProjects|PycharmProjects|Documents|Downloads)\b|/Users/[A-Za-z][\w.-]*/|\b[A-Z]:\\Users\\[A-Za-z]")


@dataclass
class Ctx:
    release: str
    sources: Path                          # the cut checkouts, one per repository (folder names as in platform.yaml)
    work: Path | None = None               # the release's work folder: the dry run's bundles are in <work>/release-<release>-dry/bundles
    rdir: Path | None = None               # the release folder (lists/, evidence/)
    shas: Path | None = None               # the commit list (default <rdir>/lists/shas.txt)
    python: str = sys.executable
    profile: Path | None = None            # a checkout's profile/README.md of the organisation page (default <sources>/.github/..., else GitHub's copy)
    get: Callable | None = None            # GitHub reader (GET) for the live organisation page
    environ: dict = field(default_factory=lambda: dict(os.environ))
    memo: dict = field(default_factory=dict)

    @property
    def index(self) -> Path:
        return planmod.clone_of(self.sources, "drishti-platform")

    @property
    def root(self) -> Path:
        """The folder whose subfolders are real clones: the sources, or the drill root its links point into."""
        fw = self.sources / "drishti"
        return Path(os.path.realpath(fw)).parent if fw.is_symlink() else self.sources

    @property
    def cfg(self) -> dict:
        if "cfg" not in self.memo:
            self.memo["cfg"] = pl.load(self.index / "platform.yaml")
        return self.memo["cfg"]


Row = tuple[str, bool, str]


# ------------------------------------------------------------------------------------------------ helpers
def git(repo: Path, *a: str) -> str | None:
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def run(cmd: list[str], cwd: Path, env: dict | None = None, timeout: int = 600) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as e:
        return 124, str(e)
    return r.returncode, (r.stdout + r.stderr).strip()


def tail(text: str, n: int = 3) -> str:
    return " | ".join(x.strip() for x in text.splitlines()[-n:] if x.strip())[:400]


def few(items: list[str], n: int = 5) -> str:
    return "; ".join(items[:n]) + (f" (+{len(items) - n} more)" if len(items) > n else "")


def previous(cfg: dict, release: str) -> str | None:
    """The newest released row below the release (rows run newest first)."""
    order = list(cfg["releases"])
    return next((r for r in order[order.index(release) + 1:] if cfg["releases"][r].get("status") == "released"), None)


def flipped(cfg: dict, release: str) -> dict:
    """platform.yaml as the release script makes it: the row released (with its date)."""
    c = copy.deepcopy(cfg)
    c["releases"][release]["status"] = "released"
    return c


def forms(ref: str) -> set[str]:
    """The ways a document writes the version of a tag: v1.2.0, 1.2.0; the framework's v2.9.11.i_15 also as 2.9.11.i15."""
    v = ref[1:] if ref.startswith("v") else ref
    return {x for x in (ref, v, mc.version(ref), v.replace(".i_", ".i")) if x}


def names(text: str, form: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(form)}(?![\w-]|\.\d)", text) is not None


def clone(ctx: Ctx, repo: str) -> Path | None:
    try:
        return planmod.clone_of(ctx.sources, repo)
    except Exception:
        return None


def moved(ctx: Ctx) -> list[tuple[dict, str | None]]:
    """(pin, the previous release's ref) of every versioned repository whose pin moved since the previous release (a first release: None)."""
    cfg = ctx.cfg
    prev = cfg["releases"].get(previous(cfg, ctx.release) or "", {})
    return [(p, prev.get(p["key"])) for p in pl.pinned(cfg, ctx.release) if p["kind"] not in ("catalogue", "publication") and prev.get(p["key"]) != p["ref"]]


def zip_path(ctx: Ctx) -> Path | None:
    return ctx.work / f"release-{ctx.release}-dry" / "bundles" / f"drishti-everything-{ctx.release}-source.zip" if ctx.work else None


def zip_text(z: zipfile.ZipFile, name: str) -> str | None:
    try:
        return z.read(name).decode("utf-8", errors="replace")
    except KeyError:
        return None


def outside_blocks(text: str) -> str:
    """The text with every generated block (between platform:<key>:begin and :end) taken out."""
    return re.sub(r"<!-- platform:([\w-]+):begin.*?<!-- platform:\1:end -->", "", text, flags=re.S)


def first_recent(text: str) -> str | None:
    """The release of the first row of a Recent releases table."""
    part = text.split("### Recent releases", 1)
    m = re.search(r"(?m)^\| \*{0,2}\[([^\]]+)\]", part[1]) if len(part) == 2 else None
    return m.group(1) if m else None


# ------------------------------------------------------------------------------------------------ D1
def d1(ctx: Ctx) -> list[Row]:
    rows, rel = [], ctx.release
    text = (ctx.index / "README.md").read_text(encoding="utf-8") if (ctx.index / "README.md").is_file() else ""
    missing = [k for k in ("current", "releases") if mc.BEGIN.format(k) not in text or mc.END.format(k) not in text]
    rows.append(("index README blocks", not missing, "current release and Recent releases are generated blocks" if not missing else
                 f"README.md has no generated block {', '.join(missing)} (make_compatibility.py writes only between its markers)"))
    prev = previous(ctx.cfg, rel)
    stale = [f"README.md:{n}" for n, line in enumerate(outside_blocks(text).splitlines(), 1) if prev and re.search(rf"(?<![\w.]){re.escape(prev)}(?![\w])", line)]
    rows.append(("index README prose", not stale, f"no hand-written line names {prev}" if not stale else f"names the previous release {prev}: {few(stale)}"))
    f = flipped(ctx.cfg, rel)
    gen_cur, gen_recent = README_CURRENT.search(mc.current(f)), first_recent(mc.recent(f))
    ok = bool(gen_cur) and gen_cur.group(1) == rel and gen_recent == rel
    rows.append(("index README regenerated", ok, f"with {rel} released it names {rel} as current and first in Recent releases" if ok else
                 f"with {rel} released it names {gen_cur and gen_cur.group(1)} as current and {gen_recent} first (is {rel} the top row of platform.yaml?)"))
    zp = zip_path(ctx)
    if zp and zp.is_file():
        with zipfile.ZipFile(zp) as z:
            ztext = zip_text(z, "drishti-platform/README.md") or ""
        cur, top = README_CURRENT.search(ztext), first_recent(ztext)
        ok = bool(cur) and cur.group(1) == rel and top == rel
        rows.append(("index README of the release", ok, f"{zp.name}: drishti-platform/README.md names {rel} as current and first in Recent releases" if ok else
                     f"{zp.name}: drishti-platform/README.md names {cur and cur.group(1)} as current, {top} first in Recent releases"))
    else:
        rows.append(("index README of the release", False, f"no dry-run everything zip {zp}: run `python -m release dry-run` (or rehearse) on this list first"))
    return rows


# ------------------------------------------------------------------------------------------------ D2
def compat_check(ctx: Ctx) -> tuple[bool, str]:
    if "compat" not in ctx.memo:
        rc, out = run([ctx.python, "make_compatibility.py", "--check"], ctx.index)
        ctx.memo["compat"] = (rc == 0, "make_compatibility.py --check clean" if rc == 0 else tail(out))
    return ctx.memo["compat"]


def d2(ctx: Ctx) -> list[Row]:
    import publish_profile as pp
    rel = ctx.release
    page = ctx.profile or ctx.sources / ".github" / pp.PAGE
    if page.is_file():
        text, where = page.read_text(encoding="utf-8"), str(page)
    else:
        text, where = pp.content_of((ctx.get or pp.gh_get)(f"repos/{pp.ORG}/.github/contents/{pp.PAGE}")), "GitHub's copy"
    rows = []
    if not text:
        rows.append(("organisation page", False, f"the organisation page could not be read ({page} does not exist, and GitHub's copy did not answer)"))
    else:
        try:
            new = mc.write_profile(flipped(ctx.cfg, rel), text)
            cur, top = pp.CURRENT.search(new), first_recent(new)
            ok = bool(cur) and cur.group(1) == rel and top == rel
            rows.append(("organisation page", ok, f"{where} regenerated names {rel} as current and first in Recent releases" if ok else
                         f"{where} regenerated names {cur and cur.group(1)} as current, {top} first"))
        except pl.PlatformError as e:
            rows.append(("organisation page", False, f"{where}: {e} (publish_profile.py could not write it)"))
    ok, why = compat_check(ctx)
    rows.append(("generated index files", ok, why))
    return rows


# ------------------------------------------------------------------------------------------------ D3
def d3(ctx: Ctx) -> list[Row]:
    bad, seen = [], 0
    for p, old in moved(ctx):
        c = clone(ctx, p["repo"])
        readme = c / "README.md" if c else None
        if not readme or not readme.is_file():
            bad.append(f"{p['repo']}: no checkout or no README.md")
            continue
        seen += 1
        text, new, olds = readme.read_text(encoding="utf-8", errors="replace"), forms(p["ref"]), forms(old) if old else set()
        if not any(names(text, x) for x in new):
            bad.append(f"{p['repo']}/README.md names no {mc.version(p['ref'])}")
        for n, line in enumerate(text.splitlines(), 1):
            if CURRENT_WORDS.search(line) and any(names(line, x) for x in olds) and not any(names(line, x) for x in new):
                bad.append(f"{p['repo']}/README.md:{n} names {mc.version(old)} as {CURRENT_WORDS.search(line).group(1).lower()}")
    return [("repository READMEs", not bad, f"{seen} moved repositories name their new version" if not bad else few(bad, 6))]


# ------------------------------------------------------------------------------------------------ D4
def unreleased_lines(repo: Path) -> list[str]:
    out = []
    for name in ("CHANGELOG.md", "RELEASE_NOTES.md", "README.md"):
        f = repo / name
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else [], 1):
            if UNRELEASED.search(line) and (name == "README.md" or line.startswith("#")):
                out.append(f"{repo.name}/{name}:{n}")
    return out


def d4(ctx: Ctx) -> list[Row]:
    bad, n = [], 0
    for p, _ in moved(ctx):
        c = clone(ctx, p["repo"])
        if c is None or p["repo"] in planmod.NO_VERSION:
            bad += [f"{p['repo']}: no checkout"] if c is None else []
            continue
        try:
            _, body = check_version(c, (git(c, "rev-parse", "HEAD") or "HEAD").strip(), p["repo"], p["ref"])
            n += 1
            if not DATE.search(" ".join(body.splitlines()[:3])):
                bad.append(f"{p['repo']}: the notes of {mc.version(p['ref'])} carry no date in their heading")
        except Exception as e:
            bad.append(str(e))
    rows = [("release notes", not bad, f"{n} moved repositories have dated notes for their version" if not bad else few(bad))]
    repos = {p["repo"] for p in pl.pinned(ctx.cfg, ctx.release)} | {"drishti-platform"}
    left = [x for r in sorted(repos) if (c := clone(ctx, r)) for x in unreleased_lines(c)]
    rows.append(("no unreleased", not left, f"no CHANGELOG or notes heading, nor README, of {len(repos)} repositories says unreleased" if not left else
                 f"says unreleased: {few(left)} (drill/cut.py redate writes the publish day)"))
    return rows


# ------------------------------------------------------------------------------------------------ D5, D10 (the framework's documentation checks)
def framework_checks(ctx: Ctx) -> list[Row]:
    if "fw" not in ctx.memo:
        import prechecks
        c = SimpleNamespace(root=ctx.root, env={"DRISHTI_PYTHON": ctx.python}, environ=ctx.environ, unjudged=[])
        ctx.memo["fw"] = prechecks.docs_checks(c)
    return ctx.memo["fw"]


def d5(ctx: Ctx) -> list[Row]:
    import jar_stamp
    fw = ctx.root / "drishti"
    jars = sorted((fw / "lib").glob("drishti-server*exec.jar"), key=lambda p: p.stat().st_mtime)
    head = (git(fw, "rev-parse", "HEAD") or "").strip()
    why = jar_stamp.judge(jars[-1], head, fw) if jars else f"no server jar in {fw / 'lib'}"
    rows = [("server jar of the commit", not why, f"{jars[-1].name} is built from drishti {head[:12]} (or an earlier commit that differs in CHANGELOG.md only)" if not why else why)]
    for name, ok, detail in framework_checks(ctx):
        if name == "settings catalogue":
            judged = not detail.startswith("NOT judged")
            rows.append(("CONFIGURATION (settings catalogue)", ok and judged, detail if judged else "not judged: settings_catalogue.py found no server jar"))
    return rows if len(rows) == 2 else rows + [("CONFIGURATION (settings catalogue)", False, "the settings catalogue check did not run")]


# ------------------------------------------------------------------------------------------------ D6
def d6(ctx: Ctx) -> list[Row]:
    rows = [("COMPATIBILITY, README, ROADMAP generated", *compat_check(ctx))]
    if (ctx.index / "make_start_here.py").is_file():
        rc, out = run([ctx.python, "make_start_here.py", "--check"], ctx.index)
        rows.append(("START_HERE generated", rc == 0, "make_start_here.py --check clean" if rc == 0 else tail(out)))
    row = ctx.cfg["releases"].get(ctx.release) or {}
    date, status = str(row.get("date", "")), row.get("status")
    ok = bool(DATE.fullmatch(date)) and status in ("pending", "released")
    rows.append(("release row", ok, f"{ctx.release}: {status}, dated {date}" if ok else
                 f"{ctx.release}: status {status}, date {date or 'none'} (drill/cut.py redate --date <day> --commit writes the publish day)"))
    compat = (ctx.index / "COMPATIBILITY.md").read_text(encoding="utf-8") if (ctx.index / "COMPATIBILITY.md").is_file() else ""
    roadmap = (ctx.index / "ROADMAP.md").read_text(encoding="utf-8") if (ctx.index / "ROADMAP.md").is_file() else ""
    have = f"| {ctx.release} |" in compat, mc.BEGIN.format("roadmap") in roadmap
    rows.append(("COMPATIBILITY row and ROADMAP line", all(have), f"COMPATIBILITY.md has the {ctx.release} row; ROADMAP.md its generated line" if all(have) else
                 ("" if have[0] else f"COMPATIBILITY.md has no {ctx.release} row; ") + ("" if have[1] else "ROADMAP.md has no generated roadmap block")))
    return rows


# ------------------------------------------------------------------------------------------------ D7
def workbook_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        return "\n".join(html.unescape(s) for n in z.namelist() if re.match(r"xl/(sharedStrings|worksheets/sheet\d+)\.xml$", n)
                         for s in re.findall(r"<t[^>]*>([^<]*)</t>", z.read(n).decode("utf-8", errors="replace")))


def d7(ctx: Ctx) -> list[Row]:
    ix, rel, prev = ctx.index, ctx.release, previous(ctx.cfg, ctx.release)
    rows = []
    book = ix / WORKBOOK
    if not book.is_file():
        return [("Jira workbook", False, f"no {WORKBOOK} in the index"), ("Jira ids", False, "not judged: no workbook")]
    if prev and git(ix, "rev-parse", "-q", "--verify", f"refs/tags/{prev}") is None:
        return [("Jira workbook", False, f"the index checkout has no tag {prev}: git fetch --tags"), ("Jira ids", False, f"not judged: no tag {prev}")]
    same = prev is not None and subprocess.run(["git", "-C", str(ix), "diff", "--quiet", prev, "--", WORKBOOK]).returncode == 0
    try:
        named, why = re.search(rf"(?<![\w.]){re.escape(rel)}(?![\w])", workbook_text(book), re.I) is not None, f"names no {rel}"
    except (zipfile.BadZipFile, OSError) as e:
        named, why = False, f"cannot be read ({e})"
    ok = named and not same
    rows.append(("Jira workbook", ok, f"{WORKBOOK} changed since {prev} and names {rel}" if ok else
                 f"{WORKBOOK}: " + "; ".join(x for x in (f"unchanged since {prev}" if same else "", "" if named else why) if x)))
    try:
        now = json.loads((ix / IDS).read_text(encoding="utf-8"))
        then = json.loads(git(ix, "show", f"{prev}:{IDS}") or "{}") if prev else {}
    except (OSError, ValueError) as e:
        return rows + [("Jira ids", False, f"{IDS}: {e}")]
    lost = [f"{k}: {key}" for k in ("items", "epics") for key, v in (then.get(k) or {}).items() if (now.get(k) or {}).get(key) != v]
    rows.append(("Jira ids", not lost, f"{IDS} keeps every id of {prev} ({sum(len(now.get(k) or {}) for k in ('items', 'epics'))} now)" if not lost else
                 f"{IDS} lost or changed {len(lost)} id(s) of {prev}: {few(lost, 3)} (ids are permanent: map a changed summary by hand)"))
    return rows


# ------------------------------------------------------------------------------------------------ D8
def deck_text(path: Path) -> tuple[str, int]:
    """(the text of every slide, notes page and document property, with alt texts; the number of chapter openers)."""
    parts, openers = [], 0
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if not re.match(r"(ppt/slides/slide\d+|ppt/notesSlides/notesSlide\d+|docProps/\w+)\.xml$", n):
                continue
            x = z.read(n).decode("utf-8", errors="replace")
            openers += n.startswith("ppt/slides/") and 'name="Chapter name"' in x
            parts += [html.unescape(s) for s in re.findall(r">([^<]+)<", x) if s.strip()] + [html.unescape(s) for s in re.findall(r'(?:descr|title)="([^"]+)"', x)]
    return "\n".join(parts), openers


def release_hits(pub: Path) -> Callable[[str], list]:
    """The publication's own release-number patterns (decks/_shared/lint.py: one home)."""
    sys.path.insert(0, str(pub / "decks"))
    try:
        for m in [m for m in sys.modules if m == "_shared" or m.startswith("_shared.")]:
            del sys.modules[m]
        return importlib.import_module("_shared.lint").release_hits
    finally:
        sys.path.remove(str(pub / "decks"))


def d8(ctx: Ctx) -> list[Row]:
    pin = next((p for p in pl.pinned(ctx.cfg, ctx.release) if p["kind"] == "publication"), None)
    pub = clone(ctx, pin["repo"]) if pin else None
    if pub is None:
        return [("decks", False, "no publication checkout among the sources")]
    decks = [x for x in (git(pub, "ls-files", "*.pptx") or "").split() if x]
    if not decks:
        return [("decks", False, f"{pub.name} tracks no deck")]
    prev = ctx.cfg["releases"].get(previous(ctx.cfg, ctx.release) or "", {}).get(pin["key"])
    changed = git(pub, "diff", "--name-only", prev, "HEAD", "--", "*.pptx") if prev else "new"
    rows = [("decks refreshed", bool(changed and changed.strip()), f"{len((changed or '').split())} deck(s) changed since {prev}" if changed and changed.strip() else
             f"no deck changed since {prev}" + ("" if changed is not None else f" (no {prev} in {pub.name}: git fetch --tags)"))]
    try:
        hits = release_hits(pub)
    except Exception as e:
        return rows + [("deck chapters and release numbers", False, f"the publication's lint patterns could not be read: {type(e).__name__}: {e}")]
    bad = []
    for d in decks:
        try:
            text, openers = deck_text(pub / d)
        except (zipfile.BadZipFile, OSError) as e:
            bad.append(f"{d}: {e}")
            continue
        bad += [f"{d}: no chapter opener"] if not openers else []
        bad += [f"{d}: release number near character {h[0]}" for h in hits(text)[:1]]
    rows.append(("deck chapters and release numbers", not bad, f"{len(decks)} decks: chapters, no release number" if not bad else few(bad)))
    return rows


# ------------------------------------------------------------------------------------------------ D9
def listed_repos(ctx: Ctx) -> list[str]:
    f = ctx.shas or (ctx.rdir / "lists" / "shas.txt" if ctx.rdir else None)
    if not f or not Path(f).is_file():
        return []
    return [e.repo for e in planmod.parse_list(Path(f).read_text(encoding="utf-8"), "shas")]


def d9(ctx: Ctx) -> list[Row]:
    zp = zip_path(ctx)
    if not zp or not zp.is_file():
        return [("everything zip", False, f"no dry-run everything zip {zp}: run `python -m release dry-run` (or rehearse) on this list first")]
    cfg, items = ctx.cfg, pl.pinned(ctx.cfg, ctx.release)
    listed = listed_repos(ctx)
    with zipfile.ZipFile(zp) as z:
        names = z.namelist()
        page = zip_text(z, "RELEASE_PAGE.md") or ""
    folders = {n.split("/", 1)[0] for n in names if "/" in n}
    need = set(listed) | {p["repo"] for p in items} | {pl.index_repo(cfg)} | set(pl.missing_live(cfg, set()))
    gone = sorted(need - folders) + [f for f in ZIP_FILES if f not in names]
    rows = [("everything zip", bool(listed) and not gone, f"{zp.name}: {len(names)} members, every one of {len(need)} repositories and the release files" if listed and not gone else
             ("no commit list (lists/shas.txt) to check it against; " if not listed else "") + (f"missing: {few(gone, 8)}" if gone else ""))]
    base = f"{cfg['url_base']}/"
    unlinked = [f"{p['repo']} {p['ref']}" for p in items if f"{base}{p['repo']}/releases/tag/{p['ref']}" not in page and f"{base}{p['repo']}/tree/{p['ref']}" not in page]
    rows.append(("release page links", bool(page) and not unlinked, f"RELEASE_PAGE.md links all {len(items)} products at their pins" if page and not unlinked else
                 "the zip has no RELEASE_PAGE.md" if not page else f"RELEASE_PAGE.md does not link: {few(unlinked)}"))
    return rows


# ------------------------------------------------------------------------------------------------ D10
#: copies of other repositories' documents, scanned where they are written
COPIES = "docs/products/"
#: the line a tutorial keeps where a picture is still to be taken: *(screenshot ...)*
SHOT = re.compile(r"(?i)\*\(\s*screenshot\b")


def screenshot_places(repo: Path) -> list[str]:
    """file:line of every screenshot placeholder of a tracked *.md (whenever it was written: it ships)."""
    return [f"{f}:{n}" for f in (git(repo, "ls-files", "*.md") or "").splitlines() if not f.startswith(COPIES) and (repo / f).is_file()
            for n, t in enumerate((repo / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1) if SHOT.search(t)]


def added_md_lines(repo: Path, since: str | None) -> list[tuple[str, int, str]]:
    """(file, line, text) of every line of a tracked *.md added since the tag (a repository's first release, or a tag it lacks: every line)."""
    if since and git(repo, "rev-parse", "-q", "--verify", f"{since}^{{commit}}"):
        out, f, n = [], "", 0
        for line in (git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", since, "HEAD", "--", "*.md") or "").splitlines():
            if line.startswith("+++ "):
                f = line[6:] if line.startswith("+++ b/") else ""
            elif line.startswith("@@"):
                n = int(re.search(r"\+(\d+)", line).group(1))
            elif line.startswith("+") and f:
                out.append((f, n, line[1:]))
                n += 1
        return out
    return [(f, n, t) for f in (git(repo, "ls-files", "*.md") or "").split() if (repo / f).is_file()
            for n, t in enumerate((repo / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1)]


def public_lines(repo: Path, since: str | None) -> list[tuple[str, int, str]]:
    return [x for x in added_md_lines(repo, since) if not x[0].startswith(COPIES)]


def d10(ctx: Ctx) -> list[Row]:
    import doors
    rows = []
    table = INDEX / "drill" / f"cut-{ctx.release}.toml"
    if table.is_file():
        rc, out = run([ctx.python, str(INDEX / "drill" / "cut.py"), "check", "--table", str(table), "--parent", str(ctx.root)], INDEX)
        rows.append(("no old version literal", rc == 0, "drill/cut.py check passes" if rc == 0 else tail(out)))
    else:
        rows.append(("no old version literal", False, f"no {table.name}: the release has no cut table"))
    try:
        name, ok, detail = doors.process_words(SimpleNamespace(root=ctx.root))
        rows.append((name, ok, detail))
    except Exception as e:
        rows.append(("process words", False, f"{type(e).__name__}: {e}"[:300]))
    prev = ctx.cfg["releases"].get(previous(ctx.cfg, ctx.release) or "", {})
    tags = {p["repo"]: prev.get(p["key"]) for p in pl.pinned(ctx.cfg, ctx.release)} | {pl.index_repo(ctx.cfg): previous(ctx.cfg, ctx.release)}
    mine, codes, paths, shots = personal(), [], [], []
    for repo, tag in sorted(tags.items()):
        c = clone(ctx, repo)
        shots += [f"{repo}/{x}" for x in screenshot_places(c)] if c else []
        for f, n, text in public_lines(c, tag) if c else []:
            (codes.append(f"{repo}/{f}:{n} {PLAN.search(text).group(0)}") if PLAN.search(text) else None)
            (paths.append(f"{repo}/{f}:{n}") if mine.search(text) else None)
    rows.append(("no plan code", not codes, "no line of a public *.md added since the previous release holds a plan code" if not codes else few(codes)))
    rows.append(("no personal path", not paths, "no line of a public *.md added since the previous release holds a path of one machine" if not paths else few(paths)))
    rows.append(("no screenshot placeholder", not shots, "no *.md holds a screenshot placeholder" if not shots else f"{len(shots)}: {few(shots)}"))
    rows += [(n, ok and not d.startswith("NOT judged"), d) for n, ok, d in framework_checks(ctx) if n != "settings catalogue"]      # docs mode judges, or fails
    rows.append(doors_tables(ctx))
    return rows


def doors_tables(ctx: Ctx) -> Row:
    """The doors table(s) of the release (drishti.py doors --json, kept in <release folder>/evidence): at least one, rows in each, no red."""
    found = sorted((ctx.rdir / "evidence").rglob("doors*.json")) + sorted(ctx.rdir.glob("doors*.json")) if ctx.rdir else []
    if not found:
        return ("doors links", False, f"no doors table (doors*.json) in {ctx.rdir and ctx.rdir / 'evidence'}: drishti.py doors --json <file> on the upgraded stack")
    bad = []
    for f in found:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            reds = [r for r in d.get("rows") or [] if not r.get("ok")]
            bad += [f"{f.name}: no rows"] if not d.get("rows") else [f"{f.name}: {len(reds)} red ({reds[0].get('module')} {reds[0].get('kind')} {reds[0].get('door')})"] if reds else []
        except (OSError, ValueError, AttributeError) as e:
            bad.append(f"{f.name}: {e}")
    return ("doors links", not bad, f"{len(found)} doors table(s), no red" if not bad else few(bad))


CHECKS = {"D1": d1, "D2": d2, "D3": d3, "D4": d4, "D5": d5, "D6": d6, "D7": d7, "D8": d8, "D9": d9, "D10": d10}
TITLES = {"D1": "index README", "D2": "org profile", "D3": "repo READMEs", "D4": "notes + CHANGELOGs", "D5": "CONFIGURATION", "D6": "ROADMAP / COMPATIBILITY / platform.yaml",
          "D7": "Jira workbook", "D8": "deck", "D9": "release page + zip", "D10": "docs + links"}


def run_rows(ctx: Ctx, only: list[str] | None = None, say=print) -> list[tuple[str, str, bool, str]]:
    """Every row of the chosen items; a row that raises is a FAIL with the reason."""
    out = []
    for rid in only or ROWS:
        try:
            got = CHECKS[rid](ctx)
        except Exception as e:
            got = [(TITLES[rid], False, f"not judged: {type(e).__name__}: {e}"[:400])]
        for name, ok, detail in got:
            say(f"docs: {'OK  ' if ok else 'FAIL'} {rid} {name}: {detail}")
            out.append((rid, name, ok, detail))
    bad = [r for r in out if not r[2]]
    say(f"docs: {ctx.release}: {'all ' + str(len(out)) + ' rows OK' if not bad else str(len(bad)) + ' of ' + str(len(out)) + ' rows FAIL'} ({', '.join(only or ROWS)})")
    return out


def parse_only(text: str | None) -> list[str] | None:
    if not text:
        return None
    got = [x.strip().upper() for x in text.split(",") if x.strip()]
    unknown = [x for x in got if x not in CHECKS]
    if unknown:
        raise ValueError(f"no docs row {', '.join(unknown)} (rows: {', '.join(ROWS)})")
    return got
