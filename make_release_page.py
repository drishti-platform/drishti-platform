# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Writes the one GitHub release page of a platform release from platform.yaml (never hand-typed): every product, document and publication,
the downloads and the compatibility sentence.

python make_release_page.py --release i11.3 [--parent <folder>] [--sizes <folder with the built assets>] [--out page.md]
    --parent  the cloned repositories: the documents (*.pdf, *.pptx) are listed from git at each pin (otherwise the table shows none)
    --sizes   the folder of built assets: the Download table lists exactly the files found there, with their sizes
Standard library only. check_release.py checks a live page against what this generates.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import platform_lib as pl
import make_compatibility as mc
from make_bundle import ALSO_NEEDS

DOC_SUFFIX = (".pdf", ".pptx")


def ver(ref: str) -> str:
    return re.sub(r"^v(?=\d)", "", mc.version(ref))


def mb(n: int) -> str:
    return f"{round(n / 1e6)} MB"


def release_url(cfg: dict, p: dict) -> str:
    base = f"{cfg['url_base']}/{p['repo']}"
    return f"[tree]({base}/tree/{p['ref']})" if p["kind"] in ("catalogue", "publication") else f"[page]({base}/releases/tag/{p['ref']})"


def local_docs(parent: Path, items: list[dict]) -> dict[str, list[str]]:
    """repo -> its *.pdf / *.pptx paths at the pin, read from git in <parent>/<repo> (a repository not cloned has none)."""
    out: dict[str, list[str]] = {}
    for p in items:
        folder = parent / p["repo"]
        r = subprocess.run(["git", "ls-tree", "-r", "--name-only", p["ref"]], cwd=folder, capture_output=True, text=True) if folder.is_dir() else None
        out[p["repo"]] = sorted(f for f in (r.stdout.splitlines() if r and r.returncode == 0 else []) if f.lower().endswith(DOC_SUFFIX))
    return out


def remote_docs(items: list[dict]) -> dict[str, list[str]]:
    """The same list read from GitHub (GET only: the git trees API at each pin), for a machine without the clones."""
    import json
    out: dict[str, list[str]] = {}
    for p in items:
        r = subprocess.run(["gh", "api", f"repos/drishti-platform/{p['repo']}/git/trees/{p['ref']}?recursive=1"], capture_output=True, text=True)
        tree = json.loads(r.stdout).get("tree", []) if r.returncode == 0 else []
        out[p["repo"]] = sorted(e["path"] for e in tree if e["type"] == "blob" and e["path"].lower().endswith(DOC_SUFFIX))
    return out


def doc_title(path: str) -> str:
    """Deployment_And_QA-guide.pdf -> 'Deployment And QA guide': the file name without folder and suffix, separators as spaces."""
    return re.sub(r"[_\-]+", " ", Path(path).stem).strip()


def superseded_line(cfg: dict, release: str) -> str | None:
    """The generated first line of the PREVIOUS release's page: 'Superseded by <next release>' (None for the newest row)."""
    names = list(cfg["releases"])
    i = names.index(pl.resolve_release(cfg, release))
    if i == 0:
        return None
    newer = names[i - 1]
    return f"Superseded by [{newer}]({cfg['url_base']}/drishti-platform/releases/tag/{newer})"


def with_superseded(body: str, line: str) -> str:
    """The body with the line as its first line (replaced when an earlier 'Superseded by' line is there, unchanged when already right)."""
    rest = body.split("\n", 1)[1].lstrip("\n") if body.startswith("Superseded by ") else body
    return line + "\n\n" + rest


def downloads(release: str, sizes: dict[str, int] | None, apps: list[str]) -> list[tuple[str, str, str]]:
    """(file, what, size) rows. Without ``sizes`` the expected set."""
    sz = sizes or {}
    def size(name: str) -> str:
        return mb(sz[name]) if name in sz else "-"
    ev, fw = f"drishti-everything-{release}-source.zip", f"drishti-platform-{release}-source.zip"
    rows = [(f"**{ev}**", "EVERYTHING: every product, application, module catalogue, publication and guide at this release's pins", size(ev))]
    wheels = sorted(n for n in sz if re.fullmatch(rf"drishti-platform-{re.escape(release)}-wheels-.+\.zip", n))
    rows.append((f"drishti-platform-{release}-wheels-&lt;os&gt;-py313.zip", "offline Python wheels for one OS (windows-x64, linux-x64, macos-arm64, macos-x64)",
                 (mb(min(sz[w] for w in wheels)) + "-" + mb(max(sz[w] for w in wheels)) + " each") if wheels else "-"))
    rows.append((fw, "the framework alone", size(fw)))
    for a in apps:
        if a in sz or not sz:
            rows.append((a, "one application with the framework it runs on (the everything zip already contains it)"
                         + "".join(f". {text}" for repo, text in ALSO_NEEDS.items() if a.startswith(f"{repo}-")), size(a)))
    rows.append(("SHA256SUMS.txt, RELEASE.yaml", "checksums of every zip asset and RELEASE.yaml; every pin with its commit id", ""))
    return rows


