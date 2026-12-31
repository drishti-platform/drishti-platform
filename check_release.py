# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Checks a PUBLISHED platform release on GitHub against platform.yaml. GET only: it never writes anything.

python check_release.py --organisation        before a release: platform.yaml's mirror: and archived: lists against the organisation's repositories on GitHub
python check_release.py --release i11.3 [--zip <local everything zip>] [--no-zip-listing] [--strict]       live mode: the published release
python check_release.py --release s15 --docs --parent <cut checkouts> [--release-dir R] [--work W] [--shas F] [--only D1,D3]
        docs mode, before the publication: the release's documents, rows D1-D10 (release/docs_gate.py; `release publish` runs the same rows first)

FAIL (exit 1): the index release is missing, a draft or a prerelease; its title is not "Drishti Platform <r>"; it is the newest release of
platform.yaml but not GitHub's Latest; the everything zip, the framework zip, SHA256SUMS.txt or RELEASE.yaml is missing; SHA256SUMS.txt lacks an
asset or differs from GitHub's digest; RELEASE.yaml disagrees with the row; for the newest release, the live organisation page (.github profile/README.md)
or the index's ROADMAP.md or README.md on main names another release as the current one; the everything zip (listed by HTTP range requests, nothing downloaded
whole; or --zip) lacks a live repository, the index included, RELEASE.yaml or SHA-256SUMS; a link of the body does not resolve; a pinned tag does not exist.
WARN (exit 0; --strict makes them FAIL): a product tag with no release page, a product page without the standard title or the footer, a pinned
tag the body does not name, an asset the row does not expect. Standard library plus the `gh` command (GET).
"""
from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import make_release_page as page
import platform_lib as pl

ORG = "drishti-platform"
SUMS_EXEMPT = {"SHA256SUMS.txt", "bundles.shas"}      # bundles.shas: the retired list of the i11 releases (RELEASE.yaml replaces it)


def gh_get(path: str):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def organisation(cfg: dict) -> list[str]:
    """Where platform.yaml's mirror: and archived: differ from the organisation on GitHub (.github aside). No answer is a difference, never a pass."""
    repos = gh_get(f"orgs/{ORG}/repos?per_page=100")
    if not isinstance(repos, list) or not repos:
        return [f"the repositories of {ORG} could not be read from GitHub"]
    live, old = set(cfg["mirror"]) - set(cfg["archived"]), set(cfg["archived"])
    on = {r["name"]: r["archived"] for r in repos if r["name"] != ".github"}
    return ([f"{n} is live on GitHub and not a live repository of platform.yaml (mirror:, archived:): the everything zip would lack it" for n in sorted(on) if not on[n] and n not in live]
            + [f"{n} is a live repository of platform.yaml and {'archived' if n in on else 'not there'} on GitHub" for n in sorted(live) if on.get(n, True)]
            + [f"{n} is archived in platform.yaml and not there on GitHub" for n in sorted(old) if n not in on])


class RangeFile(io.RawIOBase):
    """A read-only seekable view of a URL by HTTP range requests, so a zip's directory is read without downloading the zip."""
    def __init__(self, url: str, size: int):
        self.url, self.size, self.pos = url, size, 0
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos
    def readinto(self, b):
        end = min(self.pos + len(b), self.size) - 1
        if end < self.pos:
            return 0
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


class Report:
    def __init__(self):
        self.fails: list[str] = []
        self.warns: list[str] = []
    def fail(self, m): self.fails.append(m)
    def warn(self, m): self.warns.append(m)


def check_links(body: str, r: Report) -> None:
    seen = set()
    for m in re.finditer(r"https://github\.com/" + ORG + r"/([\w.-]+)/(releases/tag|tree|blob)/([^/\s)]+)(?:/([^\s)]+))?", body):
        repo, kind, ref, path = m.groups()
        if (repo, kind, ref, path) in seen:
            continue
        seen.add((repo, kind, ref, path))
        ok = gh_get(f"repos/{ORG}/{repo}/releases/tags/{ref}") if kind == "releases/tag" else gh_get(f"repos/{ORG}/{repo}/contents/{path or ''}?ref={ref}")
        if ok is None:
            r.fail(f"link does not resolve: {m.group(0)}")


