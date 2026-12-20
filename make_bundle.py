# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Build drishti-platform-<release>-source.zip: each repository's source at its tag (git archive), README.md, build_all.py,
platform_lib.py, platform.yaml, COMPATIBILITY.md and SHA-256SUMS.

python make_bundle.py --release i7b [--parent <folder>] [--out <folder>]
python make_bundle.py --release i11.3 --everything [--profile <profile README>] [--extra <folder of built documents>]
    drishti-everything-<release>-source.zip: every live repository at the row's pins, this one included + RELEASE.yaml, RELEASE_PAGE.md, DOCS.md (bundle_everything.py)
python make_bundle.py --application drishti.genomics [--app-release 0.1.0] [--parent <folder>] [--out <folder>]
python make_bundle.py --release i12 --applications [--parent <folder>] [--out <folder>]     the source zip of every application at that release's pins
    one domain application: the framework release it runs on (every repository at its tag, as above), the application's repository at its
    module tag, the repositories it pins itself (`requires:`, such as Drishti Risk), and application.yaml naming each pin. Writes <application repository>-<release>-source.zip (drishti-banking-1.1.0-source.zip).
Needs the repositories cloned in the parent folder (clone_all.py). A branch ref (main) is archived at its current commit.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import evidence_check
import platform_lib as pl

TOP_FILES = ["README.md", "COMPATIBILITY.md", "platform.yaml", "platform_lib.py", "build_all.py", "pom.xml", "IDE_GUIDE.md", "START_HERE_WINDOWS.md", "START_HERE_WINDOWS.pdf", "START_HERE_LINUX.md", "START_HERE_LINUX.pdf", "START_HERE_MACOS.md", "START_HERE_MACOS.pdf", "LICENSE"]

# what an application's own zip does not hold and its build needs: said on the release page and at the top of that zip's README and START_HERE files
ALSO_NEEDS = {"drishti-banking": "Banking also needs the Rūpaka zip, unpacked into the same folder; or take the everything zip, which holds all of it."}

archive = pl.archive


def with_need(text: str, repo: str) -> str:
    """A README or START_HERE text with the application's line right below its first heading; as it is for an application that needs nothing more."""
    if repo not in ALSO_NEEDS:
        return text
    head = re.search(r"(?m)^(# .*|<h1.*</h1>)$", text)
    if not head:
        raise pl.PlatformError("no heading to put the application's line below")
    return f"{text[:head.end()]}\n\n> **{ALSO_NEEDS[repo]}**{text[head.end():]}"


def keep_member(path: str) -> bool:
    """A tracked source file goes in the zip unless it belongs to git or an IDE's own folder: `.git*` files, `.github/`, `.idea/`, and `.env`
    secrets files. Every other file stays, hidden or not (for example a product's `.mvn/` and the server's capacity template parts)."""
    parts = path.split("/")
    return not any(x in (".git", ".github", ".idea", ".env") or x.startswith(".git") for x in parts)


def pinned_wheels(cfg: dict, refs: dict, parent: Path) -> list[tuple[str, bytes]]:
    """The wheels Drishti pins (Lake, the Drishti API), each built and checked against its pin (platform_lib.build_pinned_wheels), placed where Drishti looks for them."""
    if "drishti" not in refs or "lake" not in refs:                         # a release without both has no wheel to carry
        return []
    with tempfile.TemporaryDirectory() as tmp:
        return [(f"{cfg['repos']['drishti']['repo']}/lib/wheels/{w.name}", w.read_bytes()) for w in pl.build_pinned_wheels(cfg, refs, parent, Path(tmp))]


def application_pins(cfg: dict, app: dict, refs: dict) -> str:
    """application.yaml: the one statement of what the application is: framework release, the tag of every framework repository, the module's
    tag and its distribution file (plain YAML; the bundle's reader needs nothing else)."""
    lines = [f"application: {app['id']}", f"title: {app['title']}", f"release: {app['release']}", f"framework: {app['framework']}",
             "repositories:"]
    lines += [f"  {cfg['repos'][n]['repo']}: {ref}" for n, ref in refs.items()]
    lines += [f"  {cfg['repos'][n]['repo']}: {ref}" for n, ref in app["requires"].items()]    # pinned by the application itself, not by the framework release
    lines += [f"  {app['repo']}: {app['module']}", f"distribution: {app['repo']}/{app['distribution']}"]
    if len(app["distributions"]) > 1:
        lines += ["distributions:"] + [f"  - {app['repo']}/{d}" for d in app["distributions"]]
    return "\n".join(lines) + "\n"


