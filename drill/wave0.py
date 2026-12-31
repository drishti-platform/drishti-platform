#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Wave 0 of the drill: everything the legs start from, made from the cut's commits. Run before drill/parallel.sh.

    DRILL_SITE_ENV=FILE python3 drill/wave0.py --release i12 --shas FILE --from DIR --m2-seed DIR [--wheels DIR] [--jar FILE] [--gate-later] [--dry-run] [--compile-libs]

1. Clones   DRILL_ROOT/<folder>, one per line of --shas (folder repository branch commit [version], the file release-i12.sh reads), detached at the commit,
            made from the checkouts in --from (no network); origin is the checkout's own remote. The platform engines go to drishti-engines,
            with the link drishti-platform-engines beside it.
2. Seed     the drill's empty Maven repository gets --m2-seed without com/ash/drishtiplatform: third-party files only, so every jar of ours is built by the drill.
3. Wheels   both pinned wheels go to drishti/lib/wheels from --wheels (default: lib/wheels of --from's drishti); a wheel that is not the pinned file stops it.
4. Build    Drishti Tools, then Rachana, from the drill's clones into that repository: offline, no tests (their own gates ran them); every library reads both, and Rachana's
            build makes js/packages/rachana/dist. Logs in DRILL_LOG_DIR/wave0.
5. Check    drill/preflight.py on the result.
6. Static   drill/static_gate.py: every generated file current, every static rule green, on these clones, with --jar (default: the server jar the checkout in --from
            has built, whose file .build.json beside the jar must name the commit, a clean tree and this jar: wave 0 stops before anything is made when it does not).
            Red here = do not start the drill. Logs in DRILL_STATE/static-gate/logs.
            --gate-later: a drill in stages starts before its server jar is built. The gate then runs after the framework leg (drill/parallel.sh); the command to run it by hand is printed.

--compile-libs: then leg libs as far as compiling every library, no test run: the proof that the seed and the versions fit. Give it a release name of its own (its Maven
repository then holds our libraries already, which step 2 refuses in the real one). The Maven builds are heavy: run the command in a slot of drill/heavy.sh.

A clone that is there at its commit and clean is kept, so the same command goes on after a stop. Anything else in the way stops it: nothing is deleted here.

Wave 0 is the producer of Tools and Rachana in the drill's Maven repository (DRILL_WAVE0_M2, the same folder as DRISHTI_LOCAL_MAVEN_REPO): its key (drill/legkeys.py) goes
into the keys of libs and extras, and step 4 removes the repository's stamp leg-keys/wave0.key before it builds and writes it after both builds are green."""
# makes: DRILL_WAVE0_M2
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import jar_stamp  # noqa: E402
import legkeys  # noqa: E402
import preflight as pf  # noqa: E402

ENGINES, LINK = "drishti-engines", pf.ENGINES_LINK
OURS = Path("com/ash/drishtiplatform")
BUILDS = (("drishti-tools", "tools", ()), ("drishti-rachana", "rachana", ("-Dpython3={DRISHTI_PYTHON}",)))       # checkout, its group below OURS, more Maven arguments
WHEELS = (("api-wheel.pin", "drishti_client"), ("lake-wheel.pin", "drishti_lake"))


class Stop(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"{repo}: git {args[0]}: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def read_shas(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        w = line.split()
        if not w or w[0].startswith("#"):
            continue
        if len(w) < 4 or len(w[3]) != 40 or set(w[3]) - set("0123456789abcdef"):
            raise Stop(f"{path}:{n}: expected: folder repository branch commit(40) [version]")
        name = ENGINES if w[0] == LINK else w[0]
        if name in out:
            raise Stop(f"{path}:{n}: {name} is there twice")
        out[name] = w[3]
    missing = [r for r in pf.CHECKOUTS if r not in out]
    if missing:
        raise Stop(f"{path} has no line for {', '.join(missing)}")
    return out


def source_of(parent: Path, name: str) -> Path:
    for d in (name, LINK) if name == ENGINES else (name,):
        if (parent / d / ".git").exists():
            return parent / d
    raise Stop(f"{name}: no checkout in {parent}")


def plan_clones(shas: dict[str, str], parent: Path, root: Path) -> list[tuple[str, Path, str, bool]]:
    """(name, source, commit, is there already); every problem is found before the first clone is made."""
    out = []
    for name, sha in shas.items():
        src, dst = source_of(parent, name), root / name
        if subprocess.run(["git", "-C", str(src), "cat-file", "-e", sha + "^{commit}"], capture_output=True).returncode:
            raise Stop(f"{name}: {src} does not hold the commit {sha[:12]}: fetch it there")
        if git(src, "rev-parse", "--is-shallow-repository") == "true" or subprocess.run(["git", "-C", str(src), "config", "--get-regexp", r"remote\..*\.promisor"], capture_output=True).returncode == 0:
            raise Stop(f"{name}: {src} is a shallow or partial clone: name a folder with full clones in --from")
        there = dst.exists()
        if there:
            if not (dst / ".git").exists() or git(dst, "rev-parse", "HEAD") != sha or git(dst, "status", "--porcelain"):
                raise Stop(f"{dst} is in the way: not a clean checkout of {sha[:12]} (look at it, then remove it)")
        out.append((name, src, sha, there))
    return out


def clone(name: str, src: Path, sha: str, dst: Path) -> None:
    remote = git(src, "remote", "get-url", "origin")
    subprocess.run(["git", "clone", "-q", "--no-checkout", str(src), str(dst)], check=True)
    git(dst, "checkout", "-q", "--detach", sha)
    git(dst, "remote", "set-url", "origin", remote)
    if git(dst, "rev-parse", "HEAD") != sha or git(dst, "status", "--porcelain"):
        raise Stop(f"{dst}: not a clean checkout of {sha[:12]} after the clone")


def check_seed(seed: Path, m2: Path) -> None:
    if not seed.is_dir() or not any(seed.iterdir()):
        raise Stop(f"--m2-seed {seed}: no Maven repository")
    if seed.resolve() == m2.resolve():
        raise Stop("--m2-seed is the drill's own repository")
    there = sorted(d.name for d in (m2 / OURS).iterdir()) if (m2 / OURS).is_dir() else []
    if set(there) - {group for _, group, _ in BUILDS}:              # Tools and Rachana are this script's own: step 4 installs them again
        raise Stop(f"{m2 / OURS} holds {', '.join(there)}: an artefact of an earlier build would hide the drill's own (remove the folder {m2} first)")


def copy_seed(seed: Path, m2: Path) -> int:
    """Third-party files only. Files that are there already stay (the same command after a stop)."""
    ours, n = (seed / OURS).resolve(), 0
    for d, dirs, files in os.walk(seed):
        dirs[:] = [x for x in dirs if (Path(d) / x).resolve() != ours]
        to = m2 / Path(d).relative_to(seed)
        to.mkdir(parents=True, exist_ok=True)
        for f in files:
            if not (to / f).exists():
                part = to / (f + ".wave0-part")
                shutil.copy2(Path(d) / f, part)
                part.chmod(part.stat().st_mode | 0o200)
                part.replace(to / f)
                n += 1
    return n


def wheel_files(fw_src: Path, sha: str, wheels: Path) -> list[Path]:
    """The two wheels the pins of the cut's commit name, checked against their sha256 before anything is made."""
    out = []
    for pinfile, stem in WHEELS:
        pin = dict(x.split("=", 1) for x in git(fw_src, "show", f"{sha}:lib/{pinfile}").splitlines() if "=" in x and not x.startswith("#"))
        w = wheels / f"{stem}-{pin.get('version')}-py3-none-any.whl"
        if not w.is_file():
            raise Stop(f"{w} is missing (drill/cut.py wheels builds it)")
        if pf.hashlib.sha256(w.read_bytes()).hexdigest() != pin.get("sha256", "").strip():
            raise Stop(f"{w} is not the file that lib/{pinfile} of the cut names")
        out.append(w)
    return out


def build(env: dict, root: Path, m2: Path) -> None:
    """Tools and Rachana of the cut in the drill's Maven repository. The versions of an earlier try are replaced, never kept beside the cut's."""
    logs = Path(env["DRILL_LOG_DIR"]) / "wave0"
    logs.mkdir(parents=True, exist_ok=True)
    legkeys.unstamp("wave0", env)                 # a build stopped half way leaves no key
    for name, group, more in BUILDS:
        version, log = pf.pom_version(root / name / "java" / "pom.xml"), logs / f"{name}.log"
        old = sorted({d.name for d in (m2 / OURS / group).glob("*/*") if d.is_dir()} - {version}) if (m2 / OURS / group).is_dir() else []
        if old:
            raise Stop(f"{m2 / OURS / group} holds {', '.join(old)} beside {version}: remove the folder {m2 / OURS / group} first")
        print(f"build {name} {version} ({log})", flush=True)
        with log.open("wb") as out:
            r = subprocess.run(["./mvnw", "-B", "-o", "-fae", "clean", "install", "-DskipTests", *(x.format(**env) for x in more), f"-Dmaven.repo.local={m2}"],
                               cwd=root / name / "java", env=env, stdout=out, stderr=subprocess.STDOUT)
        if r.returncode:
            errors = [x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.startswith("[ERROR]")]
            raise Stop(f"{name} does not build (rc {r.returncode}, {log}): {errors[0][:300] if errors else 'no [ERROR] line'}")
    try:
        legkeys.reset()                          # the key of what was just built, never one this process computed before the build
        key = legkeys.key_of("wave0", env)[0]
    except legkeys.KeyError_ as e:
        raise Stop(f"wave 0's key cannot be computed: {e}") from e
    legkeys.write_stamp(m2, "wave0", key)
    print(f"wave 0 key {key}: stamped {legkeys.stamp_file(m2, 'wave0')}")


def compile_libs(env: dict) -> int:
    log = Path(env["DRILL_LOG_DIR"]) / "wave0" / "libs-compile.log"
    print(f"leg libs, compile only ({log})", flush=True)
    with log.open("wb") as out:
        rc = subprocess.run(["bash", str(HERE / "legs" / "libs.sh")], env={**env, "DRILL_LIBS_COMPILE": "1"}, stdout=out, stderr=subprocess.STDOUT).returncode
    print("\n".join(x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.startswith(("== ", "[ERROR]")))[-4000:])
    return rc


def static_gate(env: dict, jar: Path) -> int:
    """Stale generated files and the static rules, now and not in the framework leg (drill/static_gate.py)."""
    return subprocess.run([sys.executable, str(HERE / "static_gate.py"), "--root", env["DRILL_ROOT"], "--work", str(Path(env["DRILL_STATE"]) / "static-gate"), "--jar", str(jar)], env=env).returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--release", required=True)
    ap.add_argument("--shas", required=True, type=Path)
    ap.add_argument("--from", dest="source", required=True, type=Path, help="the folder with a full checkout per repository")
    ap.add_argument("--m2-seed", required=True, type=Path, help="a Maven repository, read only")
    ap.add_argument("--wheels", type=Path)
    ap.add_argument("--gate-later", action="store_true", help="a drill in stages: no server jar yet, the static gate is owed")
    ap.add_argument("--dry-run", action="store_true", help="every check, nothing made")
    ap.add_argument("--jar", type=Path, help="the server jar built from the same commit, for the static gate (default: lib/drishti-server-exec.jar of the framework's checkout under --from)")
    ap.add_argument("--compile-libs", action="store_true", help="then compile every library of leg libs, no test run")
    a = ap.parse_args(argv)
    try:
        env, why = pf.load_env(a.release)
        if not env:
            raise Stop(why)
        root, m2 = Path(env["DRILL_ROOT"]), Path(env["DRILL_WAVE0_M2"])
        shas = read_shas(a.shas)
        clones = plan_clones(shas, a.source.resolve(), root)
        check_seed(a.m2_seed, m2)
        fw = source_of(a.source.resolve(), "drishti")
        wheels = wheel_files(fw, shas["drishti"], a.wheels or fw / "lib" / "wheels")
        link = root / LINK
        if (link.exists() or link.is_symlink()) and link.resolve() != (root / ENGINES).resolve():
            raise Stop(f"{link} is in the way: it must be a link to {ENGINES}")
        for name, src, sha, there in clones:
            print(f"{name}: {sha[:12]} {'is there' if there else 'from ' + str(src)}")
        print(f"root {root}\nMaven repository {m2} from {a.m2_seed}, without {OURS}\nwheels {', '.join(w.name for w in wheels)}")
        jar = a.jar or fw / "lib" / jar_stamp.JAR
        if not a.gate_later:
            why = jar_stamp.judge(jar, git(fw, "rev-parse", shas["drishti"] + "^{commit}"))
            if why:
                raise Stop(why)
            print(f"server jar for the static gate: {jar}, built from {shas['drishti'][:12]}")
        if a.dry_run:
            print("dry run: every check passed, nothing made")
            return 0
        root.mkdir(parents=True, exist_ok=True)
        for name, src, sha, there in clones:
            if not there:
                clone(name, src, sha, root / name)
        if not link.is_symlink():
            link.symlink_to(ENGINES)
        print(f"seed: {copy_seed(a.m2_seed, m2)} file(s) copied")
        to = root / "drishti" / "lib" / "wheels"
        to.mkdir(parents=True, exist_ok=True)
        for w in wheels:
            if not (to / w.name).exists() or not os.path.samefile(w, to / w.name):     # a rolling root takes its wheels from its own lib/wheels
                shutil.copy2(w, to / w.name)
        env, why = pf.load_env(a.release)                          # again: the clones are there now, and with them every default that drill.env reads from them
        if not env:
            raise Stop(why)
        build(env, root, m2)
        print("wave 0 is made. The check of what the legs need:", flush=True)
        rc = pf.main(["--release", a.release])
        if a.gate_later:
            print(f"static gate later, after the framework leg (parallel.sh runs it); by hand: python3 {HERE / 'static_gate.py'} --root {root} --work {Path(env['DRILL_STATE']) / 'static-gate'} --jar <the server jar built from {shas['drishti'][:12]}>")
        else:
            rc = static_gate(env, jar) or rc
        return (compile_libs(env) or rc) if a.compile_libs else rc
    except (Stop, subprocess.CalledProcessError) as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
