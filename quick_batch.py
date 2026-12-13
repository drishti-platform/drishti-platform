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
EXTRA = ("drishti-platform", "drishti-banking", "drishti-rupaka", "drishti-genomics")
#: env.sh variable -> repository folder (a lane that has its own worktree of the repository uses that)
HOMES = {"DRISHTI_FRAMEWORK": "drishti", "DRISHTI_TOOLS_HOME": "drishti-tools", "DRISHTI_AI_HOME": "drishti-ai", "DRISHTI_API_HOME": "drishti-api",
         "DRISHTI_RUPAKA_HOME": "drishti-rupaka", "DRISHTI_RISK_HOME": "drishti-risk", "DRISHTI_ENGINES_HOME": "drishti-platform-engines",
         "DRISHTI_BANKING_HOME": "drishti-banking", "DRISHTI_ELEMENTS_HOME": "drishti-elements", "DRISHTI_RACHANA_HOME": "drishti-rachana",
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


def resolve_ref(clone: Path, refs: list[str]) -> str | None:
    for ref in refs:
        r = subprocess.run(["git", "-C", str(clone), "rev-parse", "--verify", "-q", ref + "^{commit}"], capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
    return None


def clone_set(parent: Path, dest: Path, folders: list[str], refs: list[str]) -> dict[str, str]:
    """Detached clones at the sha the first resolvable ref names; a repository with no clone under ``parent`` is left out and said."""
    shas: dict[str, str] = {}
    for name in folders:
        src = parent / name
        if not (src / ".git").exists():
            say(f"note: no clone of {name} under {parent}: not in this set")
            continue
        sha = resolve_ref(src, refs)
        if sha is None:
            raise SystemExit(f"quick: {src} has none of {', '.join(refs)}")
        subprocess.run(["git", "clone", "-q", "--local", "--no-checkout", str(src), str(dest / name)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(dest / name), "checkout", "-q", "--detach", sha], check=True, capture_output=True)
        shas[name] = sha
    return shas


def build_steps(index: Path, set_dir: Path) -> list[dict]:
    """The chain build and what must be made against it: data, so a leg and a test read the same list (UNVERIFIED end to end: first run is B01)."""
    src, m2 = set_dir / "src", set_dir / "m2"
    env = {"MAVEN_OPTS": f"-Dmaven.repo.local={m2}", "DRISHTI_LOCAL_MAVEN_REPO": str(m2), "DRISHTI_FRAMEWORK": str(src / "drishti")}
    steps = [{"step": "chain", "cwd": str(src), "env": env, "kind": "chain",
              "run": f"python3 {shlex.quote(str(index / 'build_all.py'))} --develop --parent {shlex.quote(str(src))} --skip-tests"},
             {"step": "sdk", "cwd": str(src / "drishti"), "env": env, "kind": "incremental", "run": "python3 tools/drishti.py build sdk --framework"}]
    for app in ("drishti-rupaka", "drishti-banking"):
        if (src / app).is_dir():
            steps.append({"step": f"pack-{app}", "cwd": str(src / app), "env": env, "kind": "incremental", "run": "python3 tools/app.py pack"})
    return steps


def run_steps(steps: list[dict], heavy: bool, python: str | None) -> list[dict]:
    done = []
    for s in steps:
        line = s["run"].replace("python3 ", (shlex.quote(python) + " ") if python else "python3 ", 1) if s["run"].startswith("python3 ") else s["run"]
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
    lake = {"hash": None, "wheel_ref": None, "wheel_sha256": None}
    pin = fw / "lib" / "lake-wheel.pin"
    if pin.is_file():
        kv = dict(re.findall(r"^(\w+)=(\S+)", pin.read_text(encoding="utf-8"), re.M))
        lake["wheel_ref"], lake["wheel_sha256"] = kv.get("ref"), kv.get("sha256")
    lc = fw / "tools" / "drillkit" / "lake_cache.py"
    if lc.is_file():
        r = subprocess.run([python or sys.executable, str(lc), "hash"], cwd=fw, capture_output=True, text=True, timeout=120)
        lake["hash"] = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else None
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
    began = time.time()
    shas = clone_set(parent, set_dir / "src", folders, refs)
    say(f"{name}: {len(shas)} clone(s) at {', '.join(sorted({s[:8] for s in shas.values()}))}")
    build: list[dict] = []
    if not skip_build:
        build = run_steps(build_steps(index, set_dir), heavy, python)
        if any(b["rc"] for b in build):
            say(f"FAILED: the build of {name} failed at step {build[-1]['step']}; {set_dir} is kept for the log, not published")
            return 1
    doc = collect(set_dir, name, refs[0], shas, build, python)
    (set_dir / "BATCH.json").write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    (set_dir / "env.sh").write_text(env_sh(doc, shlex.quote(python or sys.executable)), encoding="utf-8")
    freeze(set_dir)
    gone = publish(root, set_dir)
    say(f"{name} published as {root / 'current'} in {time.time() - began:.0f}s" + (f"; removed {', '.join(gone)}" if gone else ""))
    return 0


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