def build(cfg: dict, release: str | None, parent: Path, out_dir: Path, app: dict | None = None) -> Path:
    """The framework bundle of ``release``, or, with ``app`` (pl.app_for), of the application's framework release plus its repository."""
    refs = pl.refs_for(cfg, app["framework"] if app else release, False)
    target = out_dir / (f"{app['repo']}-{app['release']}-source.zip" if app else f"drishti-platform-{release}-source.zip")
    sums: list[tuple[str, str]] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    found: list[str] = []
    wheels = pinned_wheels(cfg, refs, parent)                                 # first: a wheel that is missing or not the pinned one leaves no zip behind
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name: str, data: bytes, mode: int = 0o644) -> None:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            found.extend(evidence_check.refuse([(name, data)]))
            info.external_attr = (mode & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
            sums.append((hashlib.sha256(data).hexdigest(), name))

        for name, ref in {**refs, **(app["requires"] if app else {})}.items():
            folder = parent / cfg["repos"][name]["repo"]
            if not folder.is_dir():
                raise pl.PlatformError(f"{folder} not found: run clone_all.py first")
            prefix = cfg["repos"][name]["repo"] + "/"
            with tarfile.open(fileobj=io.BytesIO(archive(folder, ref))) as tar:
                for m in tar.getmembers():
                    if not m.isfile() or not keep_member(m.name):
                        continue
                    put(prefix + m.name, tar.extractfile(m).read(), m.mode)
        if app:                                                               # the application's repository at its module tag, and the pins
            folder = parent / app["repo"]
            if not folder.is_dir():
                raise pl.PlatformError(f"{folder} not found: run clone_all.py --application {app['id']} first")
            with tarfile.open(fileobj=io.BytesIO(archive(folder, app["module"]))) as tar:
                for m in tar.getmembers():
                    if m.isfile() and keep_member(m.name):
                        put(app["repo"] + "/" + m.name, tar.extractfile(m).read(), m.mode)
            put("application.yaml", application_pins(cfg, app, refs).encode("utf-8"))
        for f in TOP_FILES:
            data = (pl.HERE / f).read_bytes()
            put(f, with_need(data.decode("utf-8"), app["repo"]).encode("utf-8") if app and f.endswith(".md") and f.startswith(("README", "START_HERE")) else data)
        for f in sorted((pl.HERE / "parent-run-configs").glob("*.run.xml")):   # the IntelliJ launchers, beside the pom
            put("run-configs/" + f.name, f.read_bytes())
        for name, data in wheels:                                             # the pinned Python wheels, where Drishti looks for them
            put(name, data)
        z.writestr("SHA-256SUMS", "".join(f"{h}  {n}\n" for h, n in sorted(sums, key=lambda s: s[1])))
    if found:                                                                  # an environment or a secret never leaves in a bundle
        target.unlink()
        raise pl.PlatformError("the bundle would hold an environment or a secret, nothing written: " + "; ".join(found[:5]))
    return target


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release")
    p.add_argument("--everything", action="store_true", help="with --release: drishti-everything-<release>-source.zip, every live repository (bundle_everything.py)")
    p.add_argument("--profile", type=Path, help="with --everything: the organisation profile README (.github/profile/README.md), stored as org-profile/README.md")
    p.add_argument("--extra", type=Path, help="with --everything: a folder of built documents, stored under docs-built/")
    p.add_argument("--application", help="an application id from platform.yaml, such as drishti.genomics")
    p.add_argument("--applications", action="store_true", help="with --release: one source zip per application of that release")
    p.add_argument("--app-release", help="the application's release (default: the newest released)")
    p.add_argument("--parent", type=Path, default=pl.default_parent())
    p.add_argument("--out", type=Path, default=Path.cwd())
    a = p.parse_args(argv)
    try:
        cfg = pl.load()
        if bool(a.application) == bool(a.release):
            raise pl.PlatformError("give --release <name> or --application <id>, not both and not neither")
        if a.everything:
            if a.application or not a.release:
                raise pl.PlatformError("--everything needs --release <name> (and no --application)")
            import bundle_everything
            release = pl.resolve_release(cfg, a.release)
            if bundle_everything.index_changed(pl.HERE, release):
                raise pl.PlatformError(f"{pl.HERE} differs from its commit of {release} (the tag, or HEAD while there is none): commit the changes or check that commit out, so that the zip holds the row it was built from")
            target = bundle_everything.build(cfg, pl.resolve_release(cfg, a.release), a.parent.resolve(), a.out.resolve(), a.profile, extra=a.extra)
            print(f"{target} ({target.stat().st_size} bytes)")
            return 0
        if a.applications:
            if a.application:
                raise pl.PlatformError("--applications needs --release <name> (and no --application)")
            for item in (p for p in pl.pinned(cfg, pl.resolve_release(cfg, a.release)) if p["kind"] == "application"):
                target = build(cfg, None, a.parent.resolve(), a.out.resolve(), pl.app_for(cfg, item["app"], next(n for n, r in cfg["applications"][item["app"]]["releases"].items() if r["module"] == item["ref"])))
                print(f"{target} ({target.stat().st_size} bytes)")
            return 0
        app = pl.app_for(cfg, a.application, a.app_release) if a.application else None
        target = build(cfg, None if app else pl.resolve_release(cfg, a.release), a.parent.resolve(), a.out.resolve(), app)
    except pl.PlatformError as e:
        return pl.fail(e)
    print(f"{target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
