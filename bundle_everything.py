# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drishti-everything-<release>-source.zip: EVERY live repository of the organisation at the release row's pins (framework, applications,
module catalogue, publication) and the index itself, whole, as drishti-platform/; the index files a build needs at the top, RELEASE.yaml (every pin with its commit id), RELEASE_PAGE.md, DOCS.md and SHA-256SUMS.
Called by make_bundle.py --everything. The layout is flat (one folder per repository beside build_all.py), as the published i11.2 and i11.3 zips.
The index is taken at its commit of the release (its tag, or HEAD while the tag does not exist), for the folder and for the top files alike: one version, never the working tree.
It fails, and writes nothing, when a live repository (platform.yaml mirror: minus archived:) is missing from the release row, not cloned or not in the zip, when a documents path of DOCS.md is not
in the zip, or when the zip is larger than the cap (GitHub's asset limit is 2 GiB)."""
from __future__ import annotations

import hashlib
import io
import subprocess
import tarfile
import zipfile
from pathlib import Path

import evidence_check
import make_release_page as page
import platform_lib as pl

CAP = int(1.9 * 2**30)


def commit(folder: Path, ref: str) -> str:
    r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref + "^{commit}"], cwd=folder, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else "unknown"


def index_ref(index: Path, release: str) -> str:
    """The index commit of the release: its tag, or HEAD while the tag does not exist."""
    at = commit(index, "refs/tags/" + release)
    return at if at != "unknown" else commit(index, "HEAD")


def index_changed(index: Path, release: str) -> bool:
    """True when a tracked file of the index checkout is not the release commit's: the row that is read would not be the one in the zip."""
    return subprocess.run(["git", "diff", "--quiet", index_ref(index, release), "--"], cwd=index, capture_output=True).returncode != 0


def release_yaml(cfg: dict, release: str, items: list[dict], parent: Path, index: Path) -> str:
    lines = [f"repo: drishti-platform-{release} everything archive", f"release: {release}", f"index_tag: {release}",
             f"index_tag_commit: {commit(index, release)}", f"index_main_commit: {commit(index, 'HEAD')}", "repositories:"]
    lines += [f"  {p['repo']}: {{tag: {p['ref']}, commit: {commit(parent / p['repo'], p['ref'])}}}" for p in items]
    lines.append(f"  {pl.index_repo(cfg)}: {{tag: {release}, commit: {index_ref(index, release)}}}")
    apps = [p for p in items if p["kind"] == "application"]
    if apps:
        lines.append("applications:")
        for p in apps:
            rel = next(r for r in cfg["applications"][p["app"]]["releases"].values() if r["module"] == p["ref"])
            lines.append(f"  {p['repo']}: {{tag: {p['ref']}, framework: {rel['framework']}}}")
    return "\n".join(lines) + "\n"


def docs_md(release: str, names: list[str], items: list[dict], index: str) -> tuple[str, list[str]]:
    """DOCS.md: every *.pdf / *.pptx member of the zip (and every publication *.md of articles/ and posts/) with its path; a document of the index that is at the top too,
    once. Returns (text, paths)."""
    names = [n for n in names if not (n.startswith(index + "/") and n[len(index) + 1:] in names)]
    pubs = tuple(p["repo"] + "/" for p in items if p["kind"] == "publication")
    paths = sorted(n for n in names if n.lower().endswith(page.DOC_SUFFIX) or (n.startswith(pubs) and n.endswith(".md") and ("/articles/" in n or "/posts/" in n)))
    return f"# Documents and publications in drishti-everything-{release}-source.zip\n\n" + "".join(f"- `{n}`\n" for n in paths), paths


def build(cfg: dict, release: str, parent: Path, out_dir: Path, profile: Path | None = None, cap: int = CAP, extra: Path | None = None, index: Path | None = None) -> Path:
    from make_bundle import TOP_FILES, archive, keep_member, pinned_wheels          # imported late: make_bundle imports this module
    items = pl.pinned(cfg, release)                                               # raises when the row misses a live repository
    for p in items:
        if not (parent / p["repo"]).is_dir():
            raise pl.PlatformError(f"{parent / p['repo']} not found: run clone_all.py --release {release} first")
    index, name_ix = index or pl.HERE, pl.index_repo(cfg)
    files: dict[str, tuple[bytes, int]] = {}
    for repo, folder, ref in [*((p["repo"], parent / p["repo"], p["ref"]) for p in items), (name_ix, index, index_ref(index, release))]:
        with tarfile.open(fileobj=io.BytesIO(archive(folder, ref))) as tar:
            for m in tar.getmembers():
                if m.isfile() and keep_member(m.name):
                    files[f"{repo}/{m.name}"] = (tar.extractfile(m).read(), m.mode)
    folders = {n.split("/", 1)[0] for n in files}
    gone = sorted({r for r in [name_ix, *(p["repo"] for p in items)] if r not in folders} | (set(pl.missing_live(cfg, folders)) - pl.later_than(cfg, release)))      # a product first released after this release is not in it
    if gone:
        raise pl.PlatformError(f"the everything zip would lack the live repositories: {', '.join(gone)}; nothing written")
    for f in TOP_FILES:                                                             # where the build and the guides look for them: the same commit's, never a second version
        if f"{name_ix}/{f}" not in files:
            raise pl.PlatformError(f"{name_ix} has no {f} at {index_ref(index, release)}")
        files[f] = (files[f"{name_ix}/{f}"][0], 0o644)
    launchers = f"{name_ix}/parent-run-configs/"
    for n in sorted(x for x in files if x.startswith(launchers) and x.endswith(".run.xml")):
        files["run-configs/" + n[len(launchers):]] = (files[n][0], 0o644)
    for name, data in pinned_wheels(cfg, pl.refs_for(cfg, release, False), parent):
        files[name] = (data, 0o644)
    if profile:
        files["org-profile/README.md"] = (profile.read_bytes(), 0o644)
    if extra:                                                                       # built documents that are not committed
        for f in sorted(x for x in extra.rglob("*") if x.is_file()):
            files["docs-built/" + f.relative_to(extra).as_posix()] = (f.read_bytes(), 0o644)
    files["RELEASE.yaml"] = (release_yaml(cfg, release, items, parent, index).encode(), 0o644)
    files["RELEASE_PAGE.md"] = (page.page(cfg, release, page.local_docs(parent, items)).encode(), 0o644)
    text, paths = docs_md(release, list(files), items, name_ix)
    absent = [n for n in paths if n not in files]
    if absent:
        raise pl.PlatformError("DOCS.md lists paths not in the zip: " + ", ".join(absent[:5]))
    files["DOCS.md"] = (text.encode(), 0o644)
    found = evidence_check.refuse({n: d for n, (d, _mode) in files.items()})
    if found:                                                                       # an environment or a secret never leaves in the zip
        raise pl.PlatformError("the everything zip would hold an environment or a secret, nothing written: " + "; ".join(found[:5]))
    target = out_dir / f"drishti-everything-{release}-source.zip"
    out_dir.mkdir(parents=True, exist_ok=True)
    sums = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (data, mode) in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (mode & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
            sums.append((hashlib.sha256(data).hexdigest(), name))
        z.writestr("SHA-256SUMS", "".join(f"{h}  {n}\n" for h, n in sorted(sums, key=lambda s: s[1])))
    size = target.stat().st_size
    if size > cap:
        target.unlink()
        raise pl.PlatformError(f"the everything zip is {size} bytes (cap {cap}); nothing written, nothing trimmed")
    return target
