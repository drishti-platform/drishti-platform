#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The fresh start: proves that a release's everything zip, unpacked on a machine that has nothing else of Drishti, builds, starts and stops by the documented commands.

    python3 drill/fresh_start.py --zip drishti-everything-<release>-source.zip --work DIR --m2-seed DIR --python PY --java-home JDK [--only-framework] [--prepare-only]

--work is an empty folder; everything the run writes stays in it. It runs in a sandbox (bubblewrap) that stands for a new machine:
  home     the user's home folder is <work>/home: no checkout, settings folder, Maven repository or cache of this machine is there. Inside it the zip is unpacked in
           IdeaProjects/drishti-platform, as START_HERE_LINUX.md says.
  network  none (its own network with a loopback only), so its ports never meet this machine's.
  environment  empty but for PATH, HOME, JAVA_HOME, LANG, TMPDIR, DRISHTI_ENVS and the ports: no DRISHTI_* variable of the caller.
  given    what the zip does not hold and the guide asks for, read only: the JDK (--java-home), the Python with the console's libraries (--python; a Lake or API wheel
           installed in it is hidden, so the pinned ones of the zip must serve), Maven's third-party files (--m2-seed, copied without com/ash) and the Maven distribution of the wrappers.
Steps (one log each in <work>/home/logs, the summary in fresh-start.tsv there): the framework (START_HERE_LINUX.md, "Without an IDE"): build, setup, demo lake, start, acceptance,
home page, stop; then Banking on (its DEPLOYMENT_GUIDE.md): the SDK, Risk, Rupaka, Banking built and installed, its demo lake, start, acceptance with the figures, the VAR BANK page, stop.
The first failure stops the run with exit 1 (what was started is stopped first; leaving the sandbox ends every process of it). Linux only, standard library only."""
from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

TAKEN = {18480, 18791, 18792, 17480, 8765}                      # ports of the owner's stack and its neighbours: never used, even in a network of its own
UNPACKED = "IdeaProjects/drishti-platform"
OWN_WHEELS = ("drishti_lake", "drishti_client", "drishti_sdk")


class Stop(Exception):
    pass


# ---- outside the sandbox
def unpack(zip_file: Path, to: Path) -> int:
    """The zip as an unzip program leaves it (file modes kept), every file checked against the zip's own SHA-256SUMS."""
    with zipfile.ZipFile(zip_file) as z:
        sums = dict(reversed(l.split("  ", 1)) for l in z.read("SHA-256SUMS").decode().splitlines())
        for i in z.infolist():
            target = (to / i.filename).resolve()
            if not target.is_relative_to(to.resolve()):
                raise Stop(f"{zip_file.name} holds a path outside its folder: {i.filename}")
            if i.is_dir():
                continue
            data = z.read(i)
            if i.filename != "SHA-256SUMS" and hashlib.sha256(data).hexdigest() != sums.get(i.filename):
                raise Stop(f"{zip_file.name}: {i.filename} is not what SHA-256SUMS says")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(((i.external_attr >> 16) & 0o777) or 0o644)
    return len(sums)


def seed_maven(seed: Path, m2: Path) -> None:
    """Third-party files only: nothing of ours (com/ash) is copied, so every jar of ours comes from the zip."""
    if not seed.is_dir() or not any(seed.iterdir()):
        raise Stop(f"--m2-seed {seed}: no Maven repository")
    shutil.copytree(seed, m2, symlinks=False, ignore=lambda d, names: {"ash"} & set(names) if Path(d) == seed / "com" else set())
    if (m2 / "com" / "ash").exists():
        raise Stop("the copied Maven repository still holds com/ash")


def hidden(python: Path) -> list[Path]:
    """The folders of our own wheels installed in the given Python: an empty folder is put over each."""
    out = subprocess.run([str(python), "-c", "import site,sys; print(*site.getsitepackages(), sep='\\n')"], capture_output=True, text=True, check=True).stdout.split("\n")
    return [p for s in out if s for n in OWN_WHEELS for p in sorted(Path(s).glob(f"{n}*")) if p.is_dir()]


