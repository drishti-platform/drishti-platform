# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""`after-publish`: what must hold before anyone says "released". The same checks run on a published release (assets downloaded from the release
page) and on a rehearsal (the local zips of a dry run; `local=True`: no GitHub page, repositories read from the local clones at the commits RELEASE.yaml names).

  1 assets     the release assets are there (count) and every SHA256SUMS.txt line matches its file
  2 check      check_release.py --strict on the published release (published only)
  3 zip        every repository folder of the everything zip equals the repository at its tag (published) or commit (local), file by file
  4 pages      the release is GitHub's latest, the previous page says "Superseded by <release>", the application pages exist, Known limitations is on the page,
               the live organisation page and ROADMAP.md on main name the release as the current one (published only)
  5 clean room the zip built and started on a new user home with an empty Maven folder: drill/fresh_start.py (see rehearse.py)
After a green check of a published release its work folders go (the tag clones, the clean room: platform_lib.remove_tree, read-only parts made writable
first); the logs stay. A red check keeps them for reading.
Each step prints "ok" or one reason; the result is the number of failed steps."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import platform_lib as pl  # noqa: E402
from .settings import ReleaseError, Settings


def sums_problems(assets: Path, expected: int | None = None) -> list[str]:
    out = []
    files = sorted(p.name for p in assets.iterdir() if p.is_file())
    if expected is not None and len(files) != expected:
        out.append(f"assets: {len(files)}, not {expected}")
    sf = assets / "SHA256SUMS.txt"
    if not sf.is_file():
        return out + ["assets: no SHA256SUMS.txt"]
    for line in sf.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        want, _, name = line.partition("  ")
        name = name.strip().lstrip("*")
        p = assets / name
        if not p.is_file():
            out.append(f"sums: {name} is listed but missing")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != want.strip():
            out.append(f"sums: {name} differs")
    return out


def superseded_ok(body: str, release: str) -> bool:
    """The page says it is superseded by the release. The generated first line reads 'Superseded by [i12.1](https://.../tag/i12.1)'
    (make_release_page.superseded_line): the name is a link text, so match the name with or without the link."""
    head = "\n".join(body.splitlines()[:3])
    return re.search(rf"(?m)^Superseded by \[?{re.escape(release)}\]?(?:\(|\s|$)", head) is not None


def release_entry(value) -> dict:
    """One repository's entry of RELEASE.yaml: bundle_everything.py writes it as a flow map on one line ({tag: v1.0.0, commit: abc}), which
    platform_lib.parse_yaml (block maps only, on purpose) keeps as its text; a block map is taken as it is."""
    if isinstance(value, dict):
        return value
    text = str(value or "").strip()
    if not (text.startswith("{") and text.endswith("}")):
        return {}
    pairs = (p.partition(":") for p in text[1:-1].split(",") if p.strip())
    return {k.strip(): v.strip().strip("'\"") for k, _, v in pairs}


def zip_vs_repos(zip_path: Path, want_files, commit_of=None) -> tuple[list[str], int]:
    """want_files(folder, tag, commit) -> ({path: git blob sha}, head commit) of the repository at that tag or commit. Returns (report lines, folders that differ)."""
    z = zipfile.ZipFile(zip_path)
    rel = pl.parse_yaml(z.read(next(n for n in z.namelist() if n.endswith("RELEASE.yaml"))).decode("utf-8"))
    repos = rel["repositories"]
    top = {n.split("/")[0] for n in z.namelist() if "/" in n}
    lines, bad = [], 0
    blob = lambda b: hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()
    for d in sorted(top):
        r = release_entry(repos.get(d))
        if not r.get("tag"):
            lines.append(f"  ? {d}: no tag in RELEASE.yaml")
            continue
        want, head = want_files(d, r["tag"], r.get("commit"))
        have = {n[len(d) + 1:]: z.read(n) for n in z.namelist() if n.startswith(d + "/") and not n.endswith("/")}
        pinned = sorted(f for f in set(have) - set(want) if d == "drishti" and f.startswith("lib/wheels/") and f.endswith("-py3-none-any.whl"))
        diff = sorted((set(want) ^ set(have)) - set(pinned)) + [f for f in set(want) & set(have) if want[f] != blob(have[f])]
        if pinned:
            lines.append(f"  . {d}: the bundler's pinned wheels (not in the repository by design): {', '.join(pinned)}")
        if head != r.get("commit"):
            diff.append(f"the tag is on {head[:10]}, RELEASE.yaml says {str(r.get('commit'))[:10]}")
        lines.append(f"  {'ok' if not diff else 'DIFF'} {d} {r['tag']}: {len(have)} files{'; ' + ', '.join(diff[:5]) if diff else ''}")
        bad += bool(diff)
    return lines, bad


def tree(clone: Path, rev: str) -> dict:
    out = subprocess.run(["git", "-C", str(clone), "ls-tree", "-r", rev], capture_output=True, text=True, check=True).stdout
    return {l.split("\t")[1]: l.split()[2] for l in out.splitlines() if l.split()[1] == "blob"}


def gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def page_problems(org: str, release: str, previous: str | None, app_pages: list[tuple[str, str]], known_limitations: bool = True) -> list[str]:
    out = []
    latest = gh("api", f"repos/{org}/drishti-platform/releases/latest", "-q", ".tag_name").stdout.strip()
    if latest != release:
        out.append(f"pages: {release} is not the latest release ({latest or 'none'})")
    if previous:
        body = gh("release", "view", previous, "-R", f"{org}/drishti-platform", "--json", "body", "-q", ".body").stdout
        if not superseded_ok(body, release):
            out.append(f"pages: the {previous} page does not say superseded by {release}")
    for repo, tag in app_pages:
        if gh("release", "view", tag, "-R", f"{org}/{repo}", "--json", "tagName").returncode:
            out.append(f"pages: no {repo} {tag} page")
    if known_limitations:
        body = gh("release", "view", release, "-R", f"{org}/drishti-platform", "--json", "body", "-q", ".body").stdout
        if not re.search(r"(?m)^## Known limitations", body):
            out.append(f"pages: no Known limitations on the {release} page")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import publish_profile as pp
    for what, live in (("the organisation page", pp.live_profile_release(gh_get)), ("ROADMAP.md on main", pp.live_roadmap_release(gh_get))):
        if live != release:
            out.append(f"pages: {what} names {live or 'no release'} as the current release, not {release}")
    return out


def gh_get(path: str):
    """One GET of the GitHub API (the organisation page, ROADMAP.md): its JSON, or None."""
    r = gh("api", path)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def run(s: Settings, release: str, assets: Path, local: bool = False, sources: Path | None = None, clean_room: bool = True,
        patch_banking: bool = False, say=print) -> int:
    """Returns the number of failed steps. assets: a folder with the release's files (downloaded or the dry run's bundles)."""
    failed = 0
    def step(name, problems):
        nonlocal failed
        say(f"  {'ok  ' if not problems else 'FAIL'} {name}" + ("" if not problems else ": " + "; ".join(problems)))
        failed += bool(problems)
    if not local:
        assets.mkdir(parents=True, exist_ok=True)
        r = gh("release", "download", release, "-R", f"{s.organisation}/drishti-platform", "-D", str(assets), "--clobber")
        if r.returncode:
            say(f"STOP after the publication: download failed ({r.stderr.strip()[:200]})")
            return 1
    if local and not (assets / "SHA256SUMS.txt").is_file():
        # the dry run's bundles have no sums: publish_release.py writes them at the publication. Written here the same way (its sums_text), over the
        # same files, so the local check proves what the page will carry; the folder is the dry run's own, thrown away with it
        sys.path.insert(0, str(Path(s.index)))
        from publish_release import sums_text
        files = {f.name: f for f in sorted(assets.iterdir()) if f.is_file()}
        (assets / "SHA256SUMS.txt").write_text(sums_text(files), encoding="utf-8")
    step("assets and sums", sums_problems(assets, None if local else s.assets_expected))
    zips = sorted(assets.glob("drishti-everything-*-source.zip"))
    if not zips:
        step("everything zip", ["no drishti-everything-*-source.zip in " + str(assets)])
        return failed
    index = Path(s.index)
    cfg = pl.load(index / "platform.yaml")
    if not local:
        c = subprocess.run([s.python, "check_release.py", "--release", release, "--zip", str(zips[0]), "--strict"], cwd=index, capture_output=True, text=True)
        step("check_release --strict", [] if c.returncode == 0 else [(c.stdout + c.stderr).strip().splitlines()[-1][:200] if (c.stdout + c.stderr).strip() else "red"])
        work = s.work_dir / f"after-{release}-tags"
        work.mkdir(parents=True, exist_ok=True)
        def want(d, tag, commit):
            c = work / d
            if not c.exists():
                subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", tag, f"{cfg['url_base']}/{d}.git", str(c)], check=True)
            return tree(c, "HEAD"), subprocess.run(["git", "-C", str(c), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    else:
        if sources is None:
            raise ReleaseError("a local after-publish needs the folder of clones (sources)")
        def want(d, tag, commit):
            from .plan import clone_of
            c = clone_of(sources, d)
            return tree(c, commit), commit
    try:
        lines, bad = zip_vs_repos(zips[0], want)
    except Exception as x:  # noqa: BLE001 a clone or a tag that does not exist is a failed step, not a crash
        lines, bad = [f"  {type(x).__name__}: {str(x)[:200]}"], 1
    for l in lines:
        say(l)
    step("zip against the repositories", [f"{bad} folders differ"] if bad else [])
    if not local:
        rels = list(cfg["releases"])
        prev = next((r for r in rels[rels.index(release) + 1:]), None) if release in rels else None
        apps = [(p["repo"], p["ref"]) for p in pl.pinned(cfg, release) if p["kind"] == "application"]
        step("pages", page_problems(s.organisation, release, prev, apps))
    if clean_room:
        from .rehearse import clean_room as cr
        step("clean room", cr(s, zips[0], assets, release, patch_banking, say))
    if not local and not failed:
        clean_up(s, release, say)
    return failed


def clean_up(s: Settings, release: str, say=print) -> None:
    """The after-publish clean-up: the tag clones and the clean room of the release (sealed engine caches inside: made writable first)."""
    for d in (s.work_dir / f"after-{release}-tags", s.work_dir / f"clean-room-{release}"):
        if d.exists():
            pl.remove_tree(d)
            say(f"  removed {d}")
