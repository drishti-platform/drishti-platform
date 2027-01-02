#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""What a release drill needs before its first leg, one clear line each, and a stop. Reads only: nothing is built, installed, started or stopped.

    preflight.py --release i12 [--root DIR] [--start] [--built]

The environment judged is the one the legs get: DRILL_SITE_ENV, then drill/drill.env, sourced as chain.sh does. --root DIR: judge this folder of checkouts in place of DRILL_ROOT
(drill_ready.py runs on the cut tree before the drill's own clones exist). --start: the machine too as the unit needs it (the owner's stack down, 40 GB available, no heavy slot held, no ticket queued, no
foreign JVM), run right before the unit by parallel.sh. --built: also what a build leaves (the Risk and platform engine JARs, the Risk jars of Banking's side by side); drill_ready.py asks for it after its build.
Exit 0 only when every line is OK. Values of variables that could be secrets are never printed. Standard library only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pylib  # noqa: E402
import run_id  # noqa: E402

OWNER_PORTS = (18480, 18791, 18792, 17480)
# the fixed ports of the legs: p1b and ai, cluster, the framework's cluster tests, the stores leg, MinIO of the S3 tests
DRILL_PORTS = (18940, 17940, 18950, 18951, 18952, 17950, 18783, 18784, 18785, *range(18900, 18910), *range(18750, 18760))
CHECKOUTS = ("drishti", "drishti-tools", "drishti-math", "drishti-api", "drishti-rachana", "drishti-lake", "drishti-ai", "drishti-engines", "drishti-risk", "drishti-elements",
             "drishti-rupaka", "drishti-banking", "drishti-genomics", "drishti-modules", "drishti-genui-sample", "drishti-events")
# every image that a test or a build of the drill starts from: the stores of leg stores and the Lake's containers, the framework's and the engines' container tests (Testcontainers' own helper
# ryuk included), the base images of the container smoke
IMAGES = ("postgres:17-alpine", "postgres:18-alpine", "postgres:16", "aerospike/aerospike-server:8.1.2.5", "redis:8.2", "mongo:7", "apache/activemq-classic:6.1.7", "apache/kafka:3.9.1",
          "rabbitmq:4.1-alpine", "cassandra:5.0.6", "scylladb/scylla:6.2", "adobe/s3mock@sha256:ab01a6946750f451ca215a47e91030695b260e4003b8a5a6201d25029b8fca92", "testcontainers/ryuk:0.14.0",
          "eclipse-temurin:25-jre", "python:3.13-slim")
ENGINES_LINK = "drishti-platform-engines"      # the name the framework's tools look for beside their checkout
MIN_DISK_GB, MIN_MEM_GB, START_MEM_GB = 100, 20, 40      # the start of a drill: run_id.need_gb


def load_env(release: str, environ: dict | None = None) -> tuple[dict, str]:
    """The environment of the legs: site file, then drill.env, under `set -a`. ({}, reason) when it does not load."""
    e = {**(environ if environ is not None else os.environ), "DRILL_RELEASE": release}
    if not e.get("DRILL_SITE_ENV") or not Path(e["DRILL_SITE_ENV"]).is_file():
        return {}, "DRILL_SITE_ENV names no file (the site's folders, interpreter and application checkouts)"
    r = subprocess.run(["bash", "-c", 'set -a; . "$DRILL_SITE_ENV" >&2 && . "$1" >&2 && env -0', "x", str(HERE / "drill.env")], env=e, capture_output=True)
    if r.returncode:
        return {}, r.stderr.decode(errors="replace").strip().splitlines()[-1][:300] if r.stderr.strip() else f"rc {r.returncode}"
    return dict(x.split("=", 1) for x in r.stdout.decode(errors="replace").split("\0") if "=" in x), ""


def java_major(home: str) -> str:
    try:
        t = subprocess.run([str(Path(home) / "bin" / "java"), "-version"], capture_output=True, text=True, timeout=30).stderr
    except OSError:
        return ""
    m = re.search(r'version "(\d+)', t)
    return m.group(1) if m else ""


def java_wanted(root: Path) -> dict[str, str]:
    """checkout -> the Java release its root pom compiles for (java.version or maven.compiler.release)."""
    out = {}
    for r in CHECKOUTS:
        for f in (root / r / "java" / "pom.xml", root / r / "pom.xml"):
            if f.is_file():
                m = re.search(r"<(?:maven\.compiler\.release|java\.version)>(\d+)<", f.read_text(encoding="utf-8", errors="replace"))
                if m:
                    out[r] = m.group(1)
                break
    return out


def pin(path: Path) -> dict[str, str]:
    return dict(l.split("=", 1) for l in path.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#")) if path.is_file() else {}


def wheel(fw: Path, pinfile: str, stem: str) -> tuple[bool, str]:
    p = pin(fw / "lib" / pinfile)
    if not p.get("version") or not p.get("sha256"):
        return False, f"no version and sha256 in {fw / 'lib' / pinfile}"
    w = fw / "lib" / "wheels" / f"{stem}-{p['version']}-py3-none-any.whl"
    if not w.is_file():
        return False, f"{w} is missing: place the pinned wheel"
    if hashlib.sha256(w.read_bytes()).hexdigest() != p["sha256"].strip():
        return False, f"{w.name} is not the pinned file (sha256 differs from lib/{pinfile})"
    return True, f"{w.name} = lib/{pinfile}"


def listening() -> set[int]:
    r = subprocess.run(["ss", "-ltnH"], capture_output=True, text=True)
    return {int(m) for m in re.findall(r":(\d+)\s+\S+\s*$", "\n".join(" ".join(l.split()[:5]) + " " for l in r.stdout.splitlines()), re.M)} if r.returncode == 0 else set()


def mem_gb() -> float:
    m = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text()) if Path("/proc/meminfo").is_file() else None
    return int(m.group(1)) / 2**20 if m else 0.0


def there(p: Path) -> bool:
    """p exists and may be read (a folder the run's unit hides answers 'permission denied': not there, never an error)."""
    try:
        return p.exists()
    except OSError:
        return False


def in_root(value: str, env: dict, root: Path) -> Path:
    """A path of the legs' environment, read in ROOT when it lies in DRILL_ROOT (the clones may not exist yet)."""
    dr = env.get("DRILL_ROOT", "")
    if dr and (value == dr or value.startswith(dr + "/")):
        p = root / value[len(dr):].lstrip("/")
        if not p.exists() and p.relative_to(root).parts[:1] == ("drishti-engines",):
            p = root / ENGINES_LINK / Path(*p.relative_to(root).parts[1:])
        return p
    return Path(value or "/nonexistent")


POM = "{http://maven.apache.org/POM/4.0.0}"
GROUP = "com.ash.drishtiplatform"


class Pom:
    def __init__(self, path: Path, repo: Path):
        self.path, self.repo, self.root, self.up = path, repo, ET.parse(path).getroot(), None
        self.parent = self.root.find(POM + "parent")

    def text(self, e, name: str) -> str:
        return (e.findtext(POM + name) or "").strip() if e is not None else ""

    def own(self, name: str) -> str:
        return self.text(self.root, name) or self.text(self.parent, name)

    def props(self) -> dict[str, str]:
        out = dict(self.up.props()) if self.up else {}
        e = self.root.find(POM + "properties")
        out.update({c.tag.replace(POM, ""): (c.text or "").strip() for c in (e if e is not None else ()) if isinstance(c.tag, str)})
        out["project.version"] = self.own("version")
        for d in (self.path.parent, *self.path.parent.parents):       # -Drevision and its like, from the nearest .mvn/maven.config of the checkout
            c = d / ".mvn" / "maven.config"
            if c.is_file() or d == self.repo:
                out.update(re.findall(r"-D([\w.\-]+)=(\S+)", c.read_text(encoding="utf-8")) if c.is_file() else ())
                break
        return out


def fill(s: str, props: dict[str, str]) -> str:
    for _ in range(10):
        n = re.sub(r"\$\{([^}]+)\}", lambda m: props.get(m.group(1), m.group(0)), s)
        if n == s:
            break
        s = n
    return s


def our_poms(root: Path) -> list[Pom]:
    """Every pom a build of the checkouts reaches: the root poms (<checkout>/pom.xml, java/pom.xml, python/pom.xml) and, from them, every <module>, in a profile too."""
    out: dict[Path, Pom] = {}
    todo = [(root / r / f, root / r) for r in CHECKOUTS for f in ("pom.xml", "java/pom.xml", "python/pom.xml")]
    while todo:
        f, repo = todo.pop()
        if f.is_dir():
            f = f / "pom.xml"
        if f in out or not f.is_file():
            continue
        out[f] = p = Pom(f, repo)
        todo += [(Path(os.path.normpath(f.parent / (m.text or "").strip())), repo) for m in p.root.iter(POM + "module")]
    by_name: dict[tuple[str, str], Pom] = {}
    for p in out.values():
        by_name.setdefault((p.own("groupId"), p.text(p.root, "artifactId")), p)
    for p in out.values():
        if p.parent is not None:
            p.up = by_name.get((p.text(p.parent, "groupId"), p.text(p.parent, "artifactId")))
            p.up = None if p.up is p else p.up
    return list(out.values())


def version_rows(root: Path, m2: Path | None) -> list[tuple[str, bool, str]]:
    """Every version of our own artefacts that a pom names is the one a checkout makes: an older one would be missing in the drill's Maven repository (or hide the new one). With
    M2 the parents outside their own checkout must be found: in M2, or made by a checkout of the drill."""
    try:
        poms = our_poms(root)
    except ET.ParseError as e:
        return [("our versions in the poms", False, f"a pom does not parse: {e}")]
    made: dict[tuple[str, str], set[str]] = {}
    for p in poms:
        made.setdefault((p.own("groupId"), p.text(p.root, "artifactId")), set()).add(fill(p.own("version"), p.props()))
    old, gone, parents = set(), set(), set()
    for p in poms:
        props, at = p.props(), p.path.relative_to(root)
        for tag in ("parent", "dependency", "plugin", "artifactItem", "extension"):
            for e in p.root.iter(POM + tag):
                g, a, v = (fill(p.text(e, n), props) for n in ("groupId", "artifactId", "version"))
                if not g.startswith(GROUP) or not v or v.startswith("unset-"):        # the SDK's parent pom: a value the module's build must give
                    continue
                if v not in made.get((g, a), ()):
                    old.add(f"{at}: {a} {v}" + (f" (the checkout makes {', '.join(sorted(made[(g, a)]))})" if (g, a) in made else " (no checkout makes it)"))
                rel = e.find(POM + "relativePath")
                if tag == "parent" and rel is not None and not (rel.text or "").strip():
                    parents.add(f"{a} {v}")
                    if m2 is not None and v not in made.get((g, a), ()) and not (m2 / g.replace(".", "/") / a / v / f"{a}-{v}.pom").is_file():
                        gone.add(f"{a} {v} for {at}")
    rows = [("our versions in the poms", not old, f"{len(poms)} poms name only what the checkouts make" if not old else "; ".join(sorted(old)))]
    if m2 is not None:
        rows.append(("parent poms from outside their checkout", not gone, (", ".join(sorted(parents)) or "none") + ": made by a checkout or in the drill m2" if not gone else "missing: " + "; ".join(sorted(gone))))
    return rows


def pom_version(pom: Path) -> str:
    return Pom(pom, pom.parents[1]).own("version") if pom.is_file() else ""


def m2_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    """What leg libs finds in the drill's Maven repository: Tools and Rachana of this very cut (wave0.py builds them)."""
    ours = Path(env.get("DRISHTI_LOCAL_MAVEN_REPO") or "/nonexistent") / GROUP.replace(".", "/")
    rows = []
    for repo, group, parts in (("drishti-tools", "tools", (("tools-bom", "pom"),)), ("drishti-rachana", "rachana", (("rachana-api", "jar"), ("rachana-parent", "pom")))):
        v = pom_version(root / repo / "java" / "pom.xml")
        gone = [f for f in (ours / group / a / v / f"{a}-{v}.{ext}" for a, ext in parts) if not v or not f.is_file()]
        rows.append((f"{parts[0][0]} {v} in the drill m2", not gone, str(ours / group) if not gone else f"missing: {', '.join(map(str, gone))} (drill/wave0.py builds {repo} from the drill's clone)"))
    dist = root / "drishti-rachana" / "js" / "packages" / "rachana" / "dist"
    rows.append(("Rachana's JavaScript (dist)", dist.is_dir() and any(dist.glob("*.js")), str(dist) if dist.is_dir() and any(dist.glob("*.js")) else f"{dist} holds no .js (Rachana's build makes it)"))
    return rows + version_rows(root, Path(env.get("DRISHTI_LOCAL_MAVEN_REPO") or "/nonexistent"))


PINNED = (("lake-wheel.pin", "drishti_lake"), ("api-wheel.pin", "drishti_client"))


def pylib_folder(env: dict, root: Path) -> Path | None:
    """The extracted copy of ROOT's pinned wheels under DRILL_PYLIB (drill/pylib.py; drill.env makes it), None without DRILL_PYLIB or before it is made."""
    if not env.get("DRILL_PYLIB"):
        return None
    try:
        at = Path(env["DRILL_PYLIB"]) / pylib.key(root / "drishti")
    except ValueError:
        return None
    return at if pylib.check(root / "drishti", at)[0] else None


def legs_path(env: dict, root: Path) -> list[str]:
    """The PYTHONPATH of the legs. Before the drill's clones exist (ROOT is not DRILL_ROOT): ROOT's extracted copy, else ROOT's wheels, placed as drill.env places the clones'."""
    path = [x for x in env.get("PYTHONPATH", "").split(os.pathsep) if x]
    if env.get("DRILL_ROOT") and root != Path(env["DRILL_ROOT"]).resolve():
        own = pylib_folder(env, root)
        path = ([str(own)] if own else [str(root / "drishti" / "lib" / "wheels" / f"{s}-{pin(root / 'drishti' / 'lib' / f).get('version', '')}-py3-none-any.whl")
                                        for f, s in PINNED]) + path
    return path


def python_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    """Bare `python3`, which the legs call, is the test interpreter; and both our packages come from the pinned wheels (or their extracted copy, DRILL_PYLIB), whatever that
    interpreter has installed."""
    py, e = env.get("DRISHTI_PYTHON", ""), {**env, "PYTHONDONTWRITEBYTECODE": "1"}
    e["PYTHONPATH"] = os.pathsep.join(legs_path(env, root))
    own = pylib_folder(env, root)

    def ask(exe: str, code: str) -> list[str]:
        try:
            r = subprocess.run([exe, "-c", code], env=e, capture_output=True, text=True, cwd=HERE, timeout=120)
        except OSError as x:
            return ["", str(x)]
        return r.stdout.strip().splitlines() if r.returncode == 0 else ["", (r.stderr.strip().splitlines() or ["rc " + str(r.returncode)])[-1][:200]]
    who = "import sys, pytest, pyarrow; print(sys.prefix); print(sys.version.split()[0])"
    bare = shutil.which("python3", path=env.get("PATH", "")) or ""
    a, b = ask(py, who) if py else ["", "not set"], ask(bare, who) if bare else ["", "no python3 on PATH"]
    same = bool(a[0]) and a == b
    rows = [("python3 on the legs' PATH imports pytest and pyarrow", same, f"{bare} is DRISHTI_PYTHON, Python {b[-1]}" if same else
             f"{bare or 'python3'}: {b[-1]}; DRISHTI_PYTHON: {a[-1]}: put a python3 that starts DRISHTI_PYTHON first on PATH in the site file")]
    for (pinfile, stem), module in zip(PINNED, ("drishti_lake", "drishti_sdk")):
        v = pin(root / "drishti" / "lib" / pinfile).get("version", "")
        want = root / "drishti" / "lib" / "wheels" / f"{stem}-{v}-py3-none-any.whl"
        got = ask(py, f"import {module}, importlib.metadata as m; print({module}.__file__); print(m.version('{stem}'))") if py else ["", "DRISHTI_PYTHON is not set"]
        ok = bool(got[0]) and (Path(got[0]).is_relative_to(want) or bool(own) and Path(got[0]).is_relative_to(own)) and got[1] == v
        rows.append((f"import {module}", ok, f"{got[1]} from {got[0]}" if got[0] else f"does not import: {got[1]}") if ok or not got[0] else
                    (f"import {module}", False, f"{got[1]} from {got[0]}, not from the pinned wheel {want}" + ("" if not env.get("DRILL_PYLIB") else f" nor its extracted copy in {env['DRILL_PYLIB']}")))
    return rows


INSTALLED = """
import sys, json, hashlib, importlib.metadata as m
out = {}
for n in sys.argv[1:]:
    try: d = m.distribution(n)
    except m.PackageNotFoundError: out[n] = None; continue
    out[n] = [d.version, str(d.locate_file("")), {str(f): hashlib.sha256(f.locate().read_bytes()).hexdigest() for f in d.files or () if f.locate().is_file() and ".dist-info/" not in str(f)}]
print(json.dumps(out))
"""


def installed_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    """The copies the tests find through importlib.metadata: the pinned version, and file by file the content of the pinned wheel, which is itself the file the pin's sha256 names
    (an installed copy has no hash of its own). With DRILL_PYLIB the legs' PYTHONPATH is used, so the extracted *.dist-info is found before anything the interpreter has
    installed (which is never installed into); without it, the interpreter's own copies, for the processes that get no PYTHONPATH."""
    fw, rows = root / "drishti", []
    names = [s for _, s in PINNED]
    e = {k: v for k, v in env.items() if k != "PYTHONPATH"}
    if env.get("DRILL_PYLIB"):
        e["PYTHONPATH"] = os.pathsep.join(legs_path(env, root))
    try:
        r = subprocess.run([env.get("DRISHTI_PYTHON") or "/nonexistent", "-B", "-c", INSTALLED, *names], env=e, cwd=HERE, capture_output=True, text=True, timeout=120)
        found = json.loads(r.stdout)
    except (OSError, ValueError) as e:
        return [("installed wheels", False, f"not judged: {str(e)[:200]}")]
    for pinfile, stem in PINNED:
        name, want = f"installed {stem}", pin(fw / "lib" / pinfile).get("version", "")
        ok, why = wheel(fw, pinfile, stem)
        if not found[stem]:
            rows.append((name, False, f"not found by {env.get('DRISHTI_PYTHON')}{' with the legs PYTHONPATH' if env.get('DRILL_PYLIB') else ''}; lib/{pinfile} pins {want}"))
            continue
        version, at, files = found[stem]
        if not ok or version != want:
            rows.append((name, False, why if not ok else f"{version} at {at}; lib/{pinfile} pins {want}"))
            continue
        with zipfile.ZipFile(fw / "lib" / "wheels" / f"{stem}-{want}-py3-none-any.whl") as z:
            other = [n for n in z.namelist() if not n.endswith("/") and ".dist-info/" not in n and files.get(n) != hashlib.sha256(z.read(n)).hexdigest()]
        rows.append((name, not other, f"{version} at {at}, every file as in the pinned wheel" if not other else f"{version} at {at}: {len(other)} file(s) differ from the pinned wheel: {', '.join(other[:4])}"))
    return rows


CONSOLE = """
import sys, importlib.util as u; sys.path.insert(0, "tools"); import sdkwheel, drishti_sdk, importlib.metadata as m
s = u.find_spec("drishti_lake"); print(drishti_sdk.__file__); print(s.origin if s else ""); print(m.version("drishti-lake") if s else "none")
"""


def console_row(env: dict, root: Path) -> tuple[str, bool, str]:
    """What a console process of the tests gets: it starts with a PYTHONPATH of its own (wb_live.py), so the wheels that drill.env puts there do not reach it. drishti_sdk must
    be the pinned wheel, or a folder (installed, or DRISHTI_API_HOME's, which the API tests need) that holds every file of the wheel byte for byte. drishti_lake is only
    looked for by the console's start, not imported: its version is printed, and judged when console code imports it."""
    name, fw = "our packages in a console process", root / "drishti"
    e = {k: v for k, v in env.items() if k != "PYTHONPATH"} | {"PYTHONDONTWRITEBYTECODE": "1"}
    api = in_root(env.get("DRISHTI_API_HOME", ""), env, root) / "python"
    if env.get("DRISHTI_API_HOME"):
        e["DRISHTI_API_HOME"] = str(api.parent)
    try:
        r = subprocess.run([env.get("DRISHTI_PYTHON") or "/nonexistent", "-c", CONSOLE], cwd=fw, env=e, capture_output=True, text=True, timeout=120)
    except OSError as x:
        return name, False, f"not judged: {x}"
    if r.returncode:
        return name, False, f"it does not start: {(r.stderr.strip().splitlines() or ['no message'])[-1][:200]}"
    sdk, lake, lake_version = (r.stdout.splitlines() + ["", "", ""])[:3]
    bad, v = [], {f: pin(fw / "lib" / f).get("version", "") for f, _ in PINNED}
    wheel_file = fw / "lib" / "wheels" / f"drishti_client-{v['api-wheel.pin']}-py3-none-any.whl"
    if not wheel_file.is_file():
        return name, False, f"{wheel_file} is missing: place the pinned wheel (lib/api-wheel.pin pins {v['api-wheel.pin'] or 'no version'}); drishti_sdk now comes from {sdk or 'nowhere'}"
    how = "the pinned wheel"
    if not Path(sdk).is_relative_to(wheel_file):
        how = f"the files of the pinned wheel {v['api-wheel.pin']}, byte for byte"
        at = Path(sdk).parent.parent                                # the folder it is imported from: installed in the interpreter, or DRISHTI_API_HOME's
        with zipfile.ZipFile(wheel_file) as z:
            other = [n for n in z.namelist() if ".dist-info/" not in n and not ((at / n).is_file() and (at / n).read_bytes() == z.read(n))]
        if other:
            bad.append(f"drishti_sdk is neither the pinned wheel nor equal to it ({', '.join(other[:4])})")
    used = [str(f.relative_to(fw)) for f in sorted((fw / "drishti-console").rglob("*.py")) if "tests" not in f.parts and re.search(r"^\s*(?:import|from)\s+drishti_lake\b", f.read_text(encoding="utf-8", errors="replace"), re.M)]
    if used and lake_version != v["lake-wheel.pin"]:
        bad.append(f"{used[0]} imports drishti_lake, pinned {v['lake-wheel.pin']}")
    return name, not bad, f"drishti_sdk from {sdk} ({how}); drishti_lake {lake_version} at {lake or 'nowhere'} ({'imported by ' + used[0] if used else 'no console file imports it'})" + "".join(f"; {b}" for b in bad)


def env_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    rows = []
    def home(name: str, proof: str, what: str):
        v = env.get(name, "")
        p = in_root(v, env, root)
        ok = bool(v) and there(p / proof)
        rows.append((name, ok, str(p) if ok else f"{'not set' if not v else str(p) + ' has no ' + proof}: {what}"))
    for n in ("DRILL_JAVA_HOME", "DRISHTI_JAVA_HOME", "JAVA_HOME"):
        got, want = java_major(env.get(n, "")), sorted(set(java_wanted(root).values())) or ["25"]
        rows.append((n, [got] == want, f"Java {got or 'none'} at {env.get(n) or '(not set)'}" + ("" if [got] == want else f": the checkouts compile for Java {', '.join(want)}")))
    missing = [r for r in CHECKOUTS if not in_root(f"{env.get('DRILL_ROOT', '')}/{r}", env, root).is_dir()]
    rows.append(("checkouts", not missing, f"{len(CHECKOUTS)} in {root}" if not missing else f"missing in {root}: {', '.join(missing)}"))
    link = root / ENGINES_LINK
    rows.append((f"{ENGINES_LINK} beside drishti", link.is_dir(), str(link) if link.is_dir() else f"{link} is missing: ln -s drishti-engines {link} (the framework's tools look for that name)"))
    # the owner's running installation (DRILL_OWNER_DIR, "none" where there is none): no leg reads it (parallel.sh also wants it closed)
    owner = env.get("DRILL_OWNER_DIR", "").rstrip("/")
    named = sorted(k for k, v in env.items() if owner and owner != "none" and k != "DRILL_OWNER_DIR" and owner + "/" in v)
    said = "DRILL_OWNER_DIR is not set: gate0.py --write-site --owner-dir FOLDER (or none)" if not owner else "there is no installation on this machine" if owner == "none" \
        else f"{', '.join(named)}: a path below {owner}; the drill reads its own clones only" if named else f"no setting names a path below {owner}"
    rows.append(("the owner's folder", bool(owner) and not named, said))
    home("DRISHTI_API_HOME", "java/pom.xml", "the drishti-api checkout (the API and SDK tests skip without it)")
    home("DRISHTI_RISK_HOME", "java/pom.xml", "the drishti-risk checkout (the official-record tests)")
    home("DRISHTI_RACHANA", "java/pom.xml", "the Rachana checkout (Elements' tests)")
    home("DRISHTI_RACHANA_HOME", "java/pom.xml", "the Rachana checkout (the shadow tests)")
    home("DRISHTI_ELEMENTS", "tools/run_tests.py", "the Elements checkout (Rachana's tests)")
    home("DRISHTI_ENGINES_HOME", "java/pom.xml", "the platform engines")
    home("DRISHTI_MODULES_HOME", "modules/sa_ccr_py/module.yaml", "the drishti-modules checkout (the nightly sample part packs the SA-CCR sample from it, a release packs none; drill/site.example.env)")
    rec = in_root(env.get("DRISHTI_RISK_RECORDED", ""), env, root)
    if not rec.is_file():                        # drill.env finds it in DRILL_ROOT; before the clones exist the same search runs in ROOT
        rec = next(iter(sorted((root / "drishti-risk" / "tck" / "recorded").glob("*/recorder-2026-09-30.yaml"))), rec)
    rows.append(("DRISHTI_RISK_RECORDED", rec.is_file(), str(rec) if rec.is_file() else "no CCR recorder file under drishti-risk/tck/recorded (ExposureSideBySideTest)"))
    mb = Path(env.get("DRISHTI_MINIO_BIN") or "/nonexistent")
    rows.append(("DRISHTI_MINIO_BIN", mb.is_file() and os.access(mb, os.X_OK), str(mb) if os.access(mb, os.X_OK) else f"{mb} is no executable file: the S3 tests would skip"))
    fw = root / "drishti"
    # the framework's drill removes every DRISHTI_* its testenv does not keep: a name it drops never reaches the tests, however it is set here
    r = subprocess.run([sys.executable, "-B", "-c", "import sys; sys.path.insert(0, 'tools'); import testenv; print(*[n for n in sys.argv[1:] if not testenv.is_harness(n)])",
                        "DRISHTI_MINIO_BIN", "DRISHTI_API_HOME", "DRISHTI_JAVA_HOME", "DRISHTI_RACHANA_HOME", "DRISHTI_RISK_HOME", "DRISHTI_ENGINES_HOME"], cwd=fw if fw.is_dir() else None, capture_output=True, text=True)
    lost = r.stdout.strip()
    rows.append(("names the framework's drill keeps", r.returncode == 0 and not lost, "all kept" if r.returncode == 0 and not lost else
                 f"drishti/tools/testenv.py drops {lost} (add to HARNESS_KEEP): the tests that read it skip in the framework leg" if lost else "drishti/tools/testenv.py could not be read"))
    rows.append(("DRISHTI_HOME", (fw / "bin").is_dir() or (fw / "tools" / "drishti.py").is_file(), f"{fw} (side.sh sets it for the planner test; each leg names its own home)" if (fw / "tools" / "drishti.py").is_file() else f"{fw} is no framework checkout"))
    rows.append(("drishti_client wheel", *wheel(fw, "api-wheel.pin", "drishti_client")))
    rows.append(("drishti_lake wheel", *wheel(fw, "lake-wheel.pin", "drishti_lake")))
    dj = root / "drishti-banking" / "tools" / "drill.py"
    ok = dj.is_file() and "-Ddrishti.risk.jars=" in dj.read_text(encoding="utf-8")
    rows.append(("-Ddrishti.risk.jars", ok, "passed by drishti-banking/tools/drill.py (its side by side tests)" if ok else f"{dj} passes no -Ddrishti.risk.jars: Banking's integration tests fail for that alone"))
    py = env.get("DRISHTI_PYTHON", "")
    r = subprocess.run([py, "-c", "import fastapi, playwright, pytest, xdist, yaml"], capture_output=True, text=True) if py and Path(py).is_file() else None
    rows.append(("DRISHTI_PYTHON", bool(r) and r.returncode == 0, py if r and r.returncode == 0 else f"{py or '(not set)'}: no interpreter with fastapi, playwright, pytest, xdist and yaml"))
    return rows


def built_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    rows = []
    eng = in_root(f"{env.get('DRILL_ROOT', '')}/drishti-engines", env, root)
    for what, base, globs in (("Risk engine JARs", root / "drishti-risk" / "java", ("risk-engine-market/target/drishti-risk-market-*.jar", "risk-engine-ccr/target/drishti-risk-ccr-*.jar")),
                              ("platform engine JARs", root / "drishti" / "lib" / "engines", ("engine-capacity-*.jar", "engine-indicators-*.jar", "engines-python-*.jar")),
                              ("Genomics engine build", eng / "java" / "engine-genomics-workbench", ("target",))):
        gone = [g for g in globs if not list(base.glob(g))]
        rows.append((what, not gone, str(base) if not gone else f"not built in {base}: {', '.join(gone)}"))
    return rows


# the owner's IDEs, which are no lane work. Not the framework's own pattern: its "idea" also names every JVM started from a folder called IdeaProjects
IDES = r"jetbrains|pycharm|intellij|/idea-|/\.claude/"
QUIET = """
import re, sys, json; sys.path.insert(0, "tools/drillkit")
import drill_monitor as m, drill_preflight as d
from pathlib import Path
d.IGNORED_JVMS = re.compile(sys.argv[2], re.I)
pid = int(sys.argv[1]); procs = m.processes_full(); mine = d.own_tree(procs, pid) | d.unit_pids(pid); tickets = []
for t in sorted((Path(d.HEAVY_LOCKS).expanduser().parent / "queue").glob("*-*-*")):
    p = int(t.name.rsplit("-", 1)[-1])
    if p in procs and p not in mine: tickets.append(f"pid {p}: {procs[p][1][:120]}")
print(json.dumps([d.heavy_busy(own=mine), tickets, [f"pid {p}: {a[:200]}" for p, a in d.foreign_jvms(procs, set(m.owner_stack(d.OWNER_PORTS)[0]), mine)]]))
"""


def quiet_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    """What would make the framework leg refuse hours later, judged by its own pre-flight's functions (tools/drillkit/drill_preflight.py of the drill's checkout)."""
    names = ("no heavy slot held", "no ticket queued", "no foreign JVM")
    try:
        r = subprocess.run([sys.executable, "-B", "-c", QUIET, str(os.getpid()), IDES], cwd=root / "drishti", env=env, capture_output=True, text=True, timeout=120)
        found = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired) as e:
        r, found = None, None
        why = str(e)[:200]
    if found is None:
        return [(", ".join(names), False, "not judged: " + (why if r is None else (r.stderr.strip().splitlines() or ["no answer"])[-1][:200]))]
    fix = ("wait for the job to end", "wait for it, or ask its owner", "the owner of each stops it by its exact PID, or DRILL_ALLOW_JVM_RE in the site file names it")
    return [(n, not f, "none" if not f else f"{len(f)}: {'; '.join(f[:8])} ({x})") for n, f, x in zip(names, found, fix)]