def sandbox(a, home: Path, inner: list[str]) -> list[str]:
    real = str(Path.home())
    prefix, base = subprocess.run([str(a.python), "-c", "import sys; print(sys.prefix); print(sys.base_prefix)"], capture_output=True, text=True, check=True).stdout.split("\n")[:2]
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid", "--new-session", "--clearenv", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
           "--tmpfs", "/tmp", "--tmpfs", "/home", "--bind", str(home), real]
    links, at = [], Path(a.python)
    while at.is_symlink():                                                        # a virtual environment's python is a link, at times to a folder that is a link itself
        at = at.parent / os.readlink(at)
        links.append(str(at.parent.parent))
    for given in dict.fromkeys((prefix, base, *links, str(a.java_home))):
        if not given.startswith(("/usr/", "/opt/")):
            cmd += ["--ro-bind", given, given]
    for p in hidden(a.python):
        cmd += ["--tmpfs", str(p)]
    env = {"HOME": real, "USER": os.environ.get("USER", "user"), "PATH": f"{a.java_home}/bin:/usr/bin:/bin", "JAVA_HOME": str(a.java_home), "LANG": "C.UTF-8", "TMPDIR": f"{real}/tmp",
           "DRISHTI_ENVS": f"{real}/drishti-envs", "DRISHTI_PORT": str(a.server_port), "DRISHTI_CONSOLE_PORT": str(a.console_port), "MAVEN_ARGS": "-o"}
    for k, v in env.items():
        cmd += ["--setenv", k, v]
    return [*cmd, "--chdir", real, str(a.python), f"{real}/fresh_start.py", "--inside", *inner]


def prepare(a) -> Path:
    if shutil.which("bwrap") is None:
        raise Stop("bubblewrap (bwrap) is not installed: the run needs its sandbox")
    if {a.server_port, a.console_port} & TAKEN or a.server_port == a.console_port:
        raise Stop(f"ports {a.server_port} and {a.console_port}: give two free ones, none of {sorted(TAKEN)}")
    if a.work.exists() and any(a.work.iterdir()):
        raise Stop(f"--work {a.work} is not empty: a fresh start needs an empty folder")
    home = a.work / "home"
    for d in ("tmp", "logs", UNPACKED, ".m2"):
        (home / d).mkdir(parents=True)
    n = unpack(a.zip, home / UNPACKED)
    print(f"  . {a.zip.name}: {n} files unpacked and checked")
    seed_maven(a.m2_seed, home / ".m2" / "repository")
    if a.maven_dist.is_dir():
        shutil.copytree(a.maven_dist, home / ".m2" / "wrapper", symlinks=True)
    shutil.copy(__file__, home / "fresh_start.py")
    return home


