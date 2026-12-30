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


def remove_tree(path: Path | str) -> None:
    """drill/clean.py remove_tree (its home: the drill folder runs on its own): a folder with read-only parts made writable first, then removed."""
    sys.path.insert(0, str(HERE / "drill"))
    import clean
    clean.remove_tree(path)


class PlatformError(Exception):
    """A problem the user can fix; the scripts print the message and exit 2."""


def _scalar(text: str):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text in ("true", "false"):
        return text == "true"
    return text


#: the date of a release whose cut was made at sprint start, until the publish day is written (drill/cut.py redate)
PENDING = "unreleased"


def release_row_date(text: str, release: str) -> "re.Match | None":
    """The ``date:`` line of the release's row in platform.yaml's text (group 2 is its value), or None."""
    m = re.search(rf"(?m)^releases:\n(?:(?: .*)?\n)*?  {re.escape(release)}:\n((?:    .*\n)*)", text)
    if not m:
        return None
    return re.compile(r"(?m)^(    date:[ \t]*)(\S+)[ \t]*$").search(text, m.start(1), m.end(1))


def publish_date_only(old: str, new: str, release: str) -> bool:
    """True when platform.yaml changed from ``old`` to ``new`` in exactly one thing: the release row's date, from ``unreleased`` to a day (cut.py redate)."""
    a, b = release_row_date(old, release), release_row_date(new, release)
    return bool(a and b and a[2] == PENDING and re.fullmatch(r"\d{4}-\d\d-\d\d", b[2]) and new[:b.start(2)] + PENDING + new[b.end(2):] == old)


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


def app_row_problems(cfg: dict) -> list[str]:
    """Every application release, pending ones too, names a framework that is a key of ``releases:`` (the release key, never a version label such
    as the framework's own number); a released one names a released framework. Empty when all rows are consistent."""
    rels, out = cfg.get("releases", {}), []
    for aid, spec in (cfg.get("applications") or {}).items():
        for rname, rel in (spec.get("releases") or {}).items():
            fw = rel.get("framework")
            if fw not in rels:
                out.append(f"application {aid} {rname} ({rel.get('status', '?')}) names framework {fw!r}, which is not a release of platform.yaml (known: {', '.join(list(rels)[:4])}, ...)")
            elif rel.get("status") == "released" and rels[fw].get("status") != "released":
                out.append(f"application {aid} {rname} is released but its framework {fw} is {rels[fw].get('status', '?')}")
    return out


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


# the Python wheels Drishti pins and needs at its start: product -> (pin file in drishti/lib, the wheel's name)
PINNED_WHEELS = {"lake": ("lake-wheel.pin", "drishti_lake"), "api": ("api-wheel.pin", "drishti_client")}


def wheel_pin(cfg: dict, refs: dict, parent: Path, product: str) -> dict | None:
    """drishti/lib/<product>-wheel.pin at the Drishti ref: ref, version, sha256. None only for the Drishti API's pin in a Drishti from before that pin
    (it has no tools/sdkwheel.py, which reads it); a Drishti that needs the pin and lacks it is refused."""
    fw, at, name = parent / cfg["repos"]["drishti"]["repo"], refs["drishti"], "lib/" + PINNED_WHEELS[product][0]
    if not fw.is_dir():
        raise PlatformError(f"{fw} not found: run clone_all.py first")
    if product == "api":
        r = subprocess.run(["git", "ls-tree", "--name-only", at, "--", name, "tools/sdkwheel.py"], cwd=fw, capture_output=True, text=True)
        if r.returncode != 0:
            raise PlatformError(f"{fw.name}: cannot read {at}: {r.stderr.strip()}")
        if not r.stdout.strip():
            return None
    return dict(l.split("=", 1) for l in git_show(fw, at, name).splitlines() if l and not l.startswith("#") and "=" in l)


