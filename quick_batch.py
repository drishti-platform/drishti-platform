# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The batch set of the i11 test plan (section 2a, 2b): ``quick.py batch --build`` builds the chain ONCE and publishes ``i11-batch/B<nn>/``.

    B<nn>/src/<repo>   detached clones at the batch shas, in drill layout (the framework folder is named ``drishti``)
    B<nn>/m2/          the Maven repository of the chain build (tools, api, ai, lake, engines, rachana, risk, math and the framework installed)
    B<nn>/BATCH.json   what the set is made of (below)         B<nn>/env.sh   the environment of every run: ``source $BATCH/env.sh <lane folder>``
then ``chmod -R a-w``, then the ``current`` link is switched in one step (``ln -s`` + ``mv -T``); the newest two sets are kept.

BATCH.json::
    {"batch": "B01", "built": "<ts>", "ref": "origin/i11/develop",
     "repositories": {"<folder>": "<sha>"},                       # the clone's HEAD, every repository of the set
     "jar": {"file": "drishti-server-<v>-exec.jar", "sha256": "<hex>"},
     "sdk": {"path": "src/drishti/sdk", "tree_sha256": "<hex>", "files": N},
     "dmods": {"<name>.dmod": "<sha256>"}, "first_party_yaml": "<sha256>|null",    # stock modules and the applications' modules, packed against THAT jar
     "pack": {"elements": {"label": "<version>", "tree_sha256": "<hex>"}},         # the vendored Elements pack of the framework clone
     "lake": {"hash": "<lake_cache.py hash>|null", "wheel_ref": "v0.9.5", "wheel_sha256": "<hex>"},
     "m2": "m2", "build": [{"step": "chain", "rc": 0, "seconds": 1021.4}]}

The build steps run through heavy.sh (one slot, HEAVY_TIMEOUT 60m) unless ``--no-heavy``; ``--skip-build`` records what the clones already hold
(a set whose artefacts were built by hand, or a test); ``--dry-run`` prints the plan. Nothing here edits heavy.sh or drill.sh."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "guards"))
import guard_lib as gl  # noqa: E402

BATCH_ROOT = Path.home() / "drishti-bench-scratch" / "i11-batch"
HEAVY = Path.home() / ".cache" / "drishti-lanes" / "heavy.sh"
KEEP = 2
#: repositories of the set beyond platform.yaml's ``repos`` (the index itself and the applications)
EXTRA = ("drishti-platform", "drishti-banking", "drishti-rupaka", "drishti-genomics", "drishti-risk")      # drishti-risk: Banking's own pin (0.2.6); the framework drill needs it built (tck/recorded, engine JARs)
#: env.sh variable -> repository folder (a lane that has its own worktree of the repository uses that)
HOMES = {"DRISHTI_FRAMEWORK": "drishti", "DRISHTI_TOOLS_HOME": "drishti-tools", "DRISHTI_AI_HOME": "drishti-ai", "DRISHTI_API_HOME": "drishti-api",
         "DRISHTI_RUPAKA_HOME": "drishti-rupaka", "DRISHTI_RISK_HOME": "drishti-risk", "DRISHTI_ENGINES_HOME": "drishti-platform-engines",
         "DRISHTI_BANKING_HOME": "drishti-banking", "DRISHTI_ELEMENTS_HOME": "drishti-elements", "DRISHTI_RACHANA_HOME": "drishti-rachana", "DRISHTI_RACHANA": "drishti-rachana",
         "DRISHTI_LAKE_HOME": "drishti-lake"}


def say(msg: str) -> None:
    print(f"quick: {msg}", flush=True)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def set_ids(root: Path) -> list[str]:
    return sorted((d.name for d in root.glob("B[0-9][0-9]*") if d.is_dir()), key=lambda n: int(re.sub(r"\D", "", n) or 0))


def next_id(root: Path) -> str:
    ids = set_ids(root)
    last = int(re.sub(r"\D", "", ids[-1])) if ids else 0
    return f"B{last + 1:02d}"


def repo_folders(index: Path) -> list[str]:
    """The folders of the set: platform.yaml's ``repos`` that are not retired (no ``until``), the index and the applications."""
    import platform_lib as pl
    cfg = pl.load(index / "platform.yaml")
    names = [spec["repo"] for spec in cfg["repos"].values() if "until" not in spec]
    return list(dict.fromkeys(names + list(EXTRA)))