# ---- inside the sandbox
class Run:
    def __init__(self, server: int, console: int):
        self.home = Path.home()
        self.top = self.home / UNPACKED
        self.fw = self.top / "drishti"
        self.logs = self.home / "logs"
        self.py = sys.executable
        self.server, self.console = server, console
        self.up: tuple[list[str], dict] | None = None             # how to stop what runs now
        self.tsv = self.logs / "fresh-start.tsv"

    def note(self, step: str, rc: int, seconds: float, text: str = "") -> None:
        with self.tsv.open("a", encoding="utf-8") as f:
            f.write(f"{step}\t{rc}\t{seconds:.0f}\t{text}\n")
        print(f"  {'ok  ' if rc == 0 else 'FAIL'} {step} ({seconds:.0f} s) {text}", flush=True)

    def step(self, name: str, cmd: list, cwd: Path, env: dict | None = None, want: str = "") -> str:
        t0, log = time.time(), self.logs / f"{name}.log"
        with log.open("w", encoding="utf-8") as f:
            f.write("+ " + " ".join(map(str, cmd)) + f"   (in {cwd})\n")
            f.flush()
            rc = subprocess.run([str(c) for c in cmd], cwd=cwd, env={**os.environ, **(env or {})}, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT).returncode
        text = log.read_text(encoding="utf-8", errors="replace")
        if rc == 0 and want and want not in text:
            rc = 99
        self.note(name, rc, time.time() - t0, f"the log does not say: {want}" if rc == 99 else "")
        if rc:
            raise Stop(f"{name} failed (rc {rc}), the end of {log.name}:\n" + "\n".join(text.splitlines()[-25:]))
        return text

    def page(self, name: str, path: str, words: list[str]) -> None:
        """A page as a person sees it: signed in through the console's form, 200, not the sign-in page, holding ``words``."""
        t0 = time.time()
        sys.path.insert(0, str(self.fw / "tools" / "launch"))
        import devsecrets
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        form = urllib.parse.urlencode({"user": "drishti-dev-admin", "password": devsecrets.DEV["DRISHTI_SEED_PASSWORD"], "next": path}).encode()
        try:
            with op.open(f"http://127.0.0.1:{self.console}/login", data=form, timeout=300) as r:
                code, landed, body = r.status, r.geturl(), r.read().decode("utf-8", "replace")
        except OSError as e:
            code, landed, body = getattr(e, "code", 0), path, str(e)
        (self.logs / f"{name}.html").write_text(body, encoding="utf-8")
        gone = [w for w in words if w.lower() not in body.lower()]
        bad = code != 200 or "/login" in landed or bool(gone)
        self.note(name, int(bad), time.time() - t0, f"HTTP {code}, {len(body)} bytes, {urllib.parse.urlsplit(landed).path}" + (f", lacks {gone}" if gone else ""))
        if bad:
            raise Stop(f"{name}: {landed} answered HTTP {code}" + (f" without {gone}" if gone else ""))

    def open_ports(self) -> list[int]:
        out = []
        for p in (self.server, self.console):
            with socket.socket() as s:
                s.settimeout(2)
                out += [p] if s.connect_ex(("127.0.0.1", p)) == 0 else []
        return out

    def outside(self, name: str) -> None:
        """What the running server and console hold open outside the unpacked folder, by folder: what a customer's machine must provide."""
        seen: dict[str, int] = {}
        for p in Path("/proc").glob("[0-9]*"):
            try:
                args = (p / "cmdline").read_bytes().decode("utf-8", "replace")
                if "drishti-server" not in args and "run_drishti_web" not in args:
                    continue
                files = {l.split(None, 5)[5] for l in (p / "maps").read_text().splitlines() if len(l.split(None, 5)) == 6}
                files |= {os.readlink(f) for f in (p / "fd").iterdir()}
            except OSError:
                continue
            for f in files:
                if f.startswith("/") and not f.startswith((str(self.top), "/dev/", "/proc/", "/memfd")):
                    key = "/".join(f.split("/")[:6])
                    seen[key] = seen.get(key, 0) + 1
        (self.logs / f"{name}.txt").write_text("".join(f"{n}\t{k}\n" for k, n in sorted(seen.items())), encoding="utf-8")

    def stop(self, name: str) -> None:
        cmd, env = self.up
        self.up = None
        self.step(name, cmd, self.fw, env)
        left = self.open_ports()
        if left:
            raise Stop(f"{name}: ports {left} still answer after the stop")

    def drishti(self, *args, app: bool = False) -> list:
        return [self.py, "tools/drishti.py", *(["--app", "banking"] if app else []), *args]

    def doctor(self, name: str, app: bool, env: dict | None = None, want: str = "PASS") -> None:
        self.step(name, self.drishti("doctor", "--acceptance", "--server", f"http://127.0.0.1:{self.server}", "--console", f"http://127.0.0.1:{self.console}", app=app), self.fw, env, want=want)

    def framework(self) -> None:
        self.step("build-all", [self.py, "build_all.py", "--skip-tests"], self.top)
        self.step("setup", self.drishti("setup"), self.fw)
        self.step("lake-demo", self.drishti("lake", "demo", "--engine", "java"), self.fw)
        self.up = (self.drishti("stop", "all"), {})
        self.step("start", self.drishti("start", "all", "--demo"), self.fw)
        self.step("status", self.drishti("status"), self.fw)
        self.doctor("acceptance", False)
        self.page("home-page", "/", ["<title", "drishti"])
        self.outside("open-files")
        self.stop("stop")

    def banking(self) -> None:
        top, app_home, envs, m2 = self.top, self.home / "banking-app", self.home / "banking-envs", self.home / ".m2" / "repository"
        app = top / "drishti-banking"
        env = {"DRISHTI_FRAMEWORK": str(self.fw), "DRISHTI_LOCAL_MAVEN_REPO": str(m2), "DRISHTI_RISK_HOME": str(top / "drishti-risk"), "DRISHTI_RUPAKA_HOME": str(top / "drishti-rupaka"),
               "DRISHTI_APP_HOME": str(app_home), "DRISHTI_ENVS": str(envs)}
        tool = [self.py, "tools/app.py", "--framework", self.fw, "--offline"]
        self.step("build-sdk", self.drishti("build", "sdk", "--framework", "--offline", "--maven-repo", str(m2)), self.fw)
        self.step("risk-build", ["./mvnw", "-B", "package", "-DskipTests", "-Dspotless.check.skip=true"], top / "drishti-risk" / "java")
        for verb in ("build", "pack"):
            self.step(f"rupaka-{verb}", [*tool, verb], top / "drishti-rupaka", env)
        for verb in ("check", "build", "pack"):
            self.step(f"banking-{verb}", [*tool, verb], app, env)
        envs.mkdir()
        shutil.copy(self.home / "drishti-envs" / "dev.ini", envs / "base.ini")          # the guide: base.ini is a copy of the dev.ini that setup made
        for verb in ("install", "demo-lake"):
            self.step(f"banking-{verb}", [*tool, "--app-home", app_home, "--envs", envs, verb], app, env)
        sys.path.insert(0, str(self.fw / "tools" / "launch"))
        import devsecrets
        run = {"DRISHTI_ENVS": str(envs), "DRISHTI_CONSOLE__PLUGINS__DIRS": str(app_home / "console-plugins")}
        self.up = (self.drishti("stop", "all", app=True), run)
        self.step("banking-start", self.drishti("start", "all", "--demo", app=True), self.fw, run)
        self.doctor("banking-acceptance", True, {**run, "DRISHTI_TOKEN_SECRET": devsecrets.DEV["DRISHTI_TOKEN_SECRET"]}, want="VaR 99%")     # Banking's own check, not the kernel's alone
        self.page("banking-home-page", "/", ["<title", "banking"])
        self.page("var-page", "/go?q=VAR%20BANK", ["<title", "var"])
        self.outside("banking-open-files")
        self.stop("banking-stop")