OWN = ("DRILL_ROOT", "DRILL_STATE", "DRILL_FW_HOME_APP1", "DRILL_FW_HOME_APP2", "DRILL_FW_HOME_PROOF", "DRILL_FW_HOME_RUPAKA")      # the folders only the drill writes
SHARED = ("DRISHTI_LAKE_CACHE", "DRILL_APP1_LAKE_CACHE", "DRISHTI_ENGINE_KEPT_DIR", "DRISHTI_HOT_DIR", "DRISHTI_CACHE_ROOT")


def kept_row(env: dict, run: Path | None = None) -> tuple[str, bool, str]:
    """No engine image and no hot file in any folder a server of the drill reads, the shared demo lakes included: every one a leg finds later was made by the drill's own jar.
    ``run``: the log folder of the run that goes on: the files its own servers wrote in the drill's own folders are its own. Only named, never deleted: the folder may be
    another run's evidence."""
    folders = sorted({env[n] for n in OWN + SHARED if env.get(n) and Path(env[n]).is_dir()})
    files = run_id.kept(folders)
    other = run_id.foreign(files, [env[n] for n in OWN if env.get(n)], run)
    found = sorted({str(f.parent) for f in other})
    mine = f"; {len(files) - len(other)} file(s) of this run's own first part" if len(files) > len(other) else ""
    return ("engine images and hot files", not found, f"none in {len(folders)} folders{mine}" if not found else
            f"{len(found)} folder(s) hold some of an earlier run: {'; '.join(found[:4])}{' ...' if len(found) > 4 else ''} (the one who made them moves them away; the drill starts without){mine}")


