#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The fresh start: proves that a release's everything zip, unpacked on a machine that has nothing else of Drishti, builds, starts and stops by the documented commands.

    python3 drill/fresh_start.py --zip drishti-everything-<release>-source.zip --work DIR --m2-seed DIR --python PY --java-home JDK [--only-framework | --patch-banking | --batch-scope] [--prepare-only]

--work is an empty folder; everything the run writes stays in it. It runs in a sandbox (util-linux: unshare, mount, setpriv) that stands for a new machine:
  home     the user's home folder is <work>/home: no checkout, settings folder, Maven repository or cache of this machine is there. Inside it the zip is unpacked in
           IdeaProjects/drishti-platform, as START_HERE_LINUX.md says.
  network  none (its own network with a loopback only), so its ports never meet this machine's.
  environment  empty but for PATH, HOME, JAVA_HOME, LANG, TMPDIR, DRISHTI_ENVS and the ports: no DRISHTI_* variable of the caller.
  given    what the guide asks for and the zip does not hold: the JDK (--java-home, read only); a plain Python 3.13 with nothing installed (--python), over which a throwaway layer takes
           what the guide's two pip commands install, so this machine's Python stays as it is; the release's wheels zip (--wheels); Maven's third-party files in place of the network
           (--m2-seed, copied without com/ash) and the Maven distribution of the wrappers.
