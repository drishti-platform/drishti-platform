# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Publishes one platform release to GitHub from platform.yaml: DRY RUN BY DEFAULT (prints the command list; changes nothing).

python publish_release.py --release i11.3 [--assets <folder of built assets>] [--execute]

Order (the index release is created LAST, with --latest, so it is never visible before everything it links exists):
  1. tag drishti-modules and drishti-publication `main` with the release name (annotated; skipped when the tag exists; a tag is never moved)
  2. every product release page gets the standard title and the footer line (body edits only; no page is created; none is marked latest)
  3. SHA256SUMS.txt over every zip asset and RELEASE.yaml; the index release is created (or its missing assets uploaded; none replaced)
  4. the previous index release page gets the generated first line "Superseded by <release>" (body only)
  5. check_release.py --release <r> must print OK
The dry run only reads GitHub (gh api GET). Commands that delete, move a tag or force anything are refused. Writes need --execute.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import make_release_page as page
import platform_lib as pl

ORG = "drishti-platform"
FORBIDDEN = ("delete", "--force", "--clobber", "PATCH", "DELETE")


def gh_get(path: str) -> dict | None:
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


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


def plan(cfg: dict, release: str, assets: Path | None) -> list[dict]:
    """The steps: {what, argv (or None for a note), write (True when it changes GitHub), body (text for --notes-file)}. Only reads GitHub."""
    items = pl.pinned(cfg, release)
    steps: list[dict] = []
    def add(what, argv=None, write=None, body=None):
        if argv:
            refuse_unsafe(argv)
        steps.append({"what": what, "argv": argv, "write": bool(argv) if write is None else write, "body": body})
    for p in (p for p in items if p["kind"] in ("catalogue", "publication")):
        if gh_get(f"repos/{ORG}/{p['repo']}/git/ref/tags/{p['ref']}"):
            add(f"{p['repo']}: tag {p['ref']} exists, left as it is")
            continue
        head = gh_get(f"repos/{ORG}/{p['repo']}/commits/main")
        sha = head["sha"] if head else "<main HEAD>"
        add(f"{p['repo']}: annotated tag {p['ref']} on main {sha[:12]}", ["gh", "api", "-X", "POST", f"repos/{ORG}/{p['repo']}/git/refs", "-f", f"ref=refs/tags/{p['ref']}", "-f", f"sha={sha}"])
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
    body = page.page(cfg, release, page.remote_docs(items), sizes or None)
    add(f"SHA256SUMS.txt over {len(files)} assets" + ("" if files else " (no --assets folder: nothing to checksum, execute would refuse)"), write=False)
    existing = gh_get(f"repos/{ORG}/drishti-platform/releases/tags/{release}")
    if gh_get(f"repos/{ORG}/drishti-platform/git/ref/tags/{release}") is None:
        add(f"the index tag {release} does not exist yet: cut it first (owner OK + Fable gate)", write=False)
    names = [n for n in list(files) + (["SHA256SUMS.txt"] if files else [])]
    title = f"Drishti Platform {release}"
    if existing is None:
        add(f"index release {release}: create, title {title!r}, --latest, {len(names)} assets", ["gh", "release", "create", release, "-R", f"{ORG}/drishti-platform", "--verify-tag", "--latest", "--title", title, "--notes-file", "<page>"] + names, body=body)
    else:
        have = {a["name"] for a in existing.get("assets", [])}
        new = [n for n in names if n not in have]
        add(f"index release {release} exists: title {title!r}, body regenerated, upload {len(new)} missing assets (none replaced)", ["gh", "release", "edit", release, "-R", f"{ORG}/drishti-platform", "--latest", "--title", title, "--notes-file", "<page>"], body=body)
        if new:
            add(f"upload {', '.join(new)}", ["gh", "release", "upload", release, "-R", f"{ORG}/drishti-platform"] + new)
    names_all = list(cfg["releases"])
    older = names_all[names_all.index(release) + 1] if names_all.index(release) + 1 < len(names_all) else None
    prev = gh_get(f"repos/{ORG}/drishti-platform/releases/tags/{older}") if older else None
    if prev is not None:
        line = page.superseded_line(cfg, older)
        pbody = prev.get("body") or ""
        new_body = page.with_superseded(pbody, line)
        if new_body.rstrip("\n") == pbody.rstrip("\n"):
            add(f"previous index release {older}: first line already says it is superseded by {release}", write=False)
        else:
            add(f"previous index release {older}: body gets the first line {line!r} (body only; title, assets and latest untouched)", ["gh", "release", "edit", older, "-R", f"{ORG}/drishti-platform", "--notes-file", "<notes>"], body=new_body)
    add("check", [sys.executable, "check_release.py", "--release", release], write=False)
    return steps


def execute(steps: list[dict], cfg: dict, release: str, assets: Path, work: Path) -> int:
    work.mkdir(parents=True, exist_ok=True)
    files = {f.name: f for f in assets.iterdir() if f.is_file() and f.name != "SHA256SUMS.txt"}
    if f"drishti-everything-{release}-source.zip" not in files:
        raise pl.PlatformError("--assets has no everything zip: build it first (make_bundle.py --everything)")
    if "RELEASE.yaml" not in files:
        with zipfile.ZipFile(files[f"drishti-everything-{release}-source.zip"]) as z:
            (work / "RELEASE.yaml").write_bytes(z.read("RELEASE.yaml"))
        files["RELEASE.yaml"] = work / "RELEASE.yaml"
    (work / "SHA256SUMS.txt").write_text(sums_text(files), encoding="utf-8")
    for s in steps:
        if not s["argv"]:
            continue
        argv = list(s["argv"])
        if s["body"] is not None:
            notes = work / f"notes-{abs(hash(s['what']))}.md"
            notes.write_text(s["body"], encoding="utf-8")
            argv = [str(notes) if a in ("<notes>", "<page>") else a for a in argv]
        argv = [str(files[a]) if a in files else str(work / a) if a == "SHA256SUMS.txt" else a for a in argv]
        print("+", s["what"])
        if subprocess.run(argv, cwd=pl.HERE).returncode != 0:
            raise pl.PlatformError(f"failed: {s['what']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", required=True)
    p.add_argument("--assets", type=Path, help="the folder of built assets (everything zip, framework zip, wheels)")
    p.add_argument("--work", type=Path, help="where --execute writes SHA256SUMS.txt and the notes files")
    p.add_argument("--execute", action="store_true", help="really change GitHub (never by default; the owner's OK and the Fable gate come first)")
    a = p.parse_args(argv)
    try:
        cfg = pl.load()
        release = pl.resolve_release(cfg, a.release)
        steps = plan(cfg, release, a.assets)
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