def inside(a) -> int:
    r = Run(a.server_port, a.console_port)
    try:
        r.framework()
        if not a.only_framework:
            r.banking()
    except Stop as e:
        print(f"FAIL: {e}", flush=True)
        if r.up:
            try:
                r.stop("stop-after-failure")
            except Stop as x:
                print(f"FAIL: {x}", flush=True)
        return 1
    print("fresh start: all steps ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path)
    ap.add_argument("--work", type=Path)
    ap.add_argument("--m2-seed", type=Path)
    ap.add_argument("--python", type=Path, default=Path(sys.executable))
    ap.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    ap.add_argument("--maven-dist", type=Path, default=Path.home() / ".m2" / "wrapper", help="the Maven distribution the wrappers downloaded (read, copied)")
    ap.add_argument("--server-port", type=int, default=28480)
    ap.add_argument("--console-port", type=int, default=27480)
    ap.add_argument("--only-framework", action="store_true", help="without Banking")
    ap.add_argument("--prepare-only", action="store_true", help="unpack, seed and print the sandbox's command; run nothing")
    ap.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.inside:
        return inside(a)
    for name in ("zip", "work", "m2_seed", "java_home"):
        if getattr(a, name) is None:
            ap.error(f"--{name.replace('_', '-')} is required")
    a.zip, a.work, a.m2_seed, a.java_home, a.python = a.zip.resolve(), a.work.resolve(), a.m2_seed.resolve(), Path(a.java_home), a.python.absolute()
    try:
        home = prepare(a)
        cmd = sandbox(a, home, ["--server-port", str(a.server_port), "--console-port", str(a.console_port), *(["--only-framework"] if a.only_framework else [])])
    except (Stop, OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as e:
        print(f"FAIL: {e}")
        return 1
    if a.prepare_only:
        print(" ".join(cmd))
        return 0
    rc = subprocess.run(cmd).returncode
    print(f"logs: {home / 'logs'}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
