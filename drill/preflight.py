#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""What a release drill needs before its first leg, one clear line each, and a stop. Reads only: nothing is built, installed, started or stopped.

    preflight.py --release i12 [--root DIR] [--start] [--built]

The environment judged is the one the legs get: DRILL_SITE_ENV, then drill/drill.env, sourced as chain.sh does. --root DIR: judge this folder of checkouts in place of DRILL_ROOT
(drill_ready.py runs on the cut tree before the drill's own clones exist). --start: the machine too as the unit needs it (the owner's stack down, 40 GB available), run right before
the unit by parallel.sh. --built: also what a build leaves (the Risk and platform engine JARs, the Risk jars of Banking's side by side); drill_ready.py asks for it after its build.
Exit 0 only when every line is OK. Values of variables that could be secrets are never printed. Standard library only."""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER_PORTS = (18480, 18791, 18792, 17480)
# the fixed ports of the legs: p1b and ai, cluster, the framework's cluster tests, the stores leg, MinIO of the S3 tests
DRILL_PORTS = (18940, 17940, 18950, 18951, 18952, 17950, 18783, 18784, 18785, *range(18900, 18910), *range(18750, 18760))
CHECKOUTS = ("drishti", "drishti-tools", "drishti-math", "drishti-api", "drishti-rachana", "drishti-lake", "drishti-ai", "drishti-engines", "drishti-risk", "drishti-elements",
             "drishti-rupaka", "drishti-banking", "drishti-genomics", "drishti-modules", "drishti-genui-sample")
IMAGES = ("postgres:17-alpine", "postgres:18-alpine", "aerospike/aerospike-server:8.1.2.5")      # the database stores of leg stores, the Lake's container tests and the framework's
ENGINES_LINK = "drishti-platform-engines"      # the name the framework's tools look for beside their checkout
MIN_DISK_GB, MIN_MEM_GB, START_MEM_GB = 100, 20, 40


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


def in_root(value: str, env: dict, root: Path) -> Path:
    """A path of the legs' environment, read in ROOT when it lies in DRILL_ROOT (the clones may not exist yet)."""
    dr = env.get("DRILL_ROOT", "")
    if dr and (value == dr or value.startswith(dr + "/")):
        p = root / value[len(dr):].lstrip("/")
        if not p.exists() and p.relative_to(root).parts[:1] == ("drishti-engines",):
            p = root / ENGINES_LINK / Path(*p.relative_to(root).parts[1:])
        return p
    return Path(value or "/nonexistent")


def env_rows(env: dict, root: Path) -> list[tuple[str, bool, str]]:
    rows = []
    def home(name: str, proof: str, what: str):
        v = env.get(name, "")
        p = in_root(v, env, root)
        ok = bool(v) and (p / proof).exists()
        rows.append((name, ok, str(p) if ok else f"{'not set' if not v else str(p) + ' has no ' + proof}: {what}"))
    for n in ("DRILL_JAVA_HOME", "DRISHTI_JAVA_HOME", "JAVA_HOME"):
        got, want = java_major(env.get(n, "")), sorted(set(java_wanted(root).values())) or ["25"]
        rows.append((n, [got] == want, f"Java {got or 'none'} at {env.get(n) or '(not set)'}" + ("" if [got] == want else f": the checkouts compile for Java {', '.join(want)}")))
    missing = [r for r in CHECKOUTS if not in_root(f"{env.get('DRILL_ROOT', '')}/{r}", env, root).is_dir()]
    rows.append(("checkouts", not missing, f"{len(CHECKOUTS)} in {root}" if not missing else f"missing in {root}: {', '.join(missing)}"))
    link = root / ENGINES_LINK
    rows.append((f"{ENGINES_LINK} beside drishti", link.is_dir(), str(link) if link.is_dir() else f"{link} is missing: ln -s drishti-engines {link} (the framework's tools look for that name)"))
    home("DRISHTI_API_HOME", "java/pom.xml", "the drishti-api checkout (the API and SDK tests skip without it)")
    home("DRISHTI_RISK_HOME", "java/pom.xml", "the drishti-risk checkout (the official-record tests)")
    home("DRISHTI_RACHANA", "java/pom.xml", "the Rachana checkout (Elements' tests)")
    home("DRISHTI_RACHANA_HOME", "java/pom.xml", "the Rachana checkout (the shadow tests)")
    home("DRISHTI_ELEMENTS", "tools/run_tests.py", "the Elements checkout (Rachana's tests)")
    home("DRISHTI_ENGINES_HOME", "java/pom.xml", "the platform engines")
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


def machine_rows(env: dict, start: bool) -> list[tuple[str, bool, str]]:
    used = listening()
    busy = sorted(used & set(DRILL_PORTS))
    rows = [("drill ports free", not busy, f"{len(DRILL_PORTS)} ports" if not busy else f"in use: {', '.join(map(str, busy))} (stop the owner of each by its exact PID)")]
    own = sorted(used & set(OWNER_PORTS))
    if start:
        rows.append(("owner's stack down", not own, "18480, 18791, 18792 and 17480 are closed" if not own else f"listening: {', '.join(map(str, own))}"))
    disk = Path(env.get("DRILL_BENCH_ROOT") or Path.home())
    free = shutil.disk_usage(disk if disk.is_dir() else Path.home()).free / 2**30
    rows.append(("disk", free >= MIN_DISK_GB, f"{free:.0f} GB free, {MIN_DISK_GB} needed"))
    need, have = START_MEM_GB if start else MIN_MEM_GB, mem_gb()
    rows.append(("memory", have >= need, f"{have:.0f} GB available, {need} needed"))
    r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=60) if shutil.which("docker") else None
    rows.append(("Docker", r is not None and r.returncode == 0, f"Docker {r.stdout.strip()}" if r is not None and r.returncode == 0 else "docker info failed: the stores leg and the containers parts need it"))
    for image in IMAGES:
        r = subprocess.run(["docker", "image", "inspect", image], capture_output=True) if shutil.which("docker") else None
        here = r is not None and r.returncode == 0
        rows.append((f"image {image}", here, "on this machine" if here else f"missing: docker pull {image} before the unit (nothing is downloaded during it)"))
    return rows


def rows(release: str, root: Path | None = None, start: bool = False, built: bool = False, environ: dict | None = None) -> list[tuple[str, bool, str]]:
    env, why = load_env(release, environ)
    if not env:
        return [("drill environment", False, why)]
    root = (root or Path(env["DRILL_ROOT"])).resolve()
    return [("drill environment", True, env["DRILL_SITE_ENV"]), *env_rows(env, root), *(built_rows(env, root) if built else []), *machine_rows(env, start)]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release", required=True)
    p.add_argument("--root", type=Path)
    p.add_argument("--start", action="store_true")
    p.add_argument("--built", action="store_true")
    a = p.parse_args(argv)
    got = rows(a.release, a.root, a.start, a.built)
    for name, ok, detail in got:
        print(f"preflight: {'OK  ' if ok else 'FAIL'} {name}: {detail}")
    bad = sum(1 for r in got if not r[1])
    print(f"preflight: {'STOP: ' + str(bad) + ' line(s) to settle first' if bad else 'all ' + str(len(got)) + ' lines OK'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