def branch_overrides(index: Path) -> dict[str, list[str]]:
    """Folder -> refs for a repository with a ``develop_branch`` in platform.yaml (drishti-math has no i11/develop): the set takes that branch, never main."""
    import platform_lib as pl
    cfg = pl.load(index / "platform.yaml")
    return {spec["repo"]: [f"origin/{spec['develop_branch']}", spec["develop_branch"]] for spec in cfg["repos"].values() if "develop_branch" in spec}


def resolve_ref(clone: Path, refs: list[str]) -> str | None:
    for ref in refs:
        r = subprocess.run(["git", "-C", str(clone), "rev-parse", "--verify", "-q", ref + "^{commit}"], capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
    return None


def find_clone(parent: Path, name: str, base_url: str = "") -> Path | None:
    """The clone of repository ``name`` (platform.yaml's ``repo`` value) under ``parent``: the folder of that name, else the clone whose origin URL names the repository
    (the host folder ``drishti-engines`` is the clone of ``drishti-platform-engines``): never resolved by folder name alone, no folder is renamed."""
    direct = parent / name
    if (direct / ".git").exists():
        return direct
    want = {name, (base_url.rstrip("/") + "/" + name) if base_url else name}
    for d in sorted(p for p in parent.iterdir() if (p / ".git").exists()) if parent.is_dir() else []:
        r = subprocess.run(["git", "-C", str(d), "remote", "get-url", "origin"], capture_output=True, text=True)
        url = r.stdout.strip().removesuffix(".git").rstrip("/") if r.returncode == 0 else ""
        if url and (url.rsplit("/", 1)[-1] == name or url in want):
            return d
    return None


def clone_set(parent: Path, dest: Path, folders: list[str], refs: list[str], base_url: str = "", overrides: dict[str, list[str]] | None = None) -> dict[str, str]:
    """Detached clones at the sha the first resolvable ref names, found by repository name or origin URL (``find_clone``); a repository with no clone under ``parent`` is left out and said."""
    shas: dict[str, str] = {}
    for name in folders:
        src = find_clone(parent, name, base_url)
        if src is None:
            say(f"note: no clone of {name} under {parent}: not in this set")
            continue
        want = (overrides or {}).get(name, refs)
        sha = resolve_ref(src, want)
        if sha is None:
            raise SystemExit(f"quick: {src} has none of {', '.join(want)}")
        subprocess.run(["git", "clone", "-q", "--local", "--no-checkout", str(src), str(dest / name)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(dest / name), "checkout", "-q", "--detach", sha], check=True, capture_output=True)
        shas[name] = sha
    return shas


def place_pinned_wheels(index: Path, src: Path) -> list[Path]:
    """The wheels Drishti pins (lib/*-wheel.pin: Lake, the Drishti API) in the framework clone's lib/wheels, built from the set's own clones the way the release scripts do
    (platform_lib.build_pinned_wheel: uv build of the pinned ref, SHA-256 checked against the pin); never copied from an install. A product without a pin or a clone in the set is left out."""
    import platform_lib as pl
    cfg, out = pl.load(index / "platform.yaml"), []
    for product, (pin, _) in pl.PINNED_WHEELS.items():
        if not (src / "drishti" / "lib" / pin).is_file() or not (src / cfg["repos"][product]["repo"] / ".git").exists():
            continue
        try:
            out.append(pl.build_pinned_wheel(cfg, {"drishti": "HEAD"}, src, src / "drishti" / "lib" / "wheels", product))
        except pl.PlatformError as e:
            raise SystemExit(f"quick: the pinned wheels of the set: {e}")
    return out


def rupaka_install_line(src: Path, m2: Path) -> str:
    """Installs the rupaka jar into the Maven repository m2 (run in the rupaka checkout): Banking's build and tests resolve drishti-rupaka there. One line for the batch plan and drill_ready."""
    return (f"mvn -B -o -Drevision=$(sed -n 's/^-Drevision=//p' .mvn/maven.config) -s {shlex.quote(str(src / 'drishti' / 'sdk' / 'settings.xml'))} -Dmaven.repo.local={shlex.quote(str(m2))} "
            f"-Ddrishti.framework={shlex.quote(str(src / 'drishti'))} install -DskipTests -pl :drishti-rupaka -am")


def build_steps(index: Path, set_dir: Path) -> list[dict]:
    """The chain build and what must be made against it: data, so a leg and a test read the same list (UNVERIFIED end to end: first run is B01)."""
    src, m2 = set_dir / "src", set_dir / "m2"
    env = {"MAVEN_OPTS": f"-Dmaven.repo.local={m2}", "DRISHTI_LOCAL_MAVEN_REPO": str(m2), "DRISHTI_FRAMEWORK": str(src / "drishti")}
    steps = [{"step": "chain", "cwd": str(src), "env": env, "kind": "chain",
              "run": f"python3 {shlex.quote(str(index / 'build_all.py'))} --develop --parent {shlex.quote(str(src))} --skip-tests"},
             {"step": "sdk", "cwd": str(src / "drishti"), "env": env, "kind": "incremental", "run": "python3 tools/drishti.py build sdk --framework"}]
    if (src / "drishti-risk" / "java").is_dir():
        steps.append({"step": "install-drishti-risk", "cwd": str(src / "drishti-risk" / "java"), "env": env, "kind": "incremental",
                      "run": f"./mvnw -B -o install -DskipTests -Dmaven.repo.local={shlex.quote(str(m2))}"})
    for app in ("drishti-rupaka", "drishti-banking"):
        if (src / app).is_dir():
            # banking requires the rupaka module: its pack names the rupaka checkout (packed by the step before)
            steps.append({"step": f"pack-{app}", "cwd": str(src / app), "env": {**env, "DRISHTI_RUPAKA_HOME": str(src / "drishti-rupaka")}, "kind": "incremental", "run": "python3 tools/app.py build && python3 tools/app.py pack"})
            if app == "drishti-rupaka":      # banking's tests need the rupaka jar in the Maven repository (the rupaka leg's install step)
                steps.append({"step": "install-drishti-rupaka", "cwd": str(src / app), "env": env, "kind": "incremental", "run": rupaka_install_line(src, m2)})
    # the ONE shared demo lake, built once in the set's own clone before any part runs (never beside fw-lanes, whose pre-check refuses running Java)
    steps.append({"step": "shared-lake", "cwd": str(src / "drishti"), "kind": "incremental",
                  "env": {**env, "DRISHTI_LAKE_CACHE": os.environ.get("DRISHTI_LAKE_CACHE") or str(Path.home() / "drishti-bench-scratch" / "lake-cache"), "PYTHONDONTWRITEBYTECODE": "1"},
                  "run": "python3 tools/drillkit/lake_cache.py shared"})
    return steps


def run_steps(steps: list[dict], heavy: bool, python: str | None) -> list[dict]:
    done = []
    for s in steps:
        line = s["run"].replace("python3 ", (shlex.quote(python) + " ") if python else "python3 ") if s["run"].startswith("python3 ") else s["run"]
        cmd = ["bash", "-c", line]
        if heavy and HEAVY.is_file():
            cmd = [str(HEAVY), *cmd]
        say(f"build {s['step']}: {line}")
        t = time.time()
        r = subprocess.run(cmd, cwd=s["cwd"], env={**os.environ, **s["env"], "HEAVY_TIMEOUT": "60m"})
        done.append({"step": s["step"], "rc": r.returncode, "seconds": round(time.time() - t, 1)})
        if r.returncode:
            break
    return done


def tree_info(folder: Path) -> dict:
    h, n = _folder_hash(folder)
    return {"tree_sha256": h, "files": n}


def _folder_hash(folder: Path) -> tuple[str, int]:
    lines = sorted(f"{p.relative_to(folder).as_posix()} {sha256_file(p)}" for p in folder.rglob("*") if p.is_file())
    return gl.sha256("\n".join(lines).encode("utf-8")), len(lines)


def collect(set_dir: Path, name: str, ref: str, shas: dict[str, str], build: list[dict], python: str | None = None) -> dict:
    """Reads what the clones hold into the BATCH.json document (raises SystemExit when the exec jar is missing: a set without a jar is no set)."""
    src = set_dir / "src"
    fw = src / "drishti"
    jars = sorted((fw / "lib").glob("drishti-server-*-exec.jar")) if (fw / "lib").is_dir() else []
    if not jars:
        raise SystemExit(f"quick: no lib/drishti-server-*-exec.jar in {fw}: the chain build did not make the server jar")
    doc: dict = {"batch": name, "built": time.strftime("%Y-%m-%dT%H:%M:%S"), "ref": ref, "repositories": shas,
                 "jar": {"file": jars[-1].name, "sha256": sha256_file(jars[-1])}}
    sdk = fw / "sdk"
    doc["sdk"] = {"path": "src/drishti/sdk", **tree_info(sdk)} if sdk.is_dir() else None
    dmods: dict[str, str] = {}
    for base in [fw / "modules", *(src / a / d for a in ("drishti-rupaka", "drishti-banking", "drishti-genomics") for d in ("dist", "target", "modules"))]:
        if base.is_dir():
            for p in sorted(base.glob("*.dmod")):
                dmods[p.name] = sha256_file(p)
    doc["dmods"] = dmods
    fp = fw / "modules" / "first-party.yaml"
    doc["first_party_yaml"] = sha256_file(fp) if fp.is_file() else None
    tree = gl.FsTree(fw, "drishti") if fw.is_dir() else None
    pack = {}
    if tree is not None:
        roots = sorted({"/".join(p.split("/")[:3]) for p in tree.files() if p.startswith("vendor/drishti-elements/")})
        if len(roots) == 1:
            h, n = gl.tree_hash(tree, roots[0])
            pack["elements"] = {"label": roots[0].rsplit("/", 1)[-1], "tree_sha256": h}
    doc["pack"] = pack
    lake = {"hash": None, "built": None, "wheel_ref": None, "wheel_sha256": None}
    pin = fw / "lib" / "lake-wheel.pin"
    if pin.is_file():
        kv = dict(re.findall(r"^(\w+)=(\S+)", pin.read_text(encoding="utf-8"), re.M))
        lake["wheel_ref"], lake["wheel_sha256"] = kv.get("ref"), kv.get("sha256")
    lc = fw / "tools" / "drillkit" / "lake_cache.py"
    if lc.is_file():
        r = subprocess.run([python or sys.executable, str(lc), "hash"], cwd=fw, capture_output=True, text=True, timeout=120)
        lake["hash"] = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else None
        # the shared-lake build step's folder: `check` prints it when the lake is built for this hash (rc 1: not built, None)
        c = subprocess.run([python or sys.executable, str(lc), "check"], cwd=fw, capture_output=True, text=True, timeout=120,
                           env={**os.environ, "DRISHTI_LAKE_CACHE": os.environ.get("DRISHTI_LAKE_CACHE") or str(Path.home() / "drishti-bench-scratch" / "lake-cache")})
        lake["built"] = c.stdout.strip().splitlines()[-1] if c.returncode == 0 and c.stdout.strip() else None
    doc["lake"] = lake
    doc["m2"] = "m2"
    doc["build"] = build
    return doc


def env_sh(doc: dict, python: str) -> str:
    """The generated environment: nothing in it is typed by hand (plan 2b). ``source env.sh <lane folder>``."""
    q = shlex.quote
    homes = "\n".join(f'export {var}="$(home {q(repo)})"' for var, repo in HOMES.items())
    return f"""# Generated by quick.py batch for {doc['batch']} ({doc['built']}). Do not edit: a new batch writes a new file.
# Usage: source "$BATCH/env.sh" <lane folder>
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
B="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd -P)"
LANE="${{1:?source env.sh <lane folder>}}"
LANE="$(cd "$LANE" && pwd -P)" || return 1
home() {{ if [ -d "$LANE/$1" ]; then echo "$LANE/$1"; else echo "$B/src/$1"; fi; }}
export BATCH="$B" DRISHTI_BATCH="{doc['batch']}"
export DRISHTI_ENVS="$LANE/envs"; mkdir -p "$DRISHTI_ENVS"
# the set is read only: whatever writes under a framework's data folder (app.py pack, Genomics' conformance) writes into the run folder (command line > environment > settings file > default)
export DRISHTI_DATA_DIR="${{DRISHTI_DATA_DIR:-$LANE/data}}"; mkdir -p "$DRISHTI_DATA_DIR"
case "${{TMPDIR:-/tmp}}" in /tmp|/tmp/*) export TMPDIR="$HOME/drishti-bench-scratch/tmp";; esac; mkdir -p "${{TMPDIR:-$HOME/drishti-bench-scratch/tmp}}"
export TMPDIR="${{TMPDIR:-$HOME/drishti-bench-scratch/tmp}}"
export DRISHTI_PYTHON="${{DRISHTI_PYTHON:-{python}}}"
export DRISHTI_LAKE_CACHE="${{DRISHTI_LAKE_CACHE:-$HOME/drishti-bench-scratch/lake-cache}}"; mkdir -p "$DRISHTI_LAKE_CACHE"
{homes}
export DRISHTI_BATCH_JAR="$B/src/drishti/lib/{doc['jar']['file']}"
export DRISHTI_LOCAL_MAVEN_REPO="$LANE/m2"
export MAVEN_OPTS="${{MAVEN_OPTS:-}} -Dmaven.repo.local=$LANE/m2 -Dmaven.repo.local.tail=$B/m2"
_pin="$DRISHTI_FRAMEWORK/lib/lake-wheel.pin"
if [ -f "$_pin" ]; then _v="$(sed -n 's/^version=//p' "$_pin")"; export DRISHTI_LAKE_WHEEL="$DRISHTI_FRAMEWORK/lib/wheels/drishti_lake-$_v-py3-none-any.whl"; fi
# the drill's own values (drill/drill.env): the Python overlay (pytest-xdist, Pillow ...), Playwright's browsers, and the pinned Lake wheel first on the path
export DRILL_PYOVERLAY="${{DRILL_PYOVERLAY:-$HOME/drishti-bench-scratch/i9b-pyoverlay}}"
export PLAYWRIGHT_BROWSERS_PATH="${{PLAYWRIGHT_BROWSERS_PATH:-${{XDG_CACHE_HOME:-$HOME/.cache}}/ms-playwright}}"
export PYTHONPATH="${{DRISHTI_LAKE_WHEEL:+$DRISHTI_LAKE_WHEEL:}}$DRILL_PYOVERLAY${{PYTHONPATH:+:$PYTHONPATH}}"
export DRISHTI_FRAMEWORK_VERSION="$(basename "$DRISHTI_BATCH_JAR" | sed -n 's/^drishti-server-\\(.*\\)-exec\\.jar$/\\1/p')"
# a free block of 20 ports, started from a number the lane folder's name picks (never 18480/18791/18792/17480)
export DRISHTI_PORT_BASE="$("${{DRISHTI_PYTHON}}" - "$LANE" <<'PY'
import socket, sys, zlib
base = 20000 + (zlib.crc32(sys.argv[1].encode()) % 400) * 20
for start in range(base, base + 400 * 20, 20):
    socks = []
    try:
        for p in range(start, start + 20):
            s = socket.socket(); s.bind(("127.0.0.1", p)); socks.append(s)
        print(start); break
    except OSError:
        pass
    finally:
        for s in socks: s.close()
PY
)"
export DRISHTI_PORT_BASE
"""


def envs_digest(folder: Path | None = None) -> dict[str, str]:
    """sha256 of every file under the owner's settings folder (~/drishti-envs, or DRISHTI_OWNER_ENVS): taken before and after a tier 1+ run, a difference fails it."""
    f = folder or Path(os.environ.get("DRISHTI_OWNER_ENVS") or Path.home() / "drishti-envs")
    if not f.is_dir():
        return {}
    return {p.relative_to(f).as_posix(): sha256_file(p) for p in sorted(f.rglob("*")) if p.is_file()}


def _writable(p: Path) -> None:
    for d, dirs, files in os.walk(p):
        for n in [d] + [os.path.join(d, x) for x in files]:
            try:
                os.chmod(n, os.stat(n).st_mode | stat.S_IWUSR)
            except OSError:
                pass


def freeze(set_dir: Path) -> None:
    for d, dirs, files in os.walk(set_dir, topdown=False):
        for n in [os.path.join(d, x) for x in files] + [d]:
            if not os.path.islink(n):
                os.chmod(n, os.stat(n).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def publish(root: Path, set_dir: Path) -> list[str]:
    """Switches ``current`` in one step and deletes the sets beyond the newest ``KEEP``; returns the deleted names."""
    tmp = root / ".current.new"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    tmp.symlink_to(set_dir.name)
    os.replace(tmp, root / "current")
    gone = []
    for old in set_ids(root)[:-KEEP]:
        _writable(root / old)
        shutil.rmtree(root / old, ignore_errors=True)
        gone.append(old)
    return gone


def build_set(index: Path, parent: Path, root: Path | None = None, refs: list[str] | None = None, skip_build: bool = False, heavy: bool = True,
              dry_run: bool = False, python: str | None = None) -> int:
    root = Path(root or os.environ.get("DRISHTI_BATCH_ROOT") or BATCH_ROOT)
    refs = refs or ["origin/i11/develop", "origin/i10/develop", "origin/main"]
    name = next_id(root)
    set_dir = root / name
    folders = repo_folders(index)
    if dry_run:
        say(f"would build {name} in {set_dir} from {parent} at {refs[0]} (then {', '.join(refs[1:])}): {len(folders)} repositories")
        for s in build_steps(index, set_dir):
            say(f"  step {s['step']}: (cd {s['cwd']}) {s['run']}")
        return 0
    root.mkdir(parents=True, exist_ok=True)
    set_dir.mkdir()
    (set_dir / "src").mkdir()
    (set_dir / "m2").mkdir()
    logs = root / "logs"
    if logs.is_dir() and os.environ.get("DRILL_CLEAN", "1") != "0":     # disk guard 2 (owner 2026-12-15): only the latest earlier batch keeps its homes, lakes, m2s and SDK copies
        r = subprocess.run([sys.executable, str(HERE / "drill" / "clean.py"), "batch-logs", "--root", str(logs), "--keep", "1"], capture_output=True, text=True)
        say(f"{name}: older batches' heavy folders removed: {(r.stdout.strip().splitlines() or ['nothing'])[-1]}")
    seed = (os.environ.get("DRISHTI_BATCH_M2_SEED") or "").strip()      # a Maven repository to start from (offline machines): copied once, never written
    if seed and Path(seed).is_dir():
        # not the framework group: the set builds those artefacts (a stale same-version jar there masks the build, e.g. the pre-rename items package)
        subprocess.run(["rsync", "-a", "--exclude", "/com/ash/drishtiplatform/framework/", seed + "/", str(set_dir / "m2") + "/"], check=True)
        say(f"{name}: Maven repository seeded from {seed} (without the framework group)")
    began = time.time()
    import platform_lib as pl
    shas = clone_set(parent, set_dir / "src", folders, refs, str(pl.load(index / "platform.yaml").get("url_base", "")), branch_overrides(index))
    say(f"{name}: {len(shas)} clone(s) at {', '.join(sorted({s[:8] for s in shas.values()}))}")
    build: list[dict] = []
    if not skip_build:
        wheels = place_pinned_wheels(index, set_dir / "src")
        say(f"pinned wheels: {', '.join(w.name for w in wheels) or 'none (no pin, or no clone of their product in the set)'}")
        build = run_steps(build_steps(index, set_dir), heavy, python)
        if any(b["rc"] for b in build):
            say(f"FAILED: the build of {name} failed at step {build[-1]['step']}; {set_dir} is kept for the log, not published")
            return 1
        stale = stale_seed(set_dir / "m2", began)
        if stale:
            say(f"FAILED: {len(stale)} jar(s) of the Maven seed sit in a group this build rebuilt, at a version it produced, and were not rebuilt (a stale jar masks the build): "
                + ", ".join(stale[:5]) + (" ..." if len(stale) > 5 else "") + f"; remove them from the seed ({seed or 'DRISHTI_BATCH_M2_SEED'}) or from {set_dir / 'm2'}")
            return 1
    doc = collect(set_dir, name, refs[0], shas, build, python)
    (set_dir / "BATCH.json").write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    (set_dir / "env.sh").write_text(env_sh(doc, shlex.quote(python or sys.executable)), encoding="utf-8")
    freeze(set_dir)
    gone = publish(root, set_dir)
    say(f"{name} published as {root / 'current'} in {time.time() - began:.0f}s" + (f"; removed {', '.join(gone)}" if gone else ""))
    return 0


def stale_seed(m2: Path, since: float) -> list[str]:
    """Jars of the seed that this build did not rebuild but that sit in a group it DID rebuild, at a version the build produced: the same-version jar the Maven resolver
    would take instead of the checkout's (test-kit review 2026-12-15, item 8: stale seed m2 false reds). A group none of whose jars is newer than ``since`` was not built
    here (its repository is pinned from the seed) and is left alone."""
    base = m2 / "com" / "ash" / "drishtiplatform"
    fresh: dict[str, set[str]] = {}
    old: list[tuple[str, str, Path]] = []
    for jar in base.rglob("*.jar"):
        rel = jar.relative_to(base).parts
        if len(rel) < 4:
            continue
        group, version = rel[0], rel[-2]
        if jar.stat().st_mtime >= since:
            fresh.setdefault(group, set()).add(version)
        else:
            old.append((group, version, jar))
    return sorted(str(j.relative_to(m2)) for g, v, j in old if v in fresh.get(g, ()))


def describe(batch: Path) -> list[str]:
    """The lines ``quick.py report`` prints for a batch set."""
    f = batch / "BATCH.json"
    if not f.is_file():
        return [f"{batch}: no BATCH.json"]
    d = json.loads(f.read_text(encoding="utf-8"))
    packs = ", ".join(k + " " + str(v.get("label")) for k, v in (d.get("pack") or {}).items()) or "none"
    lines = [f"batch {d.get('batch')} built {d.get('built')} from {d.get('ref')}: {len(d.get('repositories') or {})} repositories, jar {str((d.get('jar') or {}).get('sha256'))[:12]} ({(d.get('jar') or {}).get('file')}), "
             f"{len(d.get('dmods') or {})} dmod(s), sdk {'yes' if d.get('sdk') else 'no'}, pack {packs}, lake {((d.get('lake') or {}).get('hash') or '?')[:12]}"]
    lines += [f"  {n:<26} {str(s)[:10]}" for n, s in sorted((d.get("repositories") or {}).items())]
    return lines


def run_script(set_dir: Path, plan: list[dict], run_dir: Path, heavy: bool, index: Path) -> str:
    """The detached runner: ``source env.sh``, then each planned entry in its repository's clone of the set, logged to ``<repo>--<name>.log``, one
    ``summary.tsv`` line (repo, name, rc, seconds) and one tier 2 metrics line each. An entry that is refused is a failed line, never a skip; a red entry does not
    stop the others (the lead reads the table)."""
    q = shlex.quote
    lines = ["#!/usr/bin/env bash", f"# Generated by quick.py batch --run for {set_dir.name}. Do not edit.",
             "# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.",
             "set -u", f"export RUN={q(str(run_dir))}", f"source {q(str(set_dir / 'env.sh'))} \"$RUN\" || exit 3",
             "mkdir -p \"$RUN/bin\"; printf '#!/usr/bin/env bash\\nexec \"%s\" \"$@\"\\n' \"$DRISHTI_PYTHON\" > \"$RUN/bin/python3\"; chmod +x \"$RUN/bin/python3\"; export PATH=\"$RUN/bin:$PATH\"",
             ": > \"$RUN/summary.tsv\"; FAIL=0",
             f"HEAVY={q(str(HEAVY))}", "metric() { python3 " + q(str(index / "quick.py")) + " metric --tier 2 --repository \"$1\" --lane \"batch-$2\" --run-s \"$3\" --rc \"$4\" --wait-s \"$5\" --build-kind none >/dev/null 2>&1 || true; }"]
    copied: set[str] = set()
    pre: list[str] = []
    for e in plan:
        key = f"{e['folder']}--{e['name']}"
        cwd = q(str(run_dir / e["folder"]))
        if e["folder"] not in copied:
            # the set is read only: an entry runs in a writable copy of its repository inside the run folder (env.sh's home() then prefers that copy for the repository's own variable)
            pre.append(f"cp -a {q(str(set_dir / 'src' / e['folder']))} \"$RUN/\"{q(e['folder'])} && chmod -R u+w \"$RUN/\"{q(e['folder'])}")
            copied.add(e["folder"])
        if e.get("refuse"):
            lines.append(f"echo 'REFUSED: {e['refuse'].replace(chr(39), '')}' > \"$RUN/{key}.log\"; printf '%s\\t%s\\t%s\\t%s\\n' {q(e['folder'])} {q(e['name'])} 97 0 >> \"$RUN/summary.tsv\"; FAIL=1")
            continue
        cmd = q(e["run"])
        if e["folder"] == "drishti":
            # the framework drill builds the framework itself and refuses a Maven repository that holds its revision: its own repository, the set's without the framework group
            pre.append("[ -d \"$RUN/m2-fw\" ] || { mkdir -p \"$RUN/m2-fw\" && rsync -a --exclude /com/ash/drishtiplatform/framework/ " + q(str(set_dir / "m2")) + "/ \"$RUN/m2-fw/\" && chmod -R u+w \"$RUN/m2-fw\"; }")
            cmd = q('export DRISHTI_LOCAL_MAVEN_REPO="$RUN/m2-fw" MAVEN_OPTS="-Dmaven.repo.local=$RUN/m2-fw"; ' + e["run"])
        wrap = f"HEAVY_TIMEOUT={q(e['timeout'])} \"$HEAVY\" bash -c {cmd}" if heavy and HEAVY.is_file() and e["heavy"] in ("slot", "quick") else f"timeout --kill-after=60 {q(e['timeout'])} bash -c {cmd}"
        if heavy and HEAVY.is_file() and e["heavy"] == "quick":
            wrap = "HEAVY_QUICK=1 " + wrap
        lines += [f"echo \"== {key} $(date '+%F %T')\"", f"t0=$(date +%s); ( cd {cwd} && {wrap} ) > \"$RUN/{key}.log\" 2>&1; rc=$?; secs=$(( $(date +%s) - t0 ))",
                  f"printf '%s\\t%s\\t%s\\t%s\\n' {q(e['folder'])} {q(e['name'])} \"$rc\" \"$secs\" >> \"$RUN/summary.tsv\"; metric {q(e['folder'])} {q(e['name'])} \"$secs\" \"$rc\" 0; [ \"$rc\" = 0 ] || FAIL=1",
                  f"echo \"== {key} rc=$rc ${{secs}}s\""]
    pre.insert(0, f"[ -d \"$RUN/m2\" ] || {{ cp -a {q(str(set_dir / 'm2'))} \"$RUN/m2\" && chmod -R u+w \"$RUN/m2\"; }}   # a writable Maven repository seeded from the set's (a read-only tail is not enough: module tests need the test-jars)")
    si = next(i for i, l in enumerate(lines) if l.startswith("source "))
    lines[si:si] = pre   # the copies exist before env.sh is sourced (its home() looks for them)
    lines += ["echo \"== batch run end $(date '+%F %T') failed=$FAIL\"", "echo \"$FAIL\" > \"$RUN/DONE\"", "exit $FAIL"]
    return "\n".join(lines) + "\n"


def run_set(index: Path, set_dir: Path, plan: list[dict], logs: Path | None, heavy: bool, foreground: bool, dry_run: bool, python: str | None) -> int:
    logs_root = BATCH_ROOT / "logs"
    run_dir = Path(logs) if logs else Path(os.environ.get("DRISHTI_BATCH_LOGS") or logs_root) / f"{set_dir.name}-{time.strftime('%Y%m%d-%H%M%S')}"
    say(f"{set_dir.name}: {len(plan)} batch entr{'y' if len(plan) == 1 else 'ies'} in {len({e['folder'] for e in plan})} repositor{'y' if len({e['folder'] for e in plan}) == 1 else 'ies'}; logs {run_dir}")
    for e in plan:
        say(f"  {e['folder']:<18} {e['name']:<24} [{e['heavy']}, {e['timeout']}] {e['run']}" + (f"   REFUSED: {e['refuse']}" if e.get("refuse") else ""))
    if dry_run:
        return 0
    run_dir.mkdir(parents=True, exist_ok=False)
    script = run_dir / "run.sh"
    script.write_text(run_script(set_dir, plan, run_dir, heavy, index), encoding="utf-8")
    env = {**os.environ, **({"DRISHTI_PYTHON": python} if python else {})}
    if foreground:
        return subprocess.run(["bash", str(script)], env=env, stdout=(run_dir / "run.log").open("w"), stderr=subprocess.STDOUT).returncode
    p = subprocess.Popen(["bash", str(script)], env=env, stdin=subprocess.DEVNULL, stdout=(run_dir / "run.log").open("w"), stderr=subprocess.STDOUT, start_new_session=True)
    (run_dir / "PID").write_text(str(p.pid) + "\n", encoding="utf-8")
    say(f"started detached (pid {p.pid}, its own session): follow {run_dir}/run.log; done when {run_dir}/DONE exists; table in {run_dir}/summary.tsv")
    return 0
