# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Shared by clone_all.py, build_all.py, make_bundle.py and make_wheels.py: reads platform.yaml (a subset of YAML, standard library only)."""
from __future__ import annotations

import re
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


class PlatformError(Exception):
    """A problem the user can fix; the scripts print the message and exit 2."""


def _scalar(text: str):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text in ("true", "false"):
        return text == "true"
    return text


def parse_yaml(text: str) -> dict:
    """Nested maps by indentation, scalars, # comment lines. Nothing else is supported (on purpose)."""
    root: dict = {}
    stack = [(-1, root)]
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        body = raw.strip()
        if ":" not in body:
            raise PlatformError(f"platform.yaml line {number}: expected 'key: value'")
        key, _, value = body.partition(":")
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if not stack:
            raise PlatformError(f"platform.yaml line {number}: bad indentation")
        parent = stack[-1][1]
        if value.strip() == "":
            child: dict = {}
            parent[key.strip()] = child
            stack.append((indent, child))
        else:
            parent[key.strip()] = _scalar(value)
    return root


def load(path: Path | None = None) -> dict:
    path = path or HERE / "platform.yaml"
    if not path.is_file():
        raise PlatformError(f"{path} not found")
    data = parse_yaml(path.read_text(encoding="utf-8"))
    for need in ("url_base", "repos", "releases"):
        if need not in data:
            raise PlatformError(f"platform.yaml has no '{need}'")
    return data


def repo_url(cfg: dict, name: str) -> str:
    return f"{cfg['url_base'].rstrip('/')}/{cfg['repos'][name]['repo']}.git"


def resolve_release(cfg: dict, release: str | None) -> str | None:
    """``latest`` is the newest released platform release (the first in platform.yaml with status released); any other name is itself.
    The launchers use ``latest``, so they never name an old release."""
    if release != "latest":
        return release
    for name, rel in cfg["releases"].items():
        if rel.get("status") == "released":
            return name
    raise PlatformError("no release in platform.yaml is marked released")


def is_commit(ref: str) -> bool:
    """A commit id (7 to 40 hex characters): an untagged release part pinned by its commit."""
    return re.fullmatch(r"[0-9a-f]{7,40}", ref) is not None


def refs_for(cfg: dict, release: str | None, develop: bool, branch: str = "develop") -> dict:
    """The ref (tag or branch) of every repository, in install order. ``develop``: every repository on ``branch`` (one with a ``develop_branch`` is on that branch: it has no branch per release); a repository a later
    release no longer pins (``until``) is left out."""
    names = list(cfg["repos"])
    if develop:
        return {n: cfg["repos"][n].get("develop_branch", branch) for n in names if "until" not in cfg["repos"][n]}
    if not release:
        raise PlatformError("give --release <name> (or --develop); known: " + ", ".join(cfg["releases"]))
    release = resolve_release(cfg, release)
    if release not in cfg["releases"]:
        raise PlatformError(f"unknown release '{release}'; known: " + ", ".join(cfg["releases"]))
    rel = cfg["releases"][release]
    # a repository added later has no ref in an older release; one marked ``until`` (the last release that pins it) has none after it
    names = [n for n in names if n in rel or ("since" not in cfg["repos"][n] and "until" not in cfg["repos"][n])]
    missing = [n for n in names if n not in rel]
    if missing:
        raise PlatformError(f"release '{release}' names no tag for: {', '.join(missing)}")
    return {n: rel[n] for n in names}


def app_for(cfg: dict, app: str, release: str | None) -> dict:
    """One release of a domain application (platform.yaml ``applications:``): its repository, its distribution file, its module tag, and the
    platform release (the framework) it runs on. An application = framework tag + module tag + distribution. ``latest`` or no name is the
    newest released one; a repository of an application is never in ``repos:`` (a framework install has none)."""
    apps = cfg.get("applications", {})
    if app not in apps:
        raise PlatformError(f"unknown application '{app}'; known: " + (", ".join(apps) or "none"))
    spec = apps[app]
    rels = spec.get("releases", {})
    if release in (None, "latest"):
        release = next((n for n, r in rels.items() if r.get("status") == "released"), None)
        if release is None:
            raise PlatformError(f"application '{app}' has no released release; give --app-release (known: " + ", ".join(rels) + ")")
    if release not in rels:
        raise PlatformError(f"application '{app}' has no release '{release}'; known: " + ", ".join(rels))
    rel = rels[release]
    for need in ("framework", "module"):
        if need not in rel:
            raise PlatformError(f"application '{app}' release '{release}' names no {need}")
    requires = dict(rel.get("requires", {}))                                  # repositories the application pins itself (its engine), key of repos: -> tag
    for key in requires:
        if key not in cfg["repos"]:
            raise PlatformError(f"application '{app}' release '{release}' requires '{key}', which is not a repository of platform.yaml")
    distributions = [d.strip() for d in str(spec.get("distributions", "")).split(",") if d.strip()] or [spec["distribution"]]   # comma-separated; "distribution" is the first
    return {"id": app, "repo": spec["repo"], "title": spec.get("title", app), "distribution": spec["distribution"], "distributions": distributions,
            "release": release, "status": rel.get("status", "?"), "framework": rel["framework"], "module": rel["module"], "requires": requires}


def app_url(cfg: dict, app: dict) -> str:
    return f"{cfg['url_base'].rstrip('/')}/{app['repo']}.git"


def default_parent() -> Path:
    return HERE.parent