def check_assets(cfg: dict, release: str, rel: dict, items: list[dict], r: Report, zip_path: Path | None, listing: bool) -> None:
    assets = {a["name"]: a for a in rel["assets"]}
    ev, fw = f"drishti-everything-{release}-source.zip", f"drishti-platform-{release}-source.zip"
    for need in (ev, fw, "SHA256SUMS.txt", "RELEASE.yaml"):
        if need not in assets:
            r.fail(f"asset missing: {need}")
    apps = {f"{p['repo']}-{page.ver(p['ref'])}-source.zip" for p in items if p["kind"] == "application"}
    for n in assets:
        if n not in (ev, fw, "SHA256SUMS.txt", "RELEASE.yaml", "bundles.shas") and n not in apps and not re.fullmatch(rf"drishti-platform-{re.escape(release)}-wheels-[\w-]+\.zip", n):
            r.warn(f"asset the row does not expect: {n}")
    if "SHA256SUMS.txt" in assets:
        with urllib.request.urlopen(assets["SHA256SUMS.txt"]["browser_download_url"], timeout=60) as f:
            sums = dict((l.split()[1], l.split()[0]) for l in f.read().decode().splitlines() if l.strip())
        for n, a in assets.items():
            if n in SUMS_EXEMPT:
                continue
            if n not in sums:
                r.fail(f"SHA256SUMS.txt names no checksum for {n}")
            elif a.get("digest") and a["digest"] != "sha256:" + sums[n]:
                r.fail(f"SHA256SUMS.txt differs from GitHub's digest for {n}")
    if "RELEASE.yaml" in assets:
        with urllib.request.urlopen(assets["RELEASE.yaml"]["browser_download_url"], timeout=60) as f:
            text = f.read().decode()
        if f"release: {release}" not in text:
            r.fail("RELEASE.yaml is not for this release")
        for p in items:
            if f"  {p['repo']}: {{tag: {p['ref']}," not in text:
                r.fail(f"RELEASE.yaml does not pin {p['repo']} at {p['ref']}")
    if ev in assets and (zip_path or listing):
        try:
            z = zipfile.ZipFile(zip_path if zip_path else RangeFile(assets[ev]["browser_download_url"], assets[ev]["size"]))
            names = z.namelist()
        except Exception as e:                                              # a network or zip problem is a failed check, never a pass
            r.fail(f"the everything zip could not be listed: {e}")
            return
        folders = {n.split("/", 1)[0] for n in names if "/" in n}
        for repo in sorted({p["repo"] for p in items} - folders | set(pl.missing_live(cfg, folders))):
            r.fail(f"the everything zip has no folder {repo}")
        for need in ("RELEASE.yaml", "SHA-256SUMS", "build_all.py", "platform.yaml"):
            if need not in names:
                r.fail(f"the everything zip has no {need}")
        print(f"  everything zip: {len(names)} members, {len(folders)} folders")


def check(cfg: dict, release: str, zip_path: Path | None = None, listing: bool = True) -> Report:
    r = Report()
    items = pl.pinned(cfg, release)
    rel = gh_get(f"repos/{ORG}/drishti-platform/releases/tags/{release}")
    if rel is None:
        r.fail(f"no GitHub release for the index tag {release}")
        return r
    if rel.get("draft") or rel.get("prerelease"):
        r.fail("the index release is a draft or a prerelease")
    if rel.get("name") != f"Drishti Platform {release}":
        r.fail(f"title is {rel.get('name')!r}, expected 'Drishti Platform {release}'")
    if pl.resolve_release(cfg, "latest") == release:
        latest = gh_get(f"repos/{ORG}/drishti-platform/releases/latest")
        if not latest or latest.get("tag_name") != release:
            r.fail(f"this is the newest release but GitHub's Latest is {latest and latest.get('tag_name')}")
        import publish_profile as pp
        for what, live in (("the organisation page (.github profile/README.md)", pp.live_profile_release(gh_get)), ("ROADMAP.md on main", pp.live_roadmap_release(gh_get)),
                           ("README.md of the index on main", pp.live_readme_release(gh_get))):
            if live != release:
                r.fail(f"{what} names {live or 'no release'} as the current release, not {release} (publish_profile.py; make_compatibility.py)")
    body = rel.get("body") or ""
    if not body.startswith(f"# Drishti Platform {release}") and f"# Drishti Platform {release}" not in body:
        r.fail("the body has no '# Drishti Platform <release>' heading")
    for sec in ("## Download", "## Products in this release", "## Documents and publications", "## Compatibility"):
        if sec not in body:
            r.fail(f"the body has no section '{sec}'")
    check_assets(cfg, release, rel, items, r, zip_path, listing)
    check_links(body, r)
    foot = page.footer(cfg, release)
    for p in items:
        base = f"{ORG}/{p['repo']}/"
        if p["kind"] in ("catalogue", "publication"):
            if gh_get(f"repos/{ORG}/{p['repo']}/git/ref/tags/{p['ref']}") is None:
                r.fail(f"{p['repo']}: tag {p['ref']} does not exist")
        else:
            pr = gh_get(f"repos/{ORG}/{p['repo']}/releases/tags/{p['ref']}")
            if pr is None:
                r.warn(f"{p['repo']} {p['ref']}: tag has no release page")
            else:
                if pr.get("name") != f"{p['title']} {page.ver(p['ref'])}":
                    r.warn(f"{p['repo']} {p['ref']}: title is {pr.get('name')!r}, standard is {p['title']} {page.ver(p['ref'])!r}")
                if foot not in (pr.get("body") or ""):
                    r.warn(f"{p['repo']} {p['ref']}: page has no 'Part of Drishti Platform {release}' footer")
        if f"{base}releases/tag/{p['ref']}" not in body and f"{base}tree/{p['ref']}" not in body:
            r.warn(f"the body does not link {p['repo']} at its pin {p['ref']}")
    return r