def machine_rows(env: dict, start: bool, run: Path | None = None) -> list[tuple[str, bool, str]]:
    used = listening()
    busy = sorted(used & set(DRILL_PORTS))
    rows = [("drill ports free", not busy, f"{len(DRILL_PORTS)} ports" if not busy else f"in use: {', '.join(map(str, busy))} (stop the owner of each by its exact PID)")]
    own = sorted(used & set(OWNER_PORTS))
    if start:
        rows.append(("owner's stack down", not own, "18480, 18791, 18792 and 17480 are closed" if not own else f"listening: {', '.join(map(str, own))}"))
        rows.append(kept_row(env, run))
    disk = Path(env.get("DRILL_BENCH_ROOT") or Path.home())
    free = shutil.disk_usage(disk if disk.is_dir() else Path.home()).free / 2**30
    left = run_id.todo(run) if run else list(run_id.LEGS)
    room = run_id.need_gb([*left, *env.get("DRILL_SIDE_LEGS", "").split()]) if start else MIN_DISK_GB      # the side legs run beside them
    rows.append(("disk", free >= room, f"{free:.0f} GB free, {room} needed" + (f" for {' '.join(left) or 'no leg'}" if run else "")))
    need, have = START_MEM_GB if start else MIN_MEM_GB, mem_gb()
    rows.append(("memory", have >= need, f"{have:.0f} GB available, {need} needed"))
    r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=60) if shutil.which("docker") else None
    rows.append(("Docker", r is not None and r.returncode == 0, f"Docker {r.stdout.strip()}" if r is not None and r.returncode == 0 else "docker info failed: the stores leg and the containers parts need it"))
    for image in IMAGES:
        r = subprocess.run(["docker", "image", "inspect", image], capture_output=True) if shutil.which("docker") else None
        here = r is not None and r.returncode == 0
        rows.append((f"image {image}", here, "on this machine" if here else f"missing: docker pull {image} before the unit (nothing is downloaded during it)"))
    return rows