def fail(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return 2


def archive(folder: Path, ref: str) -> bytes:
    """git archive of <ref> in <folder> (a tar)."""
    check = subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref + "^{commit}"], cwd=folder, capture_output=True)
    if check.returncode != 0:
        raise PlatformError(f"{folder.name}: '{ref}' does not exist yet")
    out = subprocess.run(["git", "archive", "--format=tar", ref], cwd=folder, capture_output=True)
    if out.returncode != 0:
        raise PlatformError(f"git archive failed in {folder}: {out.stderr.decode(errors='replace')}")
    return out.stdout


def git_show(folder: Path, ref: str, path: str) -> str:
    """A file's text at a ref, read from git (never the working tree)."""
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=folder, capture_output=True, text=True)
    if r.returncode != 0:
        raise PlatformError(f"{folder.name}: {path} not found at {ref}: {r.stderr.strip()}")
    return r.stdout


def lake_pin(cfg: dict, refs: dict, parent: Path) -> dict:
    """drishti/lib/lake-wheel.pin at the Drishti ref: ref, version, sha256."""
    text = git_show(parent / cfg["repos"]["drishti"]["repo"], refs["drishti"], "lib/lake-wheel.pin")
    return dict(l.split("=", 1) for l in text.splitlines() if l and not l.startswith("#") and "=" in l)


def build_lake_wheel(cfg: dict, refs: dict, parent: Path, out: Path) -> Path:
    """Build the pinned Lake wheel from the Lake checkout at the pin's ref (uv build is reproducible), check its SHA-256 against the
    pin, and leave it in <out>. One path: the ref is resolved in the checkout; only a tag-form ref (v<digit>...) that does not exist yet,
    for a develop set (refs["drishti"] == "HEAD"), is built from the checkout's HEAD instead. The sha256 check always decides."""
    pin = lake_pin(cfg, refs, parent)
    missing = [k for k in ("ref", "version", "sha256") if not pin.get(k)]
    if missing:
        raise PlatformError(f"lib/lake-wheel.pin lacks {', '.join(missing)}: the Lake wheel is never built unchecked")
    lake = parent / cfg["repos"]["lake"]["repo"]
    ref, what = pin["ref"], pin["ref"]
    if subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref + "^{commit}"], cwd=lake, capture_output=True).returncode != 0:
        tag_form = bool(re.match(r"^v\d", ref))
        if not (tag_form and refs.get("drishti") == "HEAD"):
            raise PlatformError(f"{lake.name}: pinned ref '{ref}' does not exist" + ("; a release is built from its tag or not at all" if tag_form else ""))
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=lake, capture_output=True, text=True)
        if head.returncode != 0:
            raise PlatformError(f"{lake.name}: no HEAD to build from (tag {ref} not cut yet)")
        ref, what = "HEAD", f"HEAD {head.stdout.strip()[:10]}; tag {pin['ref']} not cut yet"
        print(f"build_lake_wheel: built from {what}")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "lake"
        with tarfile.open(fileobj=io.BytesIO(archive(lake, ref))) as tar:
            tar.extractall(src, filter="data")
        built = Path(tmp) / "wheels"
        r = subprocess.run(["uv", "build", "--wheel", str(src / "python"), "--out-dir", str(built)], capture_output=True, text=True)
        if r.returncode != 0:
            raise PlatformError(f"the Lake wheel did not build (uv build): {r.stderr.strip()[-400:]}")
        wheel = built / f"drishti_lake-{pin['version']}-py3-none-any.whl"
        data = wheel.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise PlatformError(f"the Lake wheel built from {what} is not the one Drishti pins (sha256 {pin['sha256']})")
    target = out / wheel.name
    target.write_bytes(data)
    return target


# ---- one place per release: every live repository pinned by a release row (platform.yaml repos: + extras:) ----------------------------

def pinned(cfg: dict, release: str) -> list[dict]:
    """Every repository the release row pins, in install order then the extras: key, repo, ref, kind, title, what. Raises when the
    row names no ref for a live repository (see missing_live), so a release is never built or published with a repository missing."""
    release = resolve_release(cfg, release)
    if release not in cfg["releases"]:
        raise PlatformError(f"unknown release '{release}'; known: " + ", ".join(cfg["releases"]))
    row = cfg["releases"][release]
    out = []
    for n, ref in refs_for(cfg, release, False).items():
        spec = cfg["repos"][n]
        out.append({"key": n, "repo": spec["repo"], "ref": ref, "kind": "framework", "title": spec.get("title", spec["repo"]), "what": spec.get("what", "")})
    for k, spec in cfg.get("extras", {}).items():
        if k in row:
            out.append({"key": k, "repo": spec["repo"], "ref": row[k], "kind": spec["kind"], "title": spec.get("title", spec["repo"]), "what": spec.get("what", ""), "app": spec.get("app")})
    gone = missing_live(cfg, release, {p["repo"] for p in out})
    if gone:
        raise PlatformError(f"release '{release}' pins no ref for the live repositories: {', '.join(gone)} (add them to the row in platform.yaml)")
    return out


def missing_live(cfg: dict, release: str, have: set[str]) -> list[str]:
    """Live repositories (mirror: minus the index and the ones a row no longer pins, until:) that ``have`` does not contain."""
    retired = {s["repo"] for s in cfg["repos"].values() if "until" in s}
    index = next(iter(cfg["mirror"]))                                         # the first mirror entry is the index repository
    return [r for r in cfg["mirror"] if r != index and r not in retired and r not in have]