def build_pinned_wheel(cfg: dict, refs: dict, parent: Path, out: Path, product: str) -> Path | None:
    """Build a pinned wheel from its product's checkout at the pin's ref (uv build is reproducible), check its SHA-256 against the
    pin, and leave it in <out>. One path: the ref is resolved in the checkout; only a tag-form ref (v<digit>...) that does not exist yet,
    for a develop set (refs["drishti"] == "HEAD"), is built from the checkout's HEAD instead. The sha256 check always decides.
    None when this Drishti has no such pin (wheel_pin)."""
    file, stem = PINNED_WHEELS[product]
    pin = wheel_pin(cfg, refs, parent, product)
    if pin is None:
        return None
    missing = [k for k in ("ref", "version", "sha256") if not pin.get(k)]
    if missing:
        raise PlatformError(f"lib/{file} lacks {', '.join(missing)}: the {stem} wheel is never built unchecked")
    clone = parent / cfg["repos"][product]["repo"]
    if not clone.is_dir():
        raise PlatformError(f"{clone} not found: the {stem} wheel that lib/{file} pins is built from it (run clone_all.py first)")
    ref, what = pin["ref"], pin["ref"]
    if subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref + "^{commit}"], cwd=clone, capture_output=True).returncode != 0:
        tag_form = bool(re.match(r"^v\d", ref))
        if not (tag_form and refs.get("drishti") == "HEAD"):
            raise PlatformError(f"{clone.name}: pinned ref '{ref}' does not exist" + ("; a release is built from its tag or not at all" if tag_form else ""))
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=clone, capture_output=True, text=True)
        if head.returncode != 0:
            raise PlatformError(f"{clone.name}: no HEAD to build from (tag {ref} not cut yet)")
        ref, what = "HEAD", f"HEAD {head.stdout.strip()[:10]}; tag {pin['ref']} not cut yet"
        print(f"build_pinned_wheel: {stem} built from {what}")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / product
        with tarfile.open(fileobj=io.BytesIO(archive(clone, ref))) as tar:
            tar.extractall(src, filter="data")
        built = Path(tmp) / "wheels"
        r = subprocess.run(["uv", "build", "--wheel", str(src / "python"), "--out-dir", str(built)], capture_output=True, text=True)
        if r.returncode != 0:
            raise PlatformError(f"the {stem} wheel did not build (uv build): {r.stderr.strip()[-400:]}")
        wheel = built / f"{stem}-{pin['version']}-py3-none-any.whl"
        if not wheel.is_file():
            raise PlatformError(f"{clone.name} at {what} builds {', '.join(sorted(f.name for f in built.glob('*.whl'))) or 'no wheel'}, not the pinned {wheel.name}")
        data = wheel.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise PlatformError(f"the {stem} wheel built from {what} is not the one Drishti pins (sha256 {pin['sha256']})")
    target = out / wheel.name
    target.write_bytes(data)
    return target


def build_pinned_wheels(cfg: dict, refs: dict, parent: Path, out: Path) -> list[Path]:
    """Every wheel this Drishti pins, each built and checked (build_pinned_wheel)."""
    return [w for w in (build_pinned_wheel(cfg, refs, parent, out, p) for p in PINNED_WHEELS) if w]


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
    gone = [r for r in missing_live(cfg, {p["repo"] for p in out}) if r != index_repo(cfg) and r not in later_than(cfg, release)]  # the index carries the row itself
    if gone:
        raise PlatformError(f"release '{release}' pins no ref for the live repositories: {', '.join(gone)} (add them to the row in platform.yaml)")
    return out


def index_repo(cfg: dict) -> str:
    """The index repository's name: the first mirror: entry."""
    return next(iter(cfg.get("mirror") or {"drishti-platform": ""}))


def later_than(cfg: dict, release: str) -> set[str]:
    """The repositories whose first release (since:) comes after ``release``: a release with no row in platform.yaml yet, or whose oldest row is above it
    (rows run newest first; since: i10 is the rows i10a ... i10b.2). An older row names no ref for them."""
    order = list(cfg["releases"])
    at = order.index(release) if release in order else len(order)

    def first(since: str) -> int | None:            # the oldest row of that release (i10 is i10a ... i10b.2), None before any
        rows = [i for i, k in enumerate(order) if k == since or k.startswith(since) and not k[len(since)].isdigit()]
        return max(rows) if rows else None
    return {s["repo"] for s in cfg["repos"].values() if "since" in s and ((f := first(str(s["since"]).split("#")[0].strip())) is None or f < at)}


def missing_live(cfg: dict, have: set[str]) -> list[str]:
    """Live repositories (mirror: minus archived:, the index included) that ``have`` does not contain."""
    return [r for r in cfg.get("mirror") or {} if r not in (cfg.get("archived") or {}) and r not in have]