def judged(name: str, fn, *args) -> list[tuple[str, bool, str]]:
    """The rows of one check; a check that breaks (a missing file, an unreadable answer) is one FAIL row naming the error, and the other checks still run."""
    try:
        got = fn(*args)
    except Exception as e:                                       # noqa: BLE001 - every error becomes a row: the preflight never ends in a traceback
        return [(name, False, f"not judged: {type(e).__name__}: {str(e)[:200]}")]
    return [got] if isinstance(got, tuple) else list(got)


def rows(release: str, root: Path | None = None, start: bool = False, built: bool = False, environ: dict | None = None, run: Path | None = None) -> list[tuple[str, bool, str]]:
    env, why = load_env(release, environ)
    if not env:
        return [("drill environment", False, why)]
    root = (root or Path(env["DRILL_ROOT"])).resolve()
    own = root == Path(env["DRILL_ROOT"]).resolve()            # the drill's own clones: their Maven repository is judged too
    checks = [("environment", env_rows, env, root), ("python", python_rows, env, root), ("our packages in a console process", console_row, env, root),
              ("installed wheels", installed_rows, env, root), *([("drill m2", m2_rows, env, root)] if own else [("versions", version_rows, root, None)]),
              *([("built", built_rows, env, root)] if built else []), ("machine", machine_rows, env, start, run), *([("quiet machine", quiet_rows, env, root)] if start else [])]
    out = [("drill environment", True, env["DRILL_SITE_ENV"])]
    for name, fn, *args in checks:
        out += judged(name, fn, *args)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", required=True)
    p.add_argument("--root", type=Path)
    p.add_argument("--start", action="store_true")
    p.add_argument("--built", action="store_true")
    p.add_argument("--run", type=Path, help="the log folder of the run that goes on (parallel.sh --resume)")
    a = p.parse_args(argv)
    got = rows(a.release, a.root, a.start, a.built, run=a.run)
    for name, ok, detail in got:
        print(f"preflight: {'OK  ' if ok else 'FAIL'} {name}: {detail}")
    bad = sum(1 for r in got if not r[1])
    print(f"preflight: {'STOP: ' + str(bad) + ' line(s) to settle first' if bad else 'all ' + str(len(got)) + ' lines OK'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