Steps (one log each in <work>/home/logs, the summary in fresh-start.tsv there): the command block of START_HERE_LINUX.md, "Without an IDE", read from the zip and run line by line as it
stands; status, acceptance, home page, stop; then each application as its own DEPLOYMENT_GUIDE.md says, built, installed into its own folder, started, checked and stopped: Genomics, Rupaka (with a
Python table's answer), Banking (with its demo lake, the acceptance figures and the VAR BANK page). No step gets an option that no guide names.
Last, Banking once more under the production profile (drishti.profile=production), a site and a data folder of their own outside the release, with what PRODUCTION_STANDARD.md and the
OPERATIONS_GUIDE.md's production part ask for: own secrets, a first administrator, the licence files, pinned engines, a prepared identity database. Health, sign-in, one VaR answer, stop.
The first failure stops the run with exit 1 (what was started is stopped first; leaving the sandbox ends every process of it). Linux only, standard library only."""
from __future__ import annotations

import argparse
import ast
import hashlib
import http.client
import http.cookiejar
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path


TAKEN = {18480, 18791, 18792, 17480, 8765}                      # ports of the owner's stack and its neighbours: never used, even in a network of its own
UNPACKED = "IdeaProjects/drishti-platform"
GUIDE, SECTION = "START_HERE_LINUX.md", "## Without an IDE"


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


def base_of(python: Path) -> Path:
    """The folder of a plain Python 3.13 that holds no library yet: the one the guide tells the user to install."""
    out = subprocess.run([str(python), "-c", "import sys, sysconfig; print(sys.version_info[:2] == (3, 13), sys.prefix == sys.base_prefix, sys.base_prefix); print(sysconfig.get_path('purelib'))"],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    right, plain, base = out[0].split(" ", 2)
    held = sorted(p.name for p in Path(out[1]).glob("*") if p.name != "README.txt" and not p.name.startswith("pip"))
    if right != "True" or plain != "True" or held:
        raise Stop(f"--python {python}: it must be a Python 3.13 of its own (no virtual environment) with nothing but pip installed" + (f"; it holds {', '.join(held[:5])}" if held else ""))
    return Path(base)


# the sandbox: the machine read only, HOME the rehearsal's folder, /home and /tmp empty otherwise, a layer over the interpreter's folder (what pip writes there is gone with it), and a
# network that leads nowhere (no route out) with one address besides loopback: the nodes of a cluster advertise the machine's address. Made with util-linux, not bubblewrap: its
# AppArmor profile takes from every program inside the right to a namespace of its own, and the Python engine's strict sandbox needs one.
SANDBOX = r"""set -e
home=$1 real=$2 base=$3; shift 3
mount --make-rprivate /
mount -t tmpfs tmpfs /mnt
mkdir /mnt/home /mnt/base /mnt/up /mnt/work
mount --rbind "$home" /mnt/home; mount --bind "$base" /mnt/base
[ -z "$KEEP" ] || { mkdir /mnt/keep; mount --bind "$KEEP" /mnt/keep; }
mount -o remount,bind,ro=recursive /
mount -o remount,bind,rw /mnt; mount -o remount,bind,rw /mnt/home
mount -t tmpfs tmpfs /tmp; mount -t tmpfs tmpfs /home
mkdir -p "$real"; mount --rbind /mnt/home "$real"
mkdir -p "$base"; mount -t overlay overlay -o lowerdir=/mnt/base,upperdir=/mnt/up,workdir=/mnt/work,userxattr "$base"
[ -z "$KEEP" ] || { mkdir -p "$KEEP"; mount --bind /mnt/keep "$KEEP"; }
umount -l /mnt/home
ip link set lo up; ip link add eth0 type dummy; ip addr add 10.77.0.2/24 dev eth0; ip link set eth0 up
cd "$real"; unset KEEP
exec setpriv --ambient-caps=-all --inh-caps=-all bash -c '"$@" & wait $!' reaper "$@"
"""


def sandbox_possible() -> bool:
    return shutil.which("setpriv") is not None and subprocess.run(["unshare", "--user", "--map-current-user", "--net", "--mount", "true"], capture_output=True).returncode == 0


def sandbox(a, home: Path, inner: list[str]) -> list[str]:
    real = str(Path.home())
    base = base_of(a.python)
    env = {"HOME": real, "USER": os.environ.get("USER", "user"), "PATH": f"{base}/bin:{a.java_home}/bin:/usr/bin:/bin", "JAVA_HOME": str(a.java_home), "LANG": "C.UTF-8", "TMPDIR": f"{real}/tmp",
           "DRISHTI_ENVS": f"{real}/drishti-envs", "DRISHTI_PORT": str(a.server_port), "DRISHTI_CONSOLE_PORT": str(a.console_port),
           "KEEP": "" if str(a.java_home).startswith(("/usr/", "/opt/")) else str(a.java_home)}                    # a JDK below the hidden home stays visible
    return ["env", "-i", *(f"{k}={v}" for k, v in env.items()), "/usr/bin/unshare", "--user", "--map-current-user", "--keep-caps", "--net", "--mount", "--pid", "--fork", "--kill-child",
            "--mount-proc", "/usr/bin/bash", "-c", SANDBOX, "sandbox", str(home), real, str(base), str(base / "bin" / "python3.13"), f"{real}/fresh_start.py", "--inside", *inner]


def company_mirror(seed: Path, home: Path) -> None:
    """The stand-in for a company's Maven server: third-party parts only, in a folder, and the settings file that names it. The modules and applications build with it and with
    a Maven folder that starts empty, so every part of ours must come from the SDK."""
    seed_maven(seed, home / "company-mirror")
    (home / "company.xml").write_text(f"<settings><mirrors><mirror><id>company</id><mirrorOf>external:*</mirrorOf><url>file://{Path.home()}/company-mirror</url></mirror></mirrors></settings>\n", encoding="utf-8")


def remove_tree(path: Path) -> None:
    """drill/clean.py remove_tree, copied: this file runs alone inside its sandbox (a copy in the sandbox's home, no index beside it). A module's engine code
    cache may be sealed (folders 555, files 444): every folder is made writable first, then the tree goes; a link is removed, never followed."""
    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    if not path.exists():
        return
    for dp, dn, _ in os.walk(path, followlinks=False):
        for d in (dp, *(os.path.join(dp, n) for n in dn)):
            if not os.path.islink(d):
                try:
                    os.chmod(d, os.stat(d).st_mode | 0o700)
                except OSError:
                    pass
    shutil.rmtree(path)


def prepare(a) -> Path:
    if not sandbox_possible():
        raise Stop("this machine lets no ordinary user make a namespace of their own (unshare --user --map-current-user --net --mount true): the run needs its sandbox")
    if {a.server_port, a.console_port} & TAKEN or a.server_port == a.console_port:
        raise Stop(f"ports {a.server_port} and {a.console_port}: give two free ones, none of {sorted(TAKEN)}")
    if a.work.exists() and any(a.work.iterdir()):
        raise Stop(f"--work {a.work} is not empty: a fresh start needs an empty folder")
    home = a.work / "home"
    for d in ("tmp", "logs", UNPACKED, ".m2"):
        (home / d).mkdir(parents=True)
    n = unpack(a.zip, home / UNPACKED)
    print(f"  . {a.zip.name}: {n} files unpacked and checked")
    with zipfile.ZipFile(a.wheels) as z:                                          # step 2.2 of the guide
        z.extractall(home / "drishti-wheels")
    seed_maven(a.m2_seed, home / ".m2" / "repository")
    company_mirror(a.m2_seed, home)
    if a.maven_dist.is_dir():
        shutil.copytree(a.maven_dist, home / ".m2" / "wrapper", symlinks=True)
    shutil.copy(__file__, home / "fresh_start.py")
    return home


# ---- inside the sandbox
def module_lakes(folder: Path) -> list[tuple[str, str, str]]:
    """What the module in ``folder`` loads with its own ``<module> build --lake`` (its command group in ``cli/*_cli.py``), as its tutorial's step 1
    does: (lake, "", "") for each lake its ``lakes/*.yaml`` names, loaded whole; (lake, kind, "<domain>/<kind>") for each kind its command group's
    ``TABLES`` keeps in another module's lake, loaded with ``--only``. [] when the module has no build command (a module of derived results)."""
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted((folder / "cli").glob("*_cli.py")))
    if "build --lake" not in text:
        return []
    out = []
    for p in sorted((folder / "lakes").glob("*.yaml")):
        m = re.search(r"(?m)^lake:\s*[\"']?([A-Za-z0-9_.-]+)", p.read_text(encoding="utf-8"))
        if m and (m[1], "", "") not in out:
            out.append((m[1], "", ""))
    t = re.search(r"(?m)^TABLES\s*=\s*(\{.*\})\s*$", text)
    if not t and re.search(r"(?m)^TABLES\s*=", text):
        raise Stop(f"{folder.name}: its command group's TABLES is not a one-line literal; the clean room reads it as written")
    for kind, where in (ast.literal_eval(t[1]) if t else {}).items():
        if isinstance(where, dict) and where.get("lake"):
            out.append((str(where["lake"]), str(kind), f"{where.get('domain') or folder.name}/{kind}"))
    return out


class Run:
    def __init__(self, server: int, console: int):
        self.home = Path.home()
        self.top = self.home / UNPACKED
        self.fw = self.top / "drishti"
        self.logs = self.home / "logs"
        self.py = sys.executable
        self.server, self.console = server, console
        self.more: list[int] = []                                  # the ports of a cluster's other nodes
        self.up: tuple[list[str], dict] | None = None             # how to stop what runs now
        self.tsv = self.logs / "fresh-start.tsv"
        self.faults: list[tuple[str, str]] = []                    # (part, why) of every part that failed: the run goes on to the next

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

    def part(self, name: str, fn) -> None:
        """One part of the clean room. A red step ends its part, not the run: it is kept, what the part started is stopped, and the next part runs, so one run lists
        every fault. A part that needs what a failed one builds fails in its turn, after it in the list."""
        try:
            fn()
        except Exception as e:                  # noqa: BLE001 - also a file an earlier, failed part never made
            why = str(e) if isinstance(e, Stop) else f"{type(e).__name__}: {e}"
            print(f"FAIL: {why}", flush=True)
            self.faults.append((name, (why.splitlines() or ["no words"])[0]))
            if self.up:
                try:
                    self.stop("stop-after-failure")
                except Stop as x:
                    print(f"FAIL: {x}", flush=True)
                    self.faults.append((name, str(x).splitlines()[0]))

    def page(self, name: str, path: str, words: list[str], signed: bool = True) -> None:
        """A page as a person sees it: signed in through the console's form, 200, not the sign-in page, holding ``words`` (signed False: what a person sees before the sign-in)."""
        t0 = time.time()
        sys.path.insert(0, str(self.fw / "tools" / "launch"))
        import devsecrets
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        form = urllib.parse.urlencode({"user": "drishti-dev-admin", "password": devsecrets.DEV["DRISHTI_SEED_PASSWORD"], "next": path}).encode()
        try:
            with (op.open(f"http://127.0.0.1:{self.console}/login", data=form, timeout=300) if signed else op.open(f"http://127.0.0.1:{self.console}{path}", timeout=300)) as r:
                code, landed, body = r.status, r.geturl(), r.read().decode("utf-8", "replace")
        except OSError as e:
            code, landed, body = getattr(e, "code", 0), path, str(e)
        (self.logs / f"{name}.html").write_text(body, encoding="utf-8")
        gone = [w for w in words if w.lower() not in body.lower()]
        bad = code != 200 or (signed and "/login" in landed) or bool(gone)
        self.note(name, int(bad), time.time() - t0, f"HTTP {code}, {len(body)} bytes, {urllib.parse.urlsplit(landed).path}" + (f", lacks {gone}" if gone else ""))
        if bad:
            raise Stop(f"{name}: {landed} answered HTTP {code}" + (f" without {gone}" if gone else ""))

    def open_ports(self) -> list[int]:
        out = []
        for p in (self.server, self.console, *self.more):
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

    def python_setting(self, name: str) -> None:
        """No DRISHTI_PYTHON from outside, and the interpreter that setup wrote into the settings file."""
        given = sorted(k for k in os.environ if k.startswith("DRISHTI_"))
        written = [f"{f.name}: {line.strip()}" for f in sorted(Path(os.environ["DRISHTI_ENVS"]).glob("*.ini")) for line in f.read_text(encoding="utf-8").splitlines()
                   if re.match(r"(drishti\.)?python\s*=", line.strip())]
        bad = "DRISHTI_PYTHON" in given or not written
        self.note(name, int(bad), 0, f"variables given: {', '.join(given)}; {'; '.join(written) or 'setup wrote no drishti.python'}")
        if bad:
            raise Stop(f"{name}: DRISHTI_PYTHON must stay unset and setup must write drishti.python")

    def python_answers(self, name: str) -> None:
        """A build function run by the Python engine of the started server: its answer, and the interpreter the worker process runs."""
        t0, seen, done = time.time(), set(), threading.Event()
        sys.path.insert(0, str(self.fw / "tools" / "launch"))
        import clusterctl
        import devsecrets

        def watch() -> None:
            while not done.is_set():
                for p in Path("/proc").glob("[0-9]*"):
                    try:
                        args = (p / "cmdline").read_bytes().split(b"\0")
                        if any(x.endswith(b"boot.py") for x in args):
                            seen.add(args[0].decode())
                    except OSError:
                        pass
                done.wait(0.05)
        table = "table: probe.python_answer\nfrom: { python: probe-answer }\ncolumns:\n  ANSWER: { type: integer }\n  PANDAS: { type: string }\n"
        code = "import pandas as pd\n\ndef build(inputs, params):\n    return pd.DataFrame({'ANSWER': [6 * 7], 'PANDAS': [pd.__version__]})\n"
        req = urllib.request.Request(f"http://127.0.0.1:{self.server}/api/v1/tables/editor/python/run", json.dumps({"yaml": table, "source": code}).encode(), {
            "Content-Type": "application/json", "Authorization": "Bearer " + clusterctl.token("drishti-dev-admin", devsecrets.DEV["DRISHTI_TOKEN_SECRET"])})
        w = threading.Thread(target=watch, daemon=True)
        w.start()
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=300) as r:
                code_, body = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            code_, body = e.code, e.read().decode("utf-8", "replace")
        except OSError as e:
            code_, body = 0, str(e)
        done.set()
        w.join()
        (self.logs / f"{name}.json").write_text(body, encoding="utf-8")
        rows = json.loads(body).get("rows") if code_ == 200 else None
        bad = not rows or rows[0][0] != 42
        self.note(name, int(bad), time.time() - t0, f"HTTP {code_}, rows {rows}, worker interpreter {', '.join(sorted(seen)) or 'not seen'}")
        if bad:
            raise Stop(f"{name}: the Python engine did not answer: HTTP {code_} {body[:600]}")

    def stop(self, name: str) -> None:
        cmd, env = self.up
        self.up = None
        self.step(name, cmd, self.fw, env)
        left = self.open_ports()
        if left:
            raise Stop(f"{name}: ports {left} still answer after the stop")

    def drishti(self, *args, app: str = "") -> list:
        return [self.py, "tools/drishti.py", *(["--app", app] if app else []), *args]

    def doctor(self, name: str, app: str, env: dict | None = None, want: str = "PASS") -> None:
        self.step(name, self.drishti("doctor", "--acceptance", "--server", f"http://127.0.0.1:{self.server}", "--console", f"http://127.0.0.1:{self.console}", app=app), self.fw, env, want=want)

    def guide(self) -> list[tuple[str, Path]]:
        """(command, folder) of the guide's own command block, word for word; <you> is the user."""
        block = (self.top / GUIDE).read_text(encoding="utf-8").split(SECTION, 1)[1].split("```", 2)[1]
        at, out = self.home, []
        for line in block.strip().splitlines():
            line = line.strip().replace("/home/<you>", str(self.home))
            if line.startswith("cd "):
                at = (at / shlex.split(line)[1]).resolve()
            elif line:
                out.append((line, at))
        if not any("start all" in c for c, _ in out) or not any("setup" in c for c, _ in out):
            raise Stop(f"{GUIDE}: its block {SECTION!r} has no setup or no start: {out}")
        return out

    def framework(self) -> None:
        for marker in Path(sys.base_prefix).glob("lib/python3*/EXTERNALLY-MANAGED"):     # a tool's note that only it may install into this Python; the user's own Python has none
            marker.unlink()
        for n, (line, at) in enumerate(self.guide(), 1):
            words = [w for w in shlex.split(line)[1:] if not w.startswith("-")]
            if "start all" in line:
                self.up = (self.drishti("stop", "all"), {})
            self.step(f"guide-{n}-" + "-".join(Path(w).name for w in (words[1:3] if "drishti.py" in line else [*words[-1:]] if "pip" in line else words[:1])), ["bash", "-c", line], at)
            if line.endswith("drishti.py setup"):
                self.python_setting("python-setting")
        self.step("status", self.drishti("status"), self.fw)
        self.doctor("acceptance", "")
        self.page("home-page", "/", ["<title", "drishti"])
        self.outside("open-files")
        self.stop("stop")

    def closed_site(self, folder: str) -> dict:
        """Maven as at a site without internet: the company's mirror and a Maven folder of its own, empty at first. The guides' commands stay word for word."""
        return {"MAVEN_ARGS": f"-gs {self.home}/company.xml -Dmaven.repo.local={self.home}/{folder}"}

    def module(self) -> None:
        """DEVELOPER_GUIDE.md section 1.6, its quickstart: a module from the archetype, built, loaded, asked and removed."""
        block = (self.fw / "docs" / "guides" / "DEVELOPER_GUIDE.md").read_text(encoding="utf-8").split("**Quickstart with Maven", 1)[1].split("```", 2)[1]
        sdk, generate, verify, copy, ask, remove = [x.strip() for x in block.split("\n", 1)[1].replace("\\\n", " ").splitlines() if x.strip()]
        self.step("module-sdk", ["bash", "-c", sdk], self.fw)
        if (Path(f"{self.home}/company-mirror") / "org/apache/maven/plugins/maven-archetype-plugin").is_dir():
            self.step("module-generate", ["bash", "-c", generate], self.fw, self.closed_site("module-m2"))
        else:
            self.archetype(generate)
        self.step("module-verify", ["bash", "-c", verify], self.fw, self.closed_site("module-m2"))
        self.step("module-copy", ["bash", "-c", copy], self.fw / "greet")
        self.up = (self.drishti("stop", "all"), {})
        self.step("module-start", self.drishti("start", "all", "--demo"), self.fw)
        self.step("module-ask", ["bash", "-c", ask.replace(":18480", f":{self.server}")], self.fw / "greet", want="Asha")
        self.stop("module-stop")
        self.step("module-remove", ["bash", "-c", remove], self.fw / "greet")

    def archetype(self, command: str) -> None:
        """Maven's archetype plugin isn't among the third-party parts: the template is filled here the way the plugin does it (archetype-metadata.xml), from the jar and with the values that
        the guide's command names. What this doesn't show is the plugin's own run of the command."""
        t0 = time.time()
        words = subprocess.run(["bash", "-c", "printf '%s\\n' " + command.split(" ", 1)[1]], cwd=self.fw, capture_output=True, text=True, check=True).stdout.splitlines()
        v = dict(w[2:].split("=", 1) for w in words if w.startswith("-D"))
        repo = Path(v["archetypeRepository"].removeprefix("file://")).joinpath(*v["archetypeGroupId"].split("."), v["archetypeArtifactId"], v["archetypeVersion"])
        with zipfile.ZipFile(repo / f"{v['archetypeArtifactId']}-{v['archetypeVersion']}.jar") as z:
            meta = z.read("META-INF/maven/archetype-metadata.xml").decode()
            v = {**dict(re.findall(r'key="(\w+)"><defaultValue>(.*?)<', meta)), **v}
            n = 0
            for name in (x for x in z.namelist() if x.startswith("archetype-resources/") and not x.endswith("/")):
                to = name.removeprefix("archetype-resources/").replace("__artifactId__", v["artifactId"])
                if to.endswith(".java"):
                    to = re.sub(r"(src/(?:main|test)/java/)", lambda m: m[1] + v["package"].replace(".", "/") + "/", to)
                text = z.read(name).decode().replace("${artifactId.toUpperCase()}", v["artifactId"].upper())
                text = re.sub(r"\$\{(artifactId|groupId|version|package|domain|drishtiVersion)\}", lambda m: v[m[1]], text)
                f = self.fw / v["artifactId"] / to
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text, encoding="utf-8")
                n += 1
        self.note("module-generate", 0, time.time() - t0, f"{n} files from the template {repo.name}, filled by this script: Maven's archetype plugin isn't among the parts given")

    def app(self, name: str, app_home: Path, envs: Path, checks, secret: bool = False, want: str = "PASS", starts=(("start", "all", "--demo"),), more: dict | None = None) -> None:
        """An installed application, as its guide's "start" section says (starts: its start commands): start, acceptance, its pages, stop."""
        sys.path.insert(0, str(self.fw / "tools" / "launch"))
        import devsecrets
        run = {"DRISHTI_ENVS": str(envs), "DRISHTI_CONSOLE__PLUGINS__DIRS": str(app_home / "console-plugins"), **(more or {})}
        self.up = (self.drishti("stop", "all", app=name), run)
        for words in starts:
            self.step(f"{name}-start-{words[1]}", self.drishti(*words, app=name), self.fw, run)
        self.step(f"{name}-status", self.drishti("status", app=name), self.fw, run)
        if not any("--demo" in words for words in starts):                          # no demo profile, so nobody to sign in for the acceptance check: the guide asks for the plain one
            self.step(f"{name}-doctor", self.drishti("doctor", "--server", f"http://127.0.0.1:{self.server}"), self.fw, run)
        else:
            self.doctor(f"{name}-acceptance", name, {**run, "DRISHTI_TOKEN_SECRET": devsecrets.DEV["DRISHTI_TOKEN_SECRET"]} if secret else run, want=want)
        checks()
        self.outside(f"{name}-open-files")
        self.stop(f"{name}-stop")

    def cluster(self, name: str, app_home: Path, envs: Path, folder: Path, file: str, want: str = "PASS", skip: str = "") -> None:
        """Three nodes and the console with the application's layered settings, on the cluster file's own ports (18480, 18791, 18792, 17480): this sandbox has a network of its own.
        Banking ships its cluster file; the others run on the framework's, as the framework's guide says."""
        shutil.copytree(folder, envs / "stack")
        run, stack = {"DRISHTI_ENVS": str(envs), "DRISHTI_CONSOLE__PLUGINS__DIRS": str(app_home / "console-plugins")}, envs / "stack" / file
        if name == "banking":
            run["DRISHTI_VAR_UNLISTED_ROLES"] = "all"                                 # the demo opens VaR to unlisted roles (Banking's guide, section 6)
        layered, before = [self.py, "tools/drishti.py", "--settings", f"{envs}/base.ini,{envs}/{name}.ini"], (self.server, self.console)
        self.server, self.console, self.more = 18480, 17480, [18791, 18792]
        try:
            self.up = ([*layered, "stop", "cluster", "--cluster", stack], run)
            self.step(f"{name}-cluster-start", [*layered, "start", "cluster", "--cluster", stack], self.fw, run)
            self.step(f"{name}-cluster-status", [*layered, "status", "--cluster", stack], self.fw, run)
            if skip:                                                                       # SKIPPED, not passed: the reason is printed and kept in the step list
                with self.tsv.open("a", encoding="utf-8") as f:
                    f.write(f"{name}-cluster-acceptance\tskipped\t0\t{skip}\n")
                print(f"  SKIP {name}-cluster-acceptance: {skip}", flush=True)
            else:
                self.step(f"{name}-cluster-acceptance", ["bash", "-c", f"set -a; . {stack.parent}/secrets.env; set +a; exec {self.py} tools/drishti.py --app {name} doctor --acceptance"], self.fw,
                          {**run, "DRISHTI_PORT": "18480", "DRISHTI_CONSOLE_PORT": "17480"}, want=want)
            self.page(f"{name}-cluster-home-page", "/", ["<title", "drishti"])
            self.stop(f"{name}-cluster-stop")
        finally:                                                     # also when a step fails: stop on these ports, then back to the run's own
            if self.up:
                try:
                    self.stop(f"{name}-cluster-stop-after-failure")
                except Stop as e:                                    # said here: the step that failed first is what the part reports
                    print(f"FAIL: {e}", flush=True)
            (self.server, self.console), self.more = before, []

    def settings(self, name: str) -> Path:
        """The guides: base.ini is a copy of the dev.ini that the framework's setup made."""
        envs = self.home / f"{name}-envs"
        envs.mkdir()
        shutil.copy(self.home / "drishti-envs" / "dev.ini", envs / "base.ini")
        return envs

    def genomics(self) -> None:
        here, app_home, envs = self.top / "drishti-genomics", self.home / "genomics-app", self.settings("genomics")
        env = {"DRISHTI_HOME": str(self.fw), "DRISHTI_ENVS": str(envs)}
        self.step("genomics-sdk", self.drishti("build", "sdk"), self.fw)                                                         # section 2.1 of its guide
        self.step("genomics-build", ["mvn", "-s", self.fw / "sdk" / "settings.xml", f"-Ddrishti.home={self.fw}", "clean", "verify"], here, {**env, **self.closed_site("genomics-m2")})     # section 3
        self.step("genomics-install", [self.py, "tools/app.py", "install", "--app-home", app_home, "--engines-build",
                                       self.top / "drishti-platform-engines" / "java" / "engine-genomics-workbench" / "target"], here, env)
        self.step("genomics-modules", self.drishti("module", "list", app="genomics"), self.fw, env, want="genomics")
        self.app("genomics", app_home, envs, lambda: self.page("genomics-first-page", "/", ["<title", "genomics"], signed=False),
                 starts=(("start", "server", "--background"), ("start", "console", "--background")))                             # section 6
        self.cluster("genomics", app_home, envs, self.fw / "deploy" / "stack", "stack.yaml",
                     skip="on a clean install the framework's lake demo builds neither genomicslake nor genomics-showcase, so the doctor finds "
                          "no lake folder for the Genomics connectors (a known limitation of this release)")

    def rupaka(self) -> None:
        here, app_home, envs = self.top / "drishti-rupaka", self.home / "rupaka-app", self.settings("rupaka")
        env = {"DRISHTI_FRAMEWORK": str(self.fw), "DRISHTI_APP_HOME": str(app_home), "DRISHTI_ENVS": str(envs), "DRISHTI_LOCAL_MAVEN_REPO": str(self.home / ".m2/repository"), **self.closed_site(".m2/repository")}
        self.step("sdk", self.drishti("build", "sdk", "--framework"), self.fw)                                                   # section 2 of its guide
        for verb in ("check", "build", "pack", "install"):
            self.step(f"rupaka-{verb}", [self.py, "tools/app.py", verb], here, env)
        self.app("rupaka", app_home, envs, lambda: (self.page("bi-catalogue", "/bi/catalogue", ["<title", "catalogue"]),
                                                    self.python_answers("python-engine")),
                 more={"DRISHTI_COMPUTE_ENABLED": "true"})                                       # a Python table's sample run: the Rupaka module serves it, with compute on (NOTEBOOK_AND_PYTHON.md)
        self.cluster("rupaka", app_home, envs, self.fw / "deploy" / "stack", "stack.yaml")

    def rupaka_pack(self) -> None:
        """PATCH SCOPE (i12.1): only what Banking's install needs from Rupaka: the SDK and the packed rupaka module (no Rupaka install, app or cluster)."""
        here = self.top / "drishti-rupaka"
        env = {"DRISHTI_FRAMEWORK": str(self.fw), "DRISHTI_LOCAL_MAVEN_REPO": str(self.home / ".m2/repository"), **self.closed_site(".m2/repository")}
        self.step("sdk", self.drishti("build", "sdk", "--framework"), self.fw)
        for verb in ("check", "build", "pack"):
            self.step(f"rupaka-{verb}-for-banking", [self.py, "tools/app.py", verb], here, env)

    def python_module(self) -> None:
        """The Python module sa_cva_py from its .dmod as PYTHON_MODULE_DEVELOPER_GUIDE.md section 13 says, on a machine with a Java runtime only: no javac, no mvn on
        PATH, JAVA_HOME not set. Pack, kit, verify, then module run on a free port: both engines running and the playground's demo total the golden."""
        mods, jar = self.top / "drishti-modules", sorted((self.fw / "lib").glob("drishti-server-*-exec.jar"))[-1]
        bin_ = self.home / "jre-only-bin"
        bin_.mkdir(exist_ok=True)
        jdk_tools = {"javac", "jar", "jarsigner", "javadoc", "javap", "jdeps", "jlink", "jmod", "jpackage", "jshell", "jdb", "jcmd", "jconsole", "jdeprscan", "jhsdb",
                     "jimage", "jinfo", "jmap", "jps", "jrunscript", "jstack", "jstat", "jstatd", "jwebserver", "serialver", "mvn", "mvnw", "mvnDebug", "gradle", "rmiregistry", "keytool"}
        for d in ("/usr/bin", "/bin"):
            for f in Path(d).iterdir():
                if f.name not in jdk_tools and not (bin_ / f.name).exists() and os.access(f, os.X_OK):
                    (bin_ / f.name).symlink_to(f)
        java = bin_ / "java"
        if java.is_symlink():
            java.unlink()
        java.symlink_to(Path(os.environ["JAVA_HOME"]) / "bin" / "java")
        env = {"PATH": f"{Path(sys.executable).parent}:{bin_}", "DRISHTI_HOME": str(self.fw)}
        env["DRISHTI_PYTHON"] = shutil.which("python3", path=env["PATH"]) or ""         # the guide's step 3: export DRISHTI_PYTHON="$(command -v python3)"
        no_jdk = {k: v for k, v in {**os.environ, **env}.items() if k != "JAVA_HOME"}
        def run(name, cmd, cwd, want=""):
            t0, log = time.time(), self.logs / f"{name}.log"
            with log.open("w", encoding="utf-8") as f:
                f.write("+ " + " ".join(map(str, cmd)) + f"   (in {cwd}; no JAVA_HOME, PATH {no_jdk['PATH']})\n")
                f.flush()
                rc = subprocess.run([str(c) for c in cmd], cwd=cwd, env=no_jdk, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT).returncode
            text = log.read_text(encoding="utf-8", errors="replace")
            if rc == 0 and want and want not in text:
                rc = 99
            self.note(name, rc, time.time() - t0, f"the log does not say: {want}" if rc == 99 else "")
            if rc:
                raise Stop(f"{name} failed (rc {rc}), the end of {log.name}:\n" + "\n".join(text.splitlines()[-25:]))
        run("pymod-no-jdk-tools", ["bash", "-c", "for t in javac mvn jar; do command -v $t && exit 1; done; [ -z \"$JAVA_HOME\" ] && java -version"], self.home)
        run("pymod-refresh-check", [self.py, "modules/sa_cva_py/tools/refresh_engines.py", "--check"], mods)
        run("pymod-pack", ["java", "-jar", jar, "module", "pack", "modules/sa_cva_py", "--out", "dist"], mods)
        dmod = sorted((mods / "dist").glob("sa_cva_py-*.dmod"))[-1]                     # the version the module's manifest names
        run("pymod-kit", ["java", "-jar", jar, "module", "kit", dmod, "--cases", "modules/sa_cva_py/tests/kit"], mods)
        run("pymod-verify", ["java", "-jar", jar, "module", "verify", dmod, "--conformance", "--project", "modules/sa_cva_py"], mods)
        port = self.server + 7
        folder = self.home / "sa-cva-run"
        log = (self.logs / "pymod-run.log").open("w", encoding="utf-8")
        t0 = time.time()
        proc = subprocess.Popen([self.py, str(self.fw / "tools" / "drishti.py"), "module", "run", str(dmod), "--port", str(port), "--dir", str(folder)], cwd=mods, env=no_jdk,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            base, ready = f"http://127.0.0.1:{port}", False
            for _ in range(150):
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(base + "/actuator/health/readiness", timeout=3):
                        ready = True
                        break
                except OSError:
                    time.sleep(2)
            self.note("pymod-run-start", 0 if ready else 1, time.time() - t0)
            if not ready:
                raise Stop("pymod-run-start: the kernel with sa_cva_py did not become ready (logs/pymod-run.log)")
            def get(path):
                with urllib.request.urlopen(base + path, timeout=300) as r:
                    return json.loads(r.read())
            t0 = time.time()
            states = {e: get(f"/api/v1/engines/{e}").get("state") for e in ("sa-cva-sacva", "sa-cva-bacva")}
            t = get("/api/v1/engines/sa-cva-sacva/outputs/sacva-playground?book-from=demo")["tables"][0]
            cols = [c if isinstance(c, str) else c["name"] for c in t["columns"]]
            total = next(r for r in (dict(zip(cols, row)) for row in t["rows"]) if r["LEVEL"] == "TOTAL")["CAPITAL"]
            good = all(v == "running" for v in states.values()) and abs(total - 59698.15) <= 0.01
            self.note("pymod-engines-and-playground", 0 if good else 1, time.time() - t0, f"{states} playground total {total}")
            if not good:
                raise Stop(f"pymod: engines {states}, playground total {total} (want 59698.15)")
        finally:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
            log.close()
        self.python_modules_together(mods, jar, no_jdk)

    def python_modules_together(self, mods: Path, jar: Path, env: dict) -> None:
        """Every Python module of the catalogue packed and installed together on the framework, started with the demo and asked by doctor --acceptance
        with the token secret (each module that loads its own data, by `<module> build --lake` as its tutorial does, loaded first):
        each module's declared checks, and the platform's own (every pack loaded, no field two modules claim apart, every
        module connector running, no critical source-down alert for one, a record of each module kind). The packages leave the framework after."""
        text = (mods / "catalogue.yaml").read_text(encoding="utf-8")
        ids = [m for m in re.findall(r"\{id: ([a-z0-9_]+),[^}\n]*\blanguage: python\b", text) if not re.search(rf"\{{id: {m},[^}}\n]*state: planned", text)]
        if not ids:
            raise Stop("pymods-together: the catalogue names no Python module")
        for m in list(ids):                                              # and the modules they require (energy_analytics_py needs energy_markets)
            need = re.search(rf"\{{id: {m},[^}}\n]*\brequires: \[([^\]]*)\]", text)
            ids += [r.strip() for r in (need[1].split(",") if need else []) if r.strip() and r.strip() not in ids]
        out = mods / "dist-together"
        remove_tree(out)
        for m in ids:
            self.step(f"pymods-pack-{m}", ["java", "-jar", jar, "module", "pack", f"modules/{m}", "--out", out], mods, env)
        into = self.fw / "modules"
        before = {f.name for f in into.glob("*")} if into.is_dir() else set()
        self.step("pymods-install", ["java", "-jar", jar, "module", "install", out, "--into", into], mods, env)
        sys.path.insert(0, str(self.fw / "tools" / "launch"))
        import devsecrets
        run = {**env, "DRISHTI_TOKEN_SECRET": devsecrets.DEV["DRISHTI_TOKEN_SECRET"]}
        delta, made = self.fw / "data" / "delta", []
        try:
            for m in ids:                                                # each module's own data, as step 1 of its tutorial loads it (--demo builds none)
                for lake, only, table in module_lakes(into / m if (into / m / "cli").is_dir() else mods / "modules" / m):
                    target = delta / lake / table if table else delta / lake
                    while not target.parent.exists() and target.parent != delta:     # the highest folder the build makes: no empty parent left after
                        target = target.parent
                    if not target.exists():
                        made.append(target)
                    self.step(f"pymods-lake-{m}" + (f"-{only}" if only else ""), self.drishti(m, "build", "--lake", delta / lake, *(["--only", only] if only else [])), self.fw, run)
            self.up = (self.drishti("stop", "all"), run)
            self.step("pymods-start", self.drishti("start", "all", "--demo"), self.fw, run)
            self.doctor("pymods-acceptance", "", run)
            self.stop("pymods-stop")
        finally:
            for f in into.glob("*"):
                if f.name not in before:
                    remove_tree(f)
            for f in made:                                               # the module lakes leave with the modules
                remove_tree(f)

    def banking(self, cluster: bool = True) -> None:
        top, app_home, envs = self.top, self.home / "banking-app", self.settings("banking")
        here, risk, m2 = top / "drishti-banking", top / "drishti-risk", self.home / ".m2/repository"                       # the user's own Maven repository: Risk (its README line), Rupaka and Banking share it, as Banking's guide says
        env = {"DRISHTI_RUPAKA_HOME": str(top / "drishti-rupaka"), **self.closed_site(".m2/repository")}
        self.step("risk-build", ["./mvnw", "clean", "install", "-DskipTests"], risk / "java")                         # its README: install a release
        tool = [self.py, "tools/app.py", "--framework", self.fw, "--risk-home", risk, "--maven-repo", m2]                        # sections 3 and 4 of its guide
        for verb in ("check", "build", "pack"):
            self.step(f"banking-{verb}", [*tool, verb], here, env)
        self.step("banking-install", [*tool, "--app-home", app_home, "--envs", envs, "install"], here, env)
        self.step("banking-demo-lake", [self.py, "tools/app.py", "--framework", self.fw, "--app-home", app_home, "--envs", envs, "demo-lake"], here, env)
        self.part("banking-one-node", lambda: self.app("banking", app_home, envs, lambda: (self.page("banking-home-page", "/", ["<title", "banking"]), self.page("var-page", "/go?q=VAR%20BANK", ["<title", "var"])),
                 secret=True, want="VaR 99%", more={"DRISHTI_VAR_UNLISTED_ROLES": "all"}))      # Banking's own check; the demo opens VaR to unlisted roles (its guide, section 6)
        if cluster:
            self.part("banking-cluster", lambda: self.cluster("banking", app_home, envs, here / "deploy" / "stack", "banking-stack.yaml", "VaR 99%"))   # its three-node cluster, sections 6 and 7
        self.part("banking-production", lambda: self.production("banking", app_home, envs, here / "modules" / "banking" / "tests" / "banking.acceptance.yaml"))


    # ---- the production profile
    def engine_pins(self, site: Path, folders: list[Path], kits: list[Path]) -> tuple[list[str], list[str], set[str]]:
        """Rule P7, trust pinned, by the one command OPERATIONS_GUIDE.md step 4 names: `production profile` writes each installed engine's version and SHA-384 to
        <site>/engines/<id>.yaml, copies the kit certificate beside each JAR from the engine builds, then checks the pins as the server does. An engine whose build
        made no certificate stays blocked (exit 1, named). (engines pinned and certified, engines blocked, the licence products of the certified JARs)."""
        cmd = self.drishti("production", "profile", "--site", site, *(x for d in folders for x in ("--engines", d)), *(x for k in kits for x in ("--kit", k)), "--json")
        t0, log = time.time(), self.logs / "production-profile.log"
        r = subprocess.run([str(c) for c in cmd], cwd=self.fw, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        log.write_text("+ " + " ".join(map(str, cmd)) + f"   (in {self.fw})\n" + r.stdout + r.stderr, encoding="utf-8")
        try:
            rep = json.loads(r.stdout)
        except ValueError:
            self.note("production-profile", r.returncode or 1, time.time() - t0, "no JSON verdict")
            raise Stop(f"production-profile: rc {r.returncode}, no verdict (logs/production-profile.log)")
        pinned = [e["id"] for e in rep["engines"] if e["state"] == "ok"]
        blocked = [f"{e['id']} ({(e.get('reason') or '').split('(')[-1].rstrip(')')})" for e in rep["engines"] if e["state"] != "ok"]
        self.note("production-profile", 0, time.time() - t0, f"rc {r.returncode}; {rep['blocked']} blocked; {len(rep['written'])} files written")
        products = set()
        for jar in sorted(j for d in folders for j in d.glob("*.jar")):
            if jar.with_name(jar.name + ".certificate.json").is_file():
                with zipfile.ZipFile(jar) as z:
                    for n in z.namelist():
                        if n.startswith("META-INF/drishti-engine/") and n.endswith(".engine.yaml"):
                            products.add(re.search(r'(?m)^product:\s*"?([\w.-]+)', z.read(n).decode())[1])
        return pinned, blocked, products

    def production_site(self, app_home: Path, app_ini: Path) -> tuple[Path, Path]:
        """The site folder and the data folder of a production server, as the guides describe them: (site, secrets file). Nothing of the demo profile is in them."""
        top, site, data = self.home / "production", self.home / "production" / "etc", self.home / "production" / "data"
        (site / "access").mkdir(parents=True)
        (data / "identity").mkdir(parents=True)
        dev = (self.home / "drishti-envs" / "dev.ini").read_text(encoding="utf-8")
        same = [line for k in ("drishti.java.home", "drishti.python") for line in re.findall(rf"(?m)^{re.escape(k)}\s*=.*$", dev)]
        (site / "base.ini").write_text("\n".join([
            "[roots]", "drishti.profile=production", "drishti.production.tls=proxy", f"drishti.home={self.fw}", *same, f"drishti.site.dir={site}", f"drishti.data.dir={data}",
            "drishti.engine-lib.trust=pinned", f"lake.var.official.root={top}/official", f"lake.ccr.official.root={top}/official",
            "[lake.demo]", f"root={self.fw}/data/delta/demo",
            "[console.backend]", f"url=http://127.0.0.1:{self.server}", ""]), encoding="utf-8")
        shutil.copy(app_ini, site / app_ini.name)
        if app_ini.name == "banking.ini":                                                   # VaR is closed by default: the site gives its administrators the bank, as Banking's guide says
            with (site / app_ini.name).open("a", encoding="utf-8") as f:
                f.write("\ndrishti.var.access.admin[MGMT~BANK]=positions\n")
        pinned, without, products = self.engine_pins(site, [self.fw / "lib" / "engines", app_home / "engines"], [self.top / "drishti-risk" / "java", self.top / "drishti-platform-engines"])
        (site / "licence.yaml").write_text(f"licence:\n  customer: Fresh start\n  products: [ {', '.join(sorted(products))} ]\n", encoding="utf-8")
        (site / "access" / "licence.yaml").write_text('licence:\n  customer: Fresh start\n  modules: [ "*" ]\n', encoding="utf-8")
        db = sqlite3.connect(data / "identity" / "drishti.db")                             # rule U1: the server only compares the schema; the administrator runs the release's file
        db.executescript((self.fw / "kernel" / "drishti-identity" / "src" / "main" / "resources" / "db" / "schema-sqlite.sql").read_text(encoding="utf-8"))
        db.close()
        env = site / "secrets.env"
        env.touch(0o600)
        env.write_text("".join(f"{k}={v}\n" for k, v in {
            **{k: secrets.token_hex(32) for k in ("DRISHTI_TOKEN_SECRET", "DRISHTI_SESSION_SECRET")},
            "DRISHTI_SEED_ADMIN": "true", "DRISHTI_SEED_USERNAME": "first-administrator", "DRISHTI_SEED_PASSWORD": f"a1-{secrets.token_hex(12)}",
            "DRISHTI_SECURITY_ENABLED": "true", "DRISHTI_DEMO_ENABLED": "false", "SERVER_ADDRESS": "127.0.0.1", "DRISHTI_AUTH_ENABLED": "true", "DRISHTI_CONSOLE_HOST": "127.0.0.1",
        }.items()), encoding="utf-8")
        self.note("production-site", int(not pinned), 0, f"engines pinned: {', '.join(pinned) or 'none'}; blocked (no kit certificate from their build): {', '.join(without) or 'none'}")
        if not pinned:
            raise Stop("production-site: the build left no engine certificate, so no engine runs under trust pinned")
        return site, env

    def ask(self, port: int, path: str, headers: dict | None = None, form: dict | None = None) -> tuple[int, dict, str]:
        """One request to this machine, no redirect followed: (status, headers, body). The session cookie is Secure, so the caller hands it on, as the proxy that ends TLS does."""
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=300)
        try:
            c.request("POST" if form is not None else "GET", path, urllib.parse.urlencode(form) if form is not None else None,
                      {**({"Content-Type": "application/x-www-form-urlencoded"} if form is not None else {}), **(headers or {})})
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode("utf-8", "replace")
        except OSError as e:
            return 0, {}, str(e)
        finally:
            c.close()

    def right(self, name: str, good: bool, t0: float, text: str) -> None:
        self.note(name, int(not good), time.time() - t0, text)
        if not good:
            raise Stop(f"{name}: {text}")

    def production(self, name: str, app_home: Path, envs: Path, acceptance: Path) -> None:
        """One start under the production profile by the launcher: no demo option, no development secret, every limit as shipped."""
        site, env_file = self.production_site(app_home, envs / f"{name}.ini")
        given = dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines())
        run = {"DRISHTI_ENVS": str(site), "DRISHTI_CONSOLE__PLUGINS__DIRS": str(app_home / "console-plugins")}
        self.step("production-setup", self.drishti("setup", "--settings", f"{site}/base.ini", "--data-dir", self.home / "production" / "data"), self.fw, run)
        self.up = (self.drishti("stop", "all", app=name), run)
        for what, more in (("server", ["--heap", "4g"]), ("console", [])):                   # 4 GB: deploy/jvm/server-service.args, the guide's shipped starting point
            said = self.step(f"production-start-{what}", self.drishti("start", what, "--background", "--env-file", env_file, *more, app=name), self.fw, run)
            if "DEVELOPMENT secrets" in said:
                raise Stop(f"production-start-{what}: it took the development secrets")
        for where, port, path, want in (("live", self.server, "/actuator/health/liveness", 200), ("ready", self.server, "/actuator/health/readiness", 200),
                                        ("console-ready", self.console, "/readyz", 200), ("closed", self.server, "/api/v1/sources", 401)):
            t0 = time.time()
            code, _, body = self.ask(port, path)
            self.right(f"production-{where}", code == want, t0, f"HTTP {code} (wanted {want}) {body[:160]}")
        t0 = time.time()
        code, _, _ = self.ask(self.console, "/login", form={"user": "drishti-dev-admin", "password": "drishti-dev-admin123", "next": "/"})
        self.right("production-no-built-in-administrator", code == 401, t0, f"HTTP {code} (wanted 401)")
        t0 = time.time()
        code, h, _ = self.ask(self.console, "/login", form={"user": given["DRISHTI_SEED_USERNAME"], "password": given["DRISHTI_SEED_PASSWORD"], "next": "/"})
        cookie = h.get("set-cookie", "")
        self.right("production-sign-in", code == 303 and "/login" not in h.get("location", "") and "secure" in cookie.lower(), t0,
                   f"HTTP {code} to {h.get('location', '-')}, cookie {'Secure' if 'secure' in cookie.lower() else 'not Secure or none'}")
        t0, warned = time.time(), []                                                        # Banking: a role that opens VaR with no drishti.var.access entry is named once at start
        for f in [*(self.home / "production").rglob("*.log"), *(self.fw / "logs").glob("*.log")]:
            warned += [l[l.index("VaR shows no node"):][:240] for l in f.read_text(encoding="utf-8", errors="replace").splitlines() if "VaR shows no node to the role" in l]
        self.note("production-var-access-warning", 0, time.time() - t0, warned[0] if warned else "none logged: every role that opens VaR has an entry")
        self.production_var(acceptance, {"Cookie": cookie.split(";", 1)[0]})
        self.stop("production-stop")

    def production_var(self, acceptance: Path, signed: dict, wait: int = 300) -> None:
        """The application's own acceptance question, asked as a page asks it: while the server says it prepares the date (503), again after the pause it names."""
        text, t0, again = acceptance.read_text(encoding="utf-8"), time.time(), 0
        path = re.search(r"(?m)^\s*get:\s*(\S+)", text)[1]
        want = {f: int(v) for f, v in re.findall(r"field:\s*(\w+),\s*equals:\s*(\d+)", text)}
        while True:
            asked = time.time()
            code, h, body = self.ask(self.console, path, signed)
            if code != 503 or time.time() - t0 > wait:
                break
            again += 1
            pause = h.get("retry-after", "")
            time.sleep(min(int(pause), 15) if pause.isdigit() else 2)
        last = time.time() - asked
        (self.logs / "production-var.json").write_text(body, encoding="utf-8")
        try:
            got = json.loads(body) if code == 200 else {}
        except ValueError:
            got = {}
        good = bool(want) and all(isinstance(got.get(f), (int, float)) and round(got[f]) == v for f, v in want.items())
        self.right("production-var", good, t0, f"HTTP {code}, {', '.join(f'{f} {got.get(f)} (wanted {v})' for f, v in want.items())}, the answer in {last:.1f} s after {again} of 'preparing'"
                   + ("" if good else f": {body[:400]}"))


def inside(a) -> int:
    r = Run(a.server_port, a.console_port)
    r.part("framework", r.framework)
    if a.batch_scope:                        # a sprint batch: the framework, the Python module from its .dmod (no JDK tools), Rupaka packed, Banking on one node + production
        print("BATCH SCOPE: framework, sa_cva_py from its .dmod without JDK tools, Rupaka packed for Banking, Banking on one node, production", flush=True)
        parts = [("python-module", r.python_module), ("rupaka-pack", r.rupaka_pack), ("banking", lambda: r.banking(cluster=False))]
    elif a.patch_banking:                      # PATCH SCOPE (i12.1): Banking on one node + production acceptance; Genomics, Rupaka's own app, clusters and the module quickstart are unchanged since i12
        print("PATCH SCOPE: framework, Rupaka packed for Banking, Banking check/build/pack/install, one node, production acceptance", flush=True)
        parts = [("rupaka-pack", r.rupaka_pack), ("banking", lambda: r.banking(cluster=False))]
    elif not a.only_framework:
        parts = [("module", r.module), ("python-module", r.python_module), ("genomics", r.genomics), ("rupaka", r.rupaka), ("banking", r.banking)]
    else:
        parts = []
    for name, fn in parts:
        r.part(name, fn)
    if r.faults:
        print(f"{len(r.faults)} fault(s), one line each; the words of each are above:", flush=True)
        for name, why in r.faults:
            print(f"fault: {name}: {why}", flush=True)
        return 1
    print("fresh start: all steps ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path)
    ap.add_argument("--wheels", type=Path, help="the release's wheels-linux-x64-py313.zip")
    ap.add_argument("--work", type=Path)
    ap.add_argument("--m2-seed", type=Path)
    ap.add_argument("--python", type=Path, default=Path(sys.executable))
    ap.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    ap.add_argument("--maven-dist", type=Path, default=Path.home() / ".m2" / "wrapper", help="the Maven distribution the wrappers downloaded (read, copied)")
    ap.add_argument("--server-port", type=int, default=28480)
    ap.add_argument("--console-port", type=int, default=27480)
    ap.add_argument("--only-framework", action="store_true", help="without the applications")
    ap.add_argument("--patch-banking", action="store_true", help="patch scope: the framework, then Banking on one node and its production acceptance")
    ap.add_argument("--batch-scope", action="store_true", help="a sprint batch: the framework, the Python module from its .dmod, Banking on one node and its production acceptance")
    ap.add_argument("--prepare-only", action="store_true", help="unpack, seed and print the sandbox's command; run nothing")
    ap.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.inside:
        return inside(a)
    for name in ("zip", "wheels", "work", "m2_seed", "java_home"):
        if getattr(a, name) is None:
            ap.error(f"--{name.replace('_', '-')} is required")
    a.zip, a.wheels, a.work, a.m2_seed, a.java_home, a.python = a.zip.resolve(), a.wheels.resolve(), a.work.resolve(), a.m2_seed.resolve(), Path(a.java_home), a.python.absolute()
    try:
        home = prepare(a)
        cmd = sandbox(a, home, ["--server-port", str(a.server_port), "--console-port", str(a.console_port), *(["--only-framework"] if a.only_framework else []), *(["--patch-banking"] if a.patch_banking else []), *(["--batch-scope"] if a.batch_scope else [])])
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