def compatibility(cfg: dict, release: str, items: list[dict]) -> str:
    rel_apps = []
    for p in items:
        if p["kind"] != "application":
            continue
        rels = cfg["applications"][p["app"]]["releases"]
        entry = next((r for r in rels.values() if r["module"] == p["ref"]), None)
        if entry is None:
            continue
        need = ", ".join(f"{cfg['repos'][k]['title']} {mc.version(v)}" for k, v in entry.get("requires", {}).items())
        rel_apps.append(f"{p['title']} {mc.version(p['ref'])} was built on framework {entry['framework']}" + (f" and needs {need}" if need else ""))
    return "; ".join(rel_apps) + f". Full history: [COMPATIBILITY.md]({cfg['url_base']}/drishti-platform/blob/{release}/COMPATIBILITY.md)."


def page(cfg: dict, release: str, docs: dict[str, list[str]] | None = None, sizes: dict[str, int] | None = None) -> str:
    release = pl.resolve_release(cfg, release)
    row = cfg["releases"][release]
    items = pl.pinned(cfg, release)
    names = list(cfg["releases"])
    i = names.index(release)
    older = names[i + 1] if i + 1 < len(names) else None
    base = cfg["url_base"]
    apps = [f"{p['repo']}-{mc.version(p['ref'])}-source.zip" for p in items if p["kind"] == "application"]
    L = [f"# Drishti Platform {release} — released {row.get('date', 'pending')}", f"{row.get('note', '')}" + (f" · Supersedes: {older}" if older else ""), "",
         "## Download (start here)", "| File | What | Size |", "|---|---|---|"]
    L += [f"| {a} | {b} | {c} |" for a, b, c in downloads(release, sizes, apps)]
    notes = Path(__file__).resolve().parent / "docs" / "releases" / f"{release}.md"     # the release's user-facing notes, one "- " line each (kept out of
    if notes.is_file():                                                                    # platform.yaml, which every proof leg reads)
        at = L.index("## Download (start here)")
        L[at:at] = ["## What is new", *(l for l in notes.read_text(encoding="utf-8").splitlines() if l.startswith("- ")), ""]
    L += ["> GitHub's \"Source code (zip)\" link below is the index repository only (scripts, COMPATIBILITY, START_HERE guides), not the platform.", "",
          "## Products in this release", "| Product | Version | Tag | What it is | Release notes |", "|---|---|---|---|---|"]
    for p in items:
        L.append(f"| {p['title']} | {ver(p['ref'])} | {p['ref']} | {p['what']} | {release_url(cfg, p)} |")
    L += ["", "## Documents and publications", "| Document | Product | Link (at the tag) |", "|---|---|---|"]
    for o in ("Windows", "Linux", "macOS"):
        L.append(f"| Start here ({o}) | platform | [START_HERE_{o.upper()}.pdf]({base}/drishti-platform/blob/{release}/START_HERE_{o.upper()}.pdf) |")
    for p in items:
        for f in (docs or {}).get(p["repo"], []):
            L.append(f"| {doc_title(f)} | {p['title']} | [{f}]({base}/{p['repo']}/blob/{p['ref']}/{f}) |")
    L += ["Every document is also inside the everything zip.", "", "## Compatibility", compatibility(cfg, release, items), "", "## Build",
          f"`unzip drishti-everything-{release}-source.zip && python build_all.py` (then START_HERE for your operating system), or `python clone_all.py --release {release} --parent <folder>`.",
          "", "## Checksums", "SHA256SUMS.txt (every zip asset and RELEASE.yaml) · inside each zip: SHA-256SUMS (every member)", ""]
    return "\n".join(L)


def footer(cfg: dict, release: str) -> str:
    """The line every product release page of the release carries."""
    return f"Part of Drishti Platform {release}: [the release page]({cfg['url_base']}/drishti-platform/releases/tag/{release}) lists everything (the everything zip, every document, compatibility)."


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", required=True)
    p.add_argument("--parent", type=Path)
    p.add_argument("--remote", action="store_true", help="list the documents from GitHub (GET) instead of --parent")
    p.add_argument("--sizes", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    try:
        cfg = pl.load()
        release = pl.resolve_release(cfg, a.release)
        docs = remote_docs(pl.pinned(cfg, release)) if a.remote else local_docs(a.parent.resolve(), pl.pinned(cfg, release)) if a.parent else None
        sizes = {f.name: f.stat().st_size for f in a.sizes.iterdir() if f.is_file()} if a.sizes else None
        text = page(cfg, release, docs, sizes)
    except pl.PlatformError as e:
        return pl.fail(e)
    if a.out:
        a.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
