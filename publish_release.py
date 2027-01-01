# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Publishes one platform release to GitHub from platform.yaml: DRY RUN BY DEFAULT (prints the command list; changes nothing).

python publish_release.py --release i11.3 [--assets <folder of built assets>] [--known-limitations FILE] [--execute]

Order (the index release is published LAST, with --latest, so it is never visible before everything it links exists):
  1. tag drishti-modules and drishti-publication `main` with the release name (annotated; skipped when the tag exists; a tag is never moved)
  2. every product release page gets the standard title and the footer line (body edits only; no page is created; none is marked latest)
  3. SHA256SUMS.txt over every zip asset and RELEASE.yaml; the index release is created as a DRAFT (or the existing one, draft or published, is
     found), its body is written, the missing assets are uploaded one by one, every asset is verified by size and SHA-256 against SHA256SUMS.txt,
     then the draft is published with --latest (none is replaced: a wrong or broken asset is named, never overwritten)
  4. the previous index release page gets the generated first line "Superseded by <release>" (body only)
  5. the organisation page (.github profile/README.md) names the release as current: publish_profile.py (its own clone in <work>/profile; resumable)
  6. check_release.py --release <r> must print OK (it fails while the live organisation page or ROADMAP.md names another release)
Every GitHub write is retried with back-off; a draft just created that GitHub does not list yet is looked for again (LISTING) before it counts as lost. A rerun of the same command RESUMES: done steps are found done, only what is missing is done.
The page body is generated on every run and ends with the Known limitations block: --known-limitations FILE, else known-limitations.md in a
folder named release-<release> above --work or --assets; with neither, the block already on the page is kept (a rerun never erases it).
The run ends with one summary; rc 0 only when every asset is there and verified, every step is done and the release is published.
The dry run only reads GitHub (gh api GET). Commands that delete, move a tag or force anything are refused. Writes need --execute.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import make_release_page as page
import platform_lib as pl

sys.path.insert(0, str(Path(__file__).resolve().parent / "drill"))
import accepted
import deferred

ORG = "drishti-platform"
FORBIDDEN = ("delete", "--force", "--clobber", "PATCH", "DELETE")
INDEX = f"{ORG}/drishti-platform"
KL_HEADING = "## Known limitations"
DELAYS = (10, 30, 90)        # seconds between the attempts of one GitHub write (four attempts)
LISTING = (5, 15, 30, 60)    # seconds between the looks for a draft GitHub has made but does not list yet (its release list lags behind a create)


def gh_get(path: str) -> dict | list | None:
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


class GitHub:
    """The one door of an --execute run to GitHub: reads (gh api GET), commands (gh ...) and the wait between attempts. Tests pass a fake."""

    def get(self, path: str):
        return gh_get(path)

    def run(self, argv: list[str]) -> int:
        refuse_unsafe(argv)
        return subprocess.run(argv, cwd=pl.HERE).returncode

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def profile(self, cfg: dict, release: str, work: Path, say=print) -> bool:
        import publish_profile
        return publish_profile.publish(cfg, release, work / "profile", execute=True, say=say) == 0


def refuse_unsafe(argv: list[str]) -> None:
    text = " ".join(argv)
    if any(f in text for f in FORBIDDEN):
        raise pl.PlatformError(f"refused (a delete, a force, a replace or a move is never part of a release): {text}")


def standard_title(p: dict) -> str:
    return f"{p['title']} {page.ver(p['ref'])}"