def docs_mode(a) -> int:
    """The release's documents before the publication (release/docs_gate.py): exit 1 on any FAIL row."""
    from release import docs_gate
    if not a.release or not a.parent:
        print("FAIL --docs needs --release and --parent (the cut checkouts)")
        return 2
    try:
        only = docs_gate.parse_only(a.only)
    except ValueError as e:
        print(f"FAIL {e}")
        return 2
    rdir = a.release_dir.expanduser().resolve() if a.release_dir else None
    work = a.work.expanduser().resolve() if a.work else (rdir / "work" if rdir else None)
    ctx = docs_gate.Ctx(a.release, a.parent.expanduser().resolve(), work=work, rdir=rdir, shas=a.shas, python=sys.executable)
    return 1 if any(not ok for _, _, ok, _ in docs_gate.run_rows(ctx, only)) else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release")
    p.add_argument("--organisation", action="store_true", help="only compare platform.yaml's lists of live and archived repositories with GitHub")
    p.add_argument("--zip", type=Path, help="a local copy of the everything zip to list instead of range requests")
    p.add_argument("--no-zip-listing", action="store_true")
    p.add_argument("--strict", action="store_true", help="warnings fail too")
    p.add_argument("--docs", action="store_true", help="docs mode (before the publication): rows D1-D10 on --parent and the release folder")
    p.add_argument("--parent", type=Path, help="--docs: the cut checkouts, one folder per repository")
    p.add_argument("--release-dir", type=Path, help="--docs: the release folder (lists/, evidence/, work/)")
    p.add_argument("--work", type=Path, help="--docs: the work folder holding release-<release>-dry/bundles (default <release-dir>/work)")
    p.add_argument("--shas", type=Path, help="--docs: the commit list (default <release-dir>/lists/shas.txt)")
    p.add_argument("--only", help="--docs: only these rows, e.g. D1,D3")
    a = p.parse_args(argv)
    if a.docs:
        return docs_mode(a)
    try:
        cfg = pl.load()
        if a.organisation:
            bad = organisation(cfg)
            print("\n".join("FAIL " + b for b in bad) or f"organisation: OK ({len(cfg['mirror']) - len(set(cfg['mirror']) & set(cfg['archived']))} live repositories, the index included)")
            return 1 if bad else 0
        if not a.release:
            raise pl.PlatformError("give --release <name> (or --organisation)")
        release = pl.resolve_release(cfg, a.release)
        r = check(cfg, release, a.zip, not a.no_zip_listing)
    except pl.PlatformError as e:
        return pl.fail(e)
    for m in r.warns:
        print("WARN", m)
    for m in r.fails:
        print("FAIL", m)
    bad = r.fails + (r.warns if a.strict else [])
    print(f"{release}: {'OK' if not bad else 'NOT OK'} ({len(r.fails)} failures, {len(r.warns)} warnings)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