def sums_text(files: dict[str, bytes | Path]) -> str:
    out = []
    for name in sorted(files):
        v = files[name]
        h = hashlib.sha256()
        if isinstance(v, Path):
            with v.open("rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
        else:
            h.update(v)
        out.append(f"{h.hexdigest()}  {name}\n")
    return "".join(out)


def find_index_release(get, release: str) -> tuple[dict | None, list[dict]]:
    """The index release of the tag, drafts included (a draft has no releases/tags/<tag> answer): (the release, the other drafts of the same tag).
    A published one wins over drafts; among drafts the newest. The other drafts are only named, never deleted."""
    listed = get(f"repos/{INDEX}/releases?per_page=100")
    if not isinstance(listed, list):
        one = get(f"repos/{INDEX}/releases/tags/{release}")
        return (one if isinstance(one, dict) else None), []
    mine = sorted((r for r in listed if isinstance(r, dict) and r.get("tag_name") == release), key=lambda r: (not r.get("draft"), r.get("id") or 0), reverse=True)
    return (mine[0] if mine else None), mine[1:]


def known_limitations_file(release: str, explicit: Path | None, *near: Path | None) -> Path | None:
    """--known-limitations, else known-limitations.md in the first folder named release-<release> above (or at) --work or --assets."""
    if explicit:
        if not explicit.is_file():
            raise pl.PlatformError(f"--known-limitations {explicit} does not exist")
        return explicit
    for start in (n for n in near if n):
        for d in (start.resolve(), *start.resolve().parents):
            if d.name == f"release-{release}" and (d / "known-limitations.md").is_file():
                return d / "known-limitations.md"
    return None


def kl_block(text: str) -> str:
    """The text of a Known limitations block (its heading added when the file has none)."""
    t = text.strip()
    return t if t.startswith(KL_HEADING) else KL_HEADING + "\n\n" + t


def kl_of(body: str) -> str | None:
    """The Known limitations block of a page body: from its heading to the next '## ' heading or the end."""
    m = re.search(r"(?ms)^## Known limitations[ \t]*\n.*?(?=^## |\Z)", body or "")
    return m.group(0).strip() if m else None


def compose_body(generated: str, kl_text: str | None, existing: str | None, extra: tuple[str, ...] = ()) -> tuple[str, str]:
    """The page body: the generated page, then the Known limitations block (the file's; else the one on the page now). A first line
    'Superseded by' on the page now is kept. Each line of extra that the block lacks is added to it. Returns (body, where the block came from)."""
    block, source = (kl_block(kl_text), "file") if kl_text and kl_text.strip() else (kl_of(existing or ""), "kept from the page")
    for line in (x for x in extra if x not in (block or "")):
        block, source = (block or KL_HEADING + "\n") + f"\n- {line}", source if block else "deferred"
    body = generated.rstrip("\n") + "\n"
    if block:
        body += "\n" + block + "\n"
    else:
        source = "none"
    first = (existing or "").split("\n", 1)[0]
    if first.startswith("Superseded by "):
        body = page.with_superseded(body, first)
    return body, source


def plan(cfg: dict, release: str, assets: Path | None, known: Path | None = None) -> list[dict]:
    """The steps: {what, argv (or None for a note), write (True when it changes GitHub), body (text for --notes-file), kind, probe}. Only reads GitHub.
    kind "index" is the resumable index release (draft, body, uploads, verification, publication), done by execute's publish_index."""
    items = pl.pinned(cfg, release)
    steps: list[dict] = []
    def add(what, argv=None, write=None, body=None, kind=None, probe=None, kl=None):
        if argv:
            refuse_unsafe(argv)
        steps.append({"what": what, "argv": argv, "write": bool(argv) if write is None else write, "body": body, "kind": kind, "probe": probe, "kl": kl})
    for p in (p for p in items if p["kind"] in ("catalogue", "publication")):
        ref = f"repos/{ORG}/{p['repo']}/git/ref/tags/{p['ref']}"
        if gh_get(ref):
            add(f"{p['repo']}: tag {p['ref']} exists, left as it is")
            continue
        head = gh_get(f"repos/{ORG}/{p['repo']}/commits/main")
        sha = head["sha"] if head else "<main HEAD>"
        add(f"{p['repo']}: annotated tag {p['ref']} on main {sha[:12]}", ["gh", "api", "-X", "POST", f"repos/{ORG}/{p['repo']}/git/refs", "-f", f"ref=refs/tags/{p['ref']}", "-f", f"sha={sha}"],
            probe=ref)
    foot = page.footer(cfg, release)
    for p in (p for p in items if p["kind"] not in ("catalogue", "publication")):
        rel = gh_get(f"repos/{ORG}/{p['repo']}/releases/tags/{p['ref']}")
        if rel is None:
            add(f"{p['repo']} {p['ref']}: no release page (history tag; nothing to edit)", write=False)
            continue
        body = (rel.get("body") or "").rstrip("\n")
        title = standard_title(p)
        if rel.get("name") == title and foot in body:
            add(f"{p['repo']} {p['ref']}: page already has the standard title and footer", write=False)
            continue
        new = body if foot in body else body + "\n\n" + foot + "\n"
        add(f"{p['repo']} {p['ref']}: title -> {title!r}, footer added", ["gh", "release", "edit", p["ref"], "-R", f"{ORG}/{p['repo']}", "--title", title, "--notes-file", "<notes>"], body=new)
    files: dict[str, bytes | Path] = {}
    if assets and assets.is_dir():
        files = {f.name: f for f in sorted(assets.iterdir()) if f.is_file() and f.name not in ("SHA256SUMS.txt",)}
    ev = f"drishti-everything-{release}-source.zip"
    if "RELEASE.yaml" not in files and ev in files:
        with zipfile.ZipFile(files[ev]) as z:
            files["RELEASE.yaml"] = z.read("RELEASE.yaml")
    sizes = {n: (v.stat().st_size if isinstance(v, Path) else len(v)) for n, v in files.items()}
    generated = page.page(cfg, release, page.remote_docs(items), sizes or None)
    add(f"SHA256SUMS.txt over {len(files)} assets" + ("" if files else " (no --assets folder: nothing to checksum, execute would refuse)"), write=False)
    existing, others = find_index_release(gh_get, release)
    if gh_get(f"repos/{INDEX}/git/ref/tags/{release}") is None:
        add(f"the index tag {release} does not exist yet: cut it first (owner OK + the release gate)", write=False)
    names = list(files) + (["SHA256SUMS.txt"] if files else [])
    title = f"Drishti Platform {release}"
    body, source = compose_body(generated, known.read_text(encoding="utf-8") if known else None, (existing or {}).get("body"),
                                tuple(r["limitation"] for r in (*deferred.rows(release), *accepted.rows(release))))
    kl = {"file": f"Known limitations from {known}", "kept from the page": "Known limitations kept from the page (no file)",
          "deferred": "Known limitations of the deferred parts (drill/deferred.tsv)",
          "none": "NO Known limitations block (no file, none on the page)"}[source]
    if existing is None:
        add(f"index release {release}: create as a draft, title {title!r}, body with {kl}", ["gh", "release", "create", release, "-R", INDEX, "--verify-tag", "--draft", "--title", title, "--notes-file", "<page>"],
            body=body, kind="index", kl=kl)
    else:
        state = "a draft" if existing.get("draft") else "published"
        have = {a["name"] for a in existing.get("assets", [])}
        add(f"index release {release} exists ({state}): title {title!r}, body regenerated with {kl}", ["gh", "release", "edit", release, "-R", INDEX, "--title", title, "--notes-file", "<page>"],
            body=body, kind="index", kl=kl)
        names_missing = [n for n in names if n not in have]
        add(f"assets on the page: {len(have & set(names))} of {len(names)}" + (f"; missing: {', '.join(names_missing)}" if names_missing else ""), write=False)
    for o in others:
        add(f"another draft of {release} (id {o.get('id')}) is on GitHub: left as it is (delete it by hand when it is not needed)", write=False)
    add(f"upload the missing of {len(names)} assets one by one (retried), verify each by size and SHA-256 against SHA256SUMS.txt", write=False)
    add(f"publish: gh release edit {release} -R {INDEX} --draft=false --latest (only when every asset is verified and every step before is done)", write=False)
    names_all = list(cfg["releases"])
    older = names_all[names_all.index(release) + 1] if names_all.index(release) + 1 < len(names_all) else None
    prev = gh_get(f"repos/{INDEX}/releases/tags/{older}") if older else None
    if prev is not None:
        line = page.superseded_line(cfg, older)
        pbody = prev.get("body") or ""
        new_body = page.with_superseded(pbody, line)
        if new_body.rstrip("\n") == pbody.rstrip("\n"):
            add(f"previous index release {older}: first line already says it is superseded by {release}", write=False)
        else:
            add(f"previous index release {older}: body gets the first line {line!r} (body only; title, assets and latest untouched)", ["gh", "release", "edit", older, "-R", INDEX, "--notes-file", "<notes>"],
                body=new_body, kind="after")
    add(f"organisation page: .github profile/README.md names {release} as the current release (publish_profile.py; a rerun goes on)",
        [sys.executable, "publish_profile.py", "--release", release, "--work", "<work>/profile", "--execute"], kind="profile")
    add("check", [sys.executable, "check_release.py", "--release", release], write=False, kind="check")
    return steps


def retry(gh, what: str, attempt, done=None, delays=DELAYS, say=print) -> bool:
    """attempt() -> True on success; up to len(delays)+1 attempts, waiting delays[i] between them. done() (optional) is asked before each
    new attempt: a write that failed on our side may have landed on GitHub, and then it is not repeated."""
    for i in range(len(delays) + 1):
        if i and done is not None and done():
            say(f"  {what}: found done on GitHub after attempt {i}")
            return True
        if attempt():
            return True
        if i < len(delays):
            say(f"  {what}: attempt {i + 1} failed, again in {delays[i]} s")
            gh.sleep(delays[i])
    return False


def sha256(path: Path) -> str:
    return sums_text({"x": path}).split()[0]


def asset_problem(a: dict, size: int, digest: str) -> str | None:
    """None when the asset on the page is this file; else why not. GitHub's digest ('sha256:<hex>') is compared when it gives one."""
    if a.get("state", "uploaded") != "uploaded":
        return f"a broken upload on the page (state {a.get('state')}): delete it on the release page by hand, then rerun"
    if a.get("size") != size:
        return f"size {a.get('size')} on the page, {size} here: a different file (never replaced; delete it by hand, then rerun)"
    d = a.get("digest")
    if d and d.split(":", 1)[-1] != digest:
        return "SHA-256 on the page differs from SHA256SUMS.txt: a different file (never replaced; delete it by hand, then rerun)"
    return None


class Outcome:
    """What a run did, for the summary and the rc."""

    def __init__(self):
        self.failed: list[str] = []
        self.done = 0
        self.present: list[str] = []
        self.uploaded: list[str] = []
        self.missing: list[str] = []
        self.wrong: list[str] = []
        self.unverified: list[str] = []
        self.state = "not reached"
        self.kl = "-"
        self.others: list[str] = []
        self.after = "-"
        self.profile = "not reached"
        self.check = "not run"

    def ok(self) -> bool:
        return not (self.failed or self.missing or self.wrong) and self.state.startswith("published") and self.check == "OK"


def publish_index(gh, step: dict, release: str, files: dict[str, Path], work: Path, out: Outcome, may_publish: bool, delays=DELAYS, say=print) -> None:
    """The resumable index release: find it (drafts too) or create it as a draft (retried; a create that landed is not repeated), write the body,
    upload each missing asset (retried), verify every asset by size and SHA-256 against SHA256SUMS.txt, then publish it with --latest."""
    notes = work / "index-page.md"
    notes.write_text(step["body"], encoding="utf-8")
    out.kl = step.get("kl") or "-"
    find = lambda: find_index_release(gh.get, release)
    rel, others = find()
    if rel is None:
        argv = [str(notes) if a == "<page>" else a for a in step["argv"]]
        if argv[2] != "create":
            argv = ["gh", "release", "create", release, "-R", INDEX, "--verify-tag", "--draft", "--title", argv[argv.index("--title") + 1], "--notes-file", str(notes)]
        say(f"+ index release {release}: create as a draft")
        if not retry(gh, f"create {release}", lambda: gh.run(argv) == 0, lambda: find()[0] is not None, delays, say):
            out.failed.append(f"index release {release}: create failed after {len(delays) + 1} attempts")
            out.missing = sorted(files)
            return
        rel, others = find()
        for wait in (LISTING if rel is None else ()):       # a new draft can take a minute to appear in the list: look again before calling it lost
            say(f"  index release {release}: created, not listed yet; looking again in {wait} s")
            gh.sleep(wait)
            rel, others = find()
            if rel is not None:
                break
        if rel is None:
            out.failed.append(f"index release {release}: created, but GitHub does not list it after {sum(LISTING)} s (rerun the same command: it finds the draft)")
            out.missing = sorted(files)
            return
    else:
        title = step["argv"][step["argv"].index("--title") + 1]
        argv = ["gh", "release", "edit", release, "-R", INDEX, "--title", title, "--notes-file", str(notes)] + ([] if rel.get("draft") else ["--latest"])
        say(f"+ index release {release} ({'draft' if rel.get('draft') else 'published'}): body and title written")
        if not retry(gh, f"body of {release}", lambda: gh.run(argv) == 0, None, delays, say):
            out.failed.append(f"index release {release}: body edit failed after {len(delays) + 1} attempts (the Known limitations block may be missing)")
    out.others = [str(o.get("id")) for o in others]
    sums = {n: sha256(p) for n, p in files.items()}
    order = sorted(n for n in files if n != "SHA256SUMS.txt") + (["SHA256SUMS.txt"] if "SHA256SUMS.txt" in files else [])
    for name in order:
        path, size = files[name], files[name].stat().st_size
        assets = {a["name"]: a for a in (rel.get("assets") or [])}
        if name in assets:
            why = asset_problem(assets[name], size, sums[name])
            if why:
                out.wrong.append(f"{name}: {why}")
            else:
                out.present.append(name)
                if not assets[name].get("digest"):
                    out.unverified.append(name)
            continue
        say(f"+ upload {name} ({size} bytes)")
        def landed():
            nonlocal rel
            r, _ = find()
            if r is not None:
                rel = r
            a = {x["name"]: x for x in ((r or {}).get("assets") or [])}.get(name)
            return a is not None and asset_problem(a, size, sums[name]) is None
        ok = retry(gh, f"upload {name}", lambda: gh.run(["gh", "release", "upload", release, "-R", INDEX, str(path)]) == 0 and landed(), landed, delays, say)
        if not ok:
            a = {x["name"]: x for x in (rel.get("assets") or [])}.get(name)
            (out.wrong if a else out.missing).append(f"{name}: {asset_problem(a, size, sums[name])}" if a else name)
            continue
        out.uploaded.append(name)
        a = {x["name"]: x for x in (rel.get("assets") or [])}.get(name) or {}
        if not a.get("digest"):
            out.unverified.append(name)
    rel = find()[0] or rel
    if not rel.get("draft"):
        out.state = "published"
        return
    blockers = (["an earlier step failed"] if not may_publish else []) + (["assets missing or wrong"] if out.missing or out.wrong else [])
    if blockers:
        out.state = "draft, not published: " + ", ".join(blockers)
        return
    say(f"+ index release {release}: publish with --latest")
    argv = ["gh", "release", "edit", release, "-R", INDEX, "--draft=false", "--latest"]
    if retry(gh, f"publish {release}", lambda: gh.run(argv) == 0, lambda: not (find()[0] or {}).get("draft", True), delays, say):
        out.state = "published"
    else:
        out.state = "draft, not published: the publication failed"
        out.failed.append(f"index release {release}: publication failed after {len(delays) + 1} attempts")


def summary(out: Outcome, release: str, expected: int, say=print) -> int:
    say(f"publish summary {release}:")
    say(f"  steps done: {out.done}; failed: {len(out.failed)}" + "".join(f"\n    FAILED {f}" for f in out.failed))
    say(f"  index release: {out.state}")
    say(f"  page body: {out.kl}")
    say(f"  assets: {expected} expected: {len(out.present)} already there, {len(out.uploaded)} uploaded, {len(out.missing)} missing, {len(out.wrong)} wrong")
    for m in out.missing:
        say(f"    MISSING {m}")
    for w in out.wrong:
        say(f"    WRONG {w}")
    if out.unverified:
        say(f"  size checked, SHA-256 not reported by GitHub: {', '.join(out.unverified)} (after-publish downloads and checks them)")
    if out.others:
        say(f"  other drafts of {release} on GitHub (left as they are): ids {', '.join(out.others)}")
    say(f"  previous release page: {out.after}")
    say(f"  organisation page: {out.profile}")
    say(f"  check_release: {out.check}")
    if out.ok():
        say(f"RESULT: {release} published, every asset verified")
        return 0
    say(f"RESULT: {release} INCOMPLETE: rerun the same command; it finds what is done and does only the rest")
    return 1


def execute(steps: list[dict], cfg: dict, release: str, assets: Path, work: Path, gh=None, delays=DELAYS, say=print) -> int:
    gh = gh or GitHub()
    work.mkdir(parents=True, exist_ok=True)
    files = {f.name: f for f in assets.iterdir() if f.is_file() and f.name != "SHA256SUMS.txt"}
    if f"drishti-everything-{release}-source.zip" not in files:
        raise pl.PlatformError("--assets has no everything zip: build it first (make_bundle.py --everything)")
    if "RELEASE.yaml" not in files:
        with zipfile.ZipFile(files[f"drishti-everything-{release}-source.zip"]) as z:
            (work / "RELEASE.yaml").write_bytes(z.read("RELEASE.yaml"))
        files["RELEASE.yaml"] = work / "RELEASE.yaml"
    (work / "SHA256SUMS.txt").write_text(sums_text(files), encoding="utf-8")
    files["SHA256SUMS.txt"] = work / "SHA256SUMS.txt"
    out = Outcome()
    for s in steps:
        if not s["argv"]:
            continue
        if s.get("kind") == "index":
            publish_index(gh, s, release, files, work, out, may_publish=not out.failed, delays=delays, say=say)
            continue
        if s.get("kind") in ("after", "profile", "check") and not out.state.startswith("published"):
            if s["kind"] == "after":
                out.after = "not written: the index release is not published"
            if s["kind"] == "profile":
                out.profile = "not written: the index release is not published"
            continue
        if s.get("kind") == "profile":
            say("+ " + s["what"])
            if gh.profile(cfg, release, work, say=say):
                out.profile, out.done = f"the live page names {release}", out.done + 1
            else:
                out.profile = "FAILED (rerun the same command: it goes on)"
                out.failed.append("the organisation page does not name the release (publish_profile.py)")
            continue
        argv = list(s["argv"])
        if s["body"] is not None:
            notes = work / f"notes-{hashlib.sha256(s['what'].encode()).hexdigest()[:12]}.md"
            notes.write_text(s["body"], encoding="utf-8")
            argv = [str(notes) if a in ("<notes>", "<page>") else a for a in argv]
        say("+ " + s["what"])
        if s.get("kind") == "check":
            out.check = "OK" if subprocess.run(argv, cwd=pl.HERE).returncode == 0 else "FAILED (its output above names what)"
            continue
        probe = (lambda p=s["probe"]: gh.get(p) is not None) if s.get("probe") else None
        if retry(gh, s["what"], lambda: gh.run(argv) == 0, probe, delays, say):
            out.done += 1
            if s.get("kind") == "after":
                out.after = "superseded line written"
        else:
            out.failed.append(f"{s['what']} (after {len(delays) + 1} attempts)")
            if s.get("kind") == "after":
                out.after = "FAILED"
    if out.after == "-":
        out.after = "nothing to write"
    return summary(out, release, len(files), say)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", required=True)
    p.add_argument("--assets", type=Path, help="the folder of built assets (everything zip, framework zip, wheels)")
    p.add_argument("--work", type=Path, help="where --execute writes SHA256SUMS.txt and the notes files")
    p.add_argument("--known-limitations", type=Path, help="the Known limitations block of the page (default: release-<release>/known-limitations.md above --work or --assets)")
    p.add_argument("--execute", action="store_true", help="really change GitHub (never by default; the owner's OK and the release gate come first)")
    a = p.parse_args(argv)
    try:
        cfg = pl.load()
        release = pl.resolve_release(cfg, a.release)
        known = known_limitations_file(release, a.known_limitations, a.work, a.assets)
        steps = plan(cfg, release, a.assets, known)
        for i, s in enumerate(steps, 1):
            print(f"{i:2}. [{'WRITE' if s['write'] else 'read '}] {s['what']}")
            if s["argv"] and s["write"]:
                print("      " + " ".join(s["argv"]))
        if not a.execute:
            print("dry run: nothing changed (add --execute to publish)")
            return 0
        if not a.assets or not a.work:
            raise pl.PlatformError("--execute needs --assets <folder> and --work <folder>")
        return execute(steps, cfg, release, a.assets, a.work)
    except pl.PlatformError as e:
        return pl.fail(e)


if __name__ == "__main__":
    sys.exit(main())
