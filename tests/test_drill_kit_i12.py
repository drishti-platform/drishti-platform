# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The release drill's preflight, side parts, evidence check and release script, offline: fake checkouts, fake repositories with a local bare origin, no build and no server."""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "drill"))
import evidence_check  # noqa: E402
import platform_lib as pl  # noqa: E402
import preflight  # noqa: E402


def git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=develop", *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


# ---------------------------------------------------------------------------------------------------------------- evidence
FAKE_ENV = {"PATH": "/usr/bin", "HOME": "/home/x", "USER": "x", "SHELL": "/bin/bash", "LANG": "C"}


def test_evidence_refuses_launch_records_environments_and_secrets_and_never_prints_the_value(tmp_path, capsys):
    token = "ghp_" + "a1B2" * 9
    (tmp_path / "leg.log").write_text("PATH is set\nall green, HOME=/home/x\n")
    (tmp_path / "tool.py").write_text("env = {'PATH': 'a', 'HOME': 'b', 'USER': 'c', 'SHELL': 'd'}")       # source that sets an environment is no record of one
    assert evidence_check.main([str(tmp_path)]) == 0
    (tmp_path / "engine-1.cmd.json").write_text("{}")
    (tmp_path / "state.json").write_text(json.dumps({"env": FAKE_ENV}))
    (tmp_path / "dump.txt").write_text("\n".join(f"{k}={v}" for k, v in FAKE_ENV.items()))
    (tmp_path / "curl.log").write_text(f"seen {token}")
    capsys.readouterr()
    assert evidence_check.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert all(n in out for n in ("engine-1.cmd.json", "state.json", "dump.txt", "curl.log")) and "leg.log" not in out and "tool.py" not in out and token not in out and "/home/x" not in out


def test_evidence_reads_a_zip_inside_a_zip_and_a_missing_path_is_a_finding(tmp_path):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("a/server.cmd.json", "{}")
    with zipfile.ZipFile(tmp_path / "o.zip", "w") as z:
        z.writestr("in.zip", inner.getvalue())
    assert any("in.zip!a/server.cmd.json" in x for x in evidence_check.check(tmp_path / "o.zip"))
    assert evidence_check.main([str(tmp_path / "nothing")]) == 1


# --------------------------------------------------------------------------------------------------------------- preflight
def site(tmp_path, **more):
    f = tmp_path / "site.env"
    f.write_text("".join(f"{k}={v}\n" for k, v in {"DRILL_BENCH_ROOT": tmp_path / "b", "DRILL_LANES_ROOT": tmp_path / "lanes", "DRILL_PLATFORM_ROOT": tmp_path / "p", "DRISHTI_PYTHON": sys.executable,
                 "DRILL_APP1_HOME": "/x/a1", "DRILL_APP2_HOME": "/x/a2", "DRILL_APP2_ENGINE_BUILD": "/x/t", **more}.items()), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_"))}
    return {**env, "DRILL_SITE_ENV": str(f), "HOME": str(tmp_path), "TMPDIR": str(tmp_path)}


def tree(root: Path) -> Path:
    for r in preflight.CHECKOUTS:
        (root / r / "java").mkdir(parents=True)
        (root / r / "java" / "pom.xml").write_text("<project><version>1.0.0</version><properties><java.version>25</java.version></properties></project>")
    (root / preflight.ENGINES_LINK).symlink_to("drishti-engines")
    fw = root / "drishti"
    (fw / "tools").mkdir()
    (fw / "tools" / "drishti.py").write_text("")
    (fw / "tools" / "testenv.py").write_text("KEEP = {'DRISHTI_MINIO_BIN'}\ndef is_harness(n): return n in KEEP or n.endswith('_HOME')\n")
    (fw / "lib" / "wheels").mkdir(parents=True)
    for p, stem in (("api-wheel.pin", "drishti_client"), ("lake-wheel.pin", "drishti_lake")):
        (fw / "lib" / "wheels" / f"{stem}-1.0.0-py3-none-any.whl").write_bytes(stem.encode())
        (fw / "lib" / p).write_text(f"# pin\nversion=1.0.0\nsha256={hashlib.sha256(stem.encode()).hexdigest()}\n")
    (root / "drishti-elements" / "tools").mkdir()
    (root / "drishti-elements" / "tools" / "run_tests.py").write_text("")
    rec = root / "drishti-risk" / "tck" / "recorded" / "ccr"
    rec.mkdir(parents=True)
    (rec / "recorder-2026-09-30.yaml").write_text("x")
    (root / "drishti-banking" / "tools").mkdir()
    (root / "drishti-banking" / "tools" / "drill.py").write_text("'-Ddrishti.risk.jars=' + x")
    (root / "drishti-modules" / "modules" / "sa_ccr_py").mkdir(parents=True)
    (root / "drishti-modules" / "modules" / "sa_ccr_py" / "module.yaml").write_text("id: sa_ccr_py\n")
    return root


def test_preflight_names_each_missing_thing_in_its_own_line(tmp_path):
    if not Path("/usr/lib/jvm/java-25-openjdk-amd64/bin/java").is_file():
        pytest.skip("no JDK 25 at the drill's default place")
    minio = tmp_path / "minio"
    minio.write_text("#!/bin/sh\n")
    minio.chmod(0o755)
    root = tree(tmp_path / "src")
    env, why = preflight.load_env("t1", site(tmp_path, DRISHTI_MINIO_BIN=minio, DRILL_OWNER_DIR="none"))
    assert env, why

    def bad():
        return {n for n, ok, _ in preflight.env_rows(env, root) if not ok}
    assert bad() - {"DRISHTI_PYTHON"} == set()                                                # (the interpreter running these tests may have no browser packages)
    (root / preflight.ENGINES_LINK).unlink()
    (root / "drishti" / "lib" / "wheels" / "drishti_client-1.0.0-py3-none-any.whl").write_bytes(b"other")
    (root / "drishti" / "tools" / "testenv.py").write_text("def is_harness(n): return n.endswith('_HOME')\n")
    (root / "drishti-banking" / "tools" / "drill.py").write_text("")
    (root / "drishti-risk" / "java" / "pom.xml").unlink()
    (root / "drishti-lake" / "java" / "pom.xml").write_text("<java.version>26</java.version>")
    minio.chmod(0o644)
    (root / "drishti-modules" / "modules" / "sa_ccr_py" / "module.yaml").unlink()
    assert bad() >= {f"{preflight.ENGINES_LINK} beside drishti", "drishti_client wheel", "names the framework's drill keeps", "-Ddrishti.risk.jars", "DRISHTI_RISK_HOME", "JAVA_HOME", "DRISHTI_MINIO_BIN",
                     "DRISHTI_MODULES_HOME"}
    assert {n for n, ok, _ in preflight.built_rows(env, root) if not ok} == {"Risk engine JARs", "platform engine JARs", "Genomics engine build"}


NS = 'xmlns="http://maven.apache.org/POM/4.0.0"'
OURS = "com.ash.drishtiplatform"


def pom(f: Path, group: str, name: str, version: str, more: str = "") -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"<project {NS}><groupId>{OURS}.{group}</groupId><artifactId>{name}</artifactId><version>{version}</version>{more}</project>")


def test_preflight_names_an_older_version_of_ours_in_a_pom_and_a_parent_nobody_makes(tmp_path):
    m2 = tmp_path / "m2"
    pom(tmp_path / "drishti-tools/java/pom.xml", "tools", "tools-bom", "1.3.0")
    pom(tmp_path / "drishti-rachana/java/pom.xml", "rachana", "rachana-parent", "1.10.0", "<modules><module>rachana-api</module></modules>")
    pom(tmp_path / "drishti-rachana/java/rachana-api/pom.xml", "rachana", "rachana-api", "1.10.0")
    dep = "<properties><r.version>{}</r.version></properties><dependencies><dependency><groupId>" + OURS + ".rachana</groupId><artifactId>rachana-api</artifactId><version>${{r.version}}</version></dependency></dependencies>"
    pom(tmp_path / "drishti-lake/java/pom.xml", "lake", "lake-parent", "0.11.0", dep.format("1.10.0"))
    pom(tmp_path / "drishti-lake/java/not-built/pom.xml", "lake", "x", "0.11.0", dep.format("1.0.0"))               # no build reaches it: not judged

    def rows():
        return {n: (ok, d) for n, ok, d in preflight.m2_rows({"DRISHTI_LOCAL_MAVEN_REPO": str(m2)}, tmp_path)}
    got = rows()
    assert got["our versions in the poms"][0] and got["parent poms from outside their checkout"][0]
    assert not got["tools-bom 1.3.0 in the drill m2"][0] and not got["rachana-api 1.10.0 in the drill m2"][0] and not got["Rachana's JavaScript (dist)"][0]
    for f in ("tools/tools-bom/1.3.0/tools-bom-1.3.0.pom", "rachana/rachana-api/1.10.0/rachana-api-1.10.0.jar", "rachana/rachana-parent/1.10.0/rachana-parent-1.10.0.pom"):
        (m2 / "com/ash/drishtiplatform" / f).parent.mkdir(parents=True)
        (m2 / "com/ash/drishtiplatform" / f).write_text("x")
    (tmp_path / "drishti-rachana/js/packages/rachana/dist").mkdir(parents=True)
    (tmp_path / "drishti-rachana/js/packages/rachana/dist/rachana.js").write_text("x")
    assert all(ok for ok, _ in rows().values()), rows()
    pom(tmp_path / "drishti-lake/java/pom.xml", "lake", "lake-parent", "0.11.0", dep.format("1.8.0"))
    (tmp_path / "drishti-rupaka").mkdir()
    (tmp_path / "drishti-rupaka/pom.xml").write_text(f"<project {NS}><parent><groupId>{OURS}.framework</groupId><artifactId>drishti-parent</artifactId><version>2.9.11.i12</version><relativePath/></parent><artifactId>r</artifactId></project>")
    got = rows()
    assert not got["our versions in the poms"][0] and "rachana-api 1.8.0 (the checkout makes 1.10.0)" in got["our versions in the poms"][1]
    assert not got["parent poms from outside their checkout"][0] and "drishti-parent 2.9.11.i12 for drishti-rupaka/pom.xml" in got["parent poms from outside their checkout"][1]


def test_preflight_asserts_that_our_packages_come_from_the_pinned_wheels_and_bare_python3_is_the_test_interpreter(tmp_path):
    wheels = tmp_path / "drishti/lib/wheels"
    wheels.mkdir(parents=True)
    for p, stem, module in (("lake-wheel.pin", "drishti_lake", "drishti_lake"), ("api-wheel.pin", "drishti_client", "drishti_sdk")):
        (tmp_path / "drishti/lib" / p).write_text("version=2.0.0\n")
        with zipfile.ZipFile(wheels / f"{stem}-2.0.0-py3-none-any.whl", "w") as z:
            z.writestr(f"{module}/__init__.py", "")
            z.writestr(f"{stem}-2.0.0.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {stem}\nVersion: 2.0.0\n")
    old = tmp_path / "old" / "drishti_lake"                                                  # a copy that stands before the wheel, as an installed one could
    old.mkdir(parents=True)
    (old / "__init__.py").write_text("")
    shim = tmp_path / "bin" / "python3"
    shim.parent.mkdir()
    shim.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n')
    shim.chmod(0o755)
    path = [str(wheels / f"{s}-2.0.0-py3-none-any.whl") for s in ("drishti_lake", "drishti_client")]

    def rows(pythonpath, path_var):
        env = {"DRISHTI_PYTHON": sys.executable, "PYTHONPATH": os.pathsep.join(pythonpath), "PATH": path_var, "HOME": str(tmp_path)}
        return {n: (ok, d) for n, ok, d in preflight.python_rows(env, tmp_path)}
    good = rows(path, f"{shim.parent}:/usr/bin:/bin")
    assert all(ok for ok, _ in good.values()), good
    assert good["import drishti_lake"][1].startswith(f"2.0.0 from {path[0]}")
    bad = rows([str(old.parent), path[0]], str(tmp_path / "empty"))
    assert not bad["import drishti_sdk"][0]
    assert not bad["import drishti_lake"][0] and "not from the pinned wheel" in bad["import drishti_lake"][1] and not bad["python3 on the legs' PATH imports pytest and pyarrow"][0]


def test_preflight_judges_the_installed_copies_by_version_and_by_every_file(tmp_path):
    site_packages, wheels = tmp_path / "sp", tmp_path / "drishti/lib/wheels"
    wheels.mkdir(parents=True)
    for p, stem in (("lake-wheel.pin", "drishti_lake"), ("api-wheel.pin", "drishti_client")):
        w = wheels / f"{stem}-2.0.0-py3-none-any.whl"
        with zipfile.ZipFile(w, "w") as z:
            z.writestr(f"{stem}/__init__.py", "X = 1\n")
            z.writestr(f"{stem}-2.0.0.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {stem}\nVersion: 2.0.0\n")
            z.writestr(f"{stem}-2.0.0.dist-info/RECORD", f"{stem}/__init__.py,,\n{stem}-2.0.0.dist-info/METADATA,,\n")
        (tmp_path / "drishti/lib" / p).write_text(f"version=2.0.0\nsha256={hashlib.sha256(w.read_bytes()).hexdigest()}\n")
        with zipfile.ZipFile(w) as z:
            z.extractall(site_packages)
    py = tmp_path / "python"                                                                 # an interpreter that has the copies installed: they stand first in its own path
    py.write_text(f"#!/bin/sh\nPYTHONPATH={site_packages} exec {sys.executable} \"$@\"\n")
    py.chmod(0o755)
    env = {"DRISHTI_PYTHON": str(py), "PATH": os.environ["PATH"]}

    def rows():
        return {n: (ok, d) for n, ok, d in preflight.installed_rows(env, tmp_path)}
    assert all(ok for ok, _ in rows().values()), rows()
    (site_packages / "drishti_lake/__init__.py").write_text("X = 2\n")
    assert not rows()["installed drishti_lake"][0] and "drishti_lake/__init__.py" in rows()["installed drishti_lake"][1] and rows()["installed drishti_client"][0]
    meta = site_packages / "drishti_client-2.0.0.dist-info/METADATA"
    meta.write_text(meta.read_text().replace("2.0.0", "1.9.0"))
    assert not rows()["installed drishti_client"][0] and "1.9.0" in rows()["installed drishti_client"][1]


def test_preflight_judges_the_console_process_by_the_wheel_or_by_equal_files(tmp_path):
    fw, api = tmp_path / "drishti", tmp_path / "drishti-api"
    for d in (fw / "tools", fw / "lib/wheels", fw / "drishti-console/core", api / "python/drishti_sdk"):
        d.mkdir(parents=True)
    for f in ("lake-wheel.pin", "api-wheel.pin"):
        (fw / "lib" / f).write_text("version=2.0.0\n")
    with zipfile.ZipFile(fw / "lib/wheels/drishti_client-2.0.0-py3-none-any.whl", "w") as z:
        z.writestr("drishti_sdk/__init__.py", "X = 1\n")
    (api / "python/drishti_sdk/__init__.py").write_text("X = 1\n")
    (fw / "tools/sdkwheel.py").write_text("import os, sys\nh = os.environ.get('DRISHTI_API_HOME')\nsys.path.insert(0, h + '/python' if h else os.path.abspath('lib/wheels/drishti_client-2.0.0-py3-none-any.whl'))\n")
    env = {"DRISHTI_PYTHON": sys.executable, "PATH": os.environ["PATH"], "PYTHONPATH": "/the/wheels"}
    ok, why = preflight.console_row(env, tmp_path)[1:]
    assert ok and "(the pinned wheel)" in why, why
    env["DRISHTI_API_HOME"] = str(api)
    ok, why = preflight.console_row(env, tmp_path)[1:]
    assert ok and "byte for byte" in why and "no console file imports it" in why, why
    (api / "python/drishti_sdk/__init__.py").write_text("X = 2\n")
    assert not preflight.console_row(env, tmp_path)[1]
    (api / "python/drishti_sdk/__init__.py").write_text("X = 1\n")
    (fw / "drishti-console/core/x.py").write_text("from drishti_lake import read\n")
    ok, why = preflight.console_row(env, tmp_path)[1:]
    assert not ok and "core/x.py imports drishti_lake" in why


def test_the_legs_get_both_pinned_wheels_first_on_the_path(tmp_path):
    root = tree(tmp_path / "lanes" / "drill-t1")
    env, why = preflight.load_env("t1", site(tmp_path, PYTHONPATH="/callers/own"))
    assert env, why
    got = env["PYTHONPATH"].split(":")
    assert got[:2] == [str(root / "drishti/lib/wheels/drishti_lake-1.0.0-py3-none-any.whl"), str(root / "drishti/lib/wheels/drishti_client-1.0.0-py3-none-any.whl")] and got[-1] == "/callers/own"


def test_preflight_stops_on_a_busy_port_and_the_owners_stack_only_at_the_start(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight, "listening", lambda: {18900, 18480})
    monkeypatch.setattr(preflight, "mem_gb", lambda: 30.0)
    rows = {n: (ok, d) for n, ok, d in preflight.machine_rows({"DRILL_BENCH_ROOT": str(tmp_path)}, start=False)}
    assert rows["drill ports free"][0] is False and "18900" in rows["drill ports free"][1] and "owner's stack down" not in rows and rows["memory"][0]
    rows = {n: (ok, d) for n, ok, d in preflight.machine_rows({"DRILL_BENCH_ROOT": str(tmp_path)}, start=True)}
    assert rows["owner's stack down"][0] is False and rows["memory"][0] is False


def test_preflight_without_a_site_file_is_one_line_and_exit_1():
    env = {k: v for k, v in os.environ.items() if not k.startswith("DRILL_")}
    r = subprocess.run([sys.executable, str(ROOT / "drill" / "preflight.py"), "--release", "t1"], capture_output=True, text=True, env=env)
    assert r.returncode == 1 and "FAIL drill environment" in r.stdout and "STOP: 1 line" in r.stdout


def test_the_owners_folder_is_neither_named_nor_open(tmp_path):
    e = site(tmp_path)
    env, root = preflight.load_env("t1", e)[0], tmp_path / "src"
    row = lambda x: next(r for r in preflight.env_rows(x, root) if r[0] == "the owner's folder")
    owner = str(tmp_path / "home" / "installed")
    env["DRILL_OWNER_DIR"] = owner
    assert row(env)[1] and not row({**env, "DRILL_OWNER_DIR": ""})[1]
    bad = row({**env, "DRISHTI_API_HOME": owner + "/drishti-api"})
    assert not bad[1] and "DRISHTI_API_HOME" in bad[2]
    assert "IdeaProjects/drishti-platform" not in "".join(f.read_text(encoding="utf-8") for f in (ROOT / "drill" / "legs").glob("*.sh"))
    (tmp_path / "home" / "installed" / "drishti").mkdir(parents=True)
    run = lambda: subprocess.run(["bash", str(ROOT / "drill" / "parallel.sh"), "--release", "t1"], capture_output=True, text=True, timeout=120,
                                 env={**e, "HOME": str(tmp_path / "home"), "DRILL_LOG_DIR": ""} | {"DRILL_PREFLIGHT": "1", "DRILL_OWNER_DIR": owner})
    r = run()
    assert r.returncode == 3 and "is open to this run" in r.stderr, r.stdout + r.stderr


def test_maven_is_offline_in_the_gate_and_in_every_leg_unless_the_caller_says_otherwise(tmp_path):
    e = site(tmp_path)
    e.pop("MAVEN_ARGS", None)
    SDK = "-Daether.offline.protocols=file"      # without it offline Maven refuses the SDK's own repository, a folder on this machine
    assert preflight.load_env("t1", e)[0]["MAVEN_ARGS"] == "-o " + SDK and preflight.load_env("t1", {**e, "MAVEN_ARGS": "-q"})[0]["MAVEN_ARGS"] == "-q " + SDK
    r = subprocess.run(["bash", str(ROOT / "drill" / "heavy.sh"), "bash", "-c", "echo args=$MAVEN_ARGS"], capture_output=True, text=True,
                       env={**e, "HEAVY_HOME": str(tmp_path / "slots"), "HEAVY_MIN_FREE_GB": "0", "HEAVY_STOP_FREE_GB": "0", "HEAVY_DURING_DRILL": "1"})   # its own slots: never waits for a drill unit of this machine
    assert "args=-o" in r.stdout, r.stdout + r.stderr


def drillkit(root: Path, busy=(), jvms=()) -> None:
    """A stand-in for the framework's pre-flight with the functions preflight.py calls."""
    k = root / "drishti/tools/drillkit"
    k.mkdir(parents=True)
    (k / "drill_monitor.py").write_text(f"def processes_full(): return {{{os.getpid()}: (1, 'mvn lane job')}}\ndef owner_stack(ports): return [], 0.0\n")
    (k / "drill_preflight.py").write_text(f"import os, re\nIGNORED_JVMS = re.compile('idea', re.I)\nHEAVY_LOCKS = '~/.cache/drishti-lanes/locks'\nOWNER_PORTS = ()\ndef own_tree(p, i): return {{i}}\ndef unit_pids(i): return {{i}}\n"
                                          f"def heavy_busy(own=None): return {list(busy)!r}\ndef foreign_jvms(p, o, m):\n    a = os.environ.get('DRILL_ALLOW_JVM_RE')\n"
                                          f"    return [x for x in {list(jvms)!r} if not (a and re.search(a, x[1])) and not IGNORED_JVMS.search(x[1])]\n")


def test_preflight_at_the_start_names_a_held_slot_a_ticket_and_a_foreign_jvm_and_passes_without_them(tmp_path):
    root, env = tmp_path / "r", {"HOME": str(tmp_path), "PATH": os.environ["PATH"]}
    (tmp_path / "quiet").mkdir()
    drillkit(root, ["heavy-2"], [(77, "java -jar /home/x/IdeaProjects/other-app.jar"), (78, "/opt/idea-IU-263/jbr/bin/java -Xmx4g"), (79, "/x/JetBrains/Toolbox/java")])
    q = tmp_path / ".cache/drishti-lanes/queue"
    q.mkdir(parents=True)
    (q / f"5-1-{os.getpid()}").write_text("x")                                               # this process is in the stand-in's process list and is not the child's own
    got = {n: (ok, d) for n, ok, d in preflight.quiet_rows(env, root)}
    assert list(got) == ["no heavy slot held", "no ticket queued", "no foreign JVM"]
    assert not got["no heavy slot held"][0] and "heavy-2" in got["no heavy slot held"][1] and not got["no foreign JVM"][0] and "pid 77" in got["no foreign JVM"][1]
    assert "pid 78" not in got["no foreign JVM"][1] and "pid 79" not in got["no foreign JVM"][1]                  # an IDE is none; a path under IdeaProjects is
    assert {n: ok for n, ok, _ in preflight.quiet_rows({**env, "DRILL_ALLOW_JVM_RE": r"/IdeaProjects/other-app\.jar$"}, root)}["no foreign JVM"]
    drillkit(tmp_path / "quiet")
    (q / f"5-1-{os.getpid()}").rename(q / "5-1-999999999")                                   # a ticket of a dead process is none
    assert all(ok for _, ok, _ in preflight.quiet_rows(env, tmp_path / "quiet"))
    assert [ok for _, ok, _ in preflight.quiet_rows(env, tmp_path / "nothing")] == [False]


# -------------------------------------------------------------------------------------------------------------- side parts
def test_a_side_part_beside_a_drill_waits_for_app1s_console_part_and_a_low_load(tmp_path):
    """The waiting loop of side.sh alone, with a stand-in for systemctl and a load file."""
    s = (ROOT / "drill" / "side.sh").read_text()
    fns = s[s.index("UNITS="):s.index('[ "$PLAN" = 1 ] || mkdir')]
    bin_, logs, load = tmp_path / "bin", tmp_path / "logs", tmp_path / "load"
    (logs / "apps").mkdir(parents=True)
    bin_.mkdir()
    (bin_ / "systemctl").write_text(f"#!/bin/sh\n[ ! -e {tmp_path}/on ] || echo drishti-drill.service\n")
    (bin_ / "systemctl").chmod(0o755)
    load.write_text("20.0 1 1 1/1 1\n")
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "DRILL_LOG_DIR": str(logs), "DRILL_LOADAVG": str(load), "DRILL_SIDE_POLL": "0.1"}

    def goes() -> bool:
        r = subprocess.run(["bash", "-uc", fns + "\nwait_turn elements"], env=env, capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        return True

    def waits(part="elements") -> str:
        """The first line it says while it waits (a busy machine may need seconds for it), and that it is still waiting then."""
        with subprocess.Popen(["timeout", "30", "bash", "-uc", fns + f"\nwait_turn {part}"], env=env, stdout=subprocess.PIPE, text=True) as r:
            line = r.stdout.readline()
            try:
                r.wait(0.5)
            except subprocess.TimeoutExpired:
                return line
            finally:
                r.terminate()
            raise AssertionError(f"it did not wait (rc {r.returncode}): {line}")
    assert goes()                                                                 # no drill: at once, whatever the load
    (tmp_path / "on").write_text("")
    old = logs / "apps" / "leg-app1.log"
    old.write_text("== app1-console start 2026-12-18\n")                                    # an earlier run's log
    os.utime(old, (1, 1))
    (logs / "parallel-start.mark").write_text("")
    assert "has not started its console part" in waits()
    os.utime(old)
    assert "the load is not under 12" in waits()
    load.write_text("11.9 1 1 1/1 1\n")
    assert goes()
    load.write_text("20.0 1 1 1/1 1\n")
    load.write_text("1.0 1 1 1/1 1\n")
    assert "alone on the machine, after the drill" in waits("lake-containers")
    load.write_text("20.0 1 1 1/1 1\n")
    (tmp_path / "on").unlink()                                                               # the drill is over
    assert goes()


def test_a_side_part_counts_only_on_the_same_commit_with_rc_0_and_its_log(tmp_path):
    heads = {}
    for r in ("drishti-elements", "drishti-engines", "drishti-lake", "drishti-api"):
        d = tmp_path / "lanes" / "drill-t1" / r
        d.mkdir(parents=True)
        git(d, "init", "-q")
        git(d, "commit", "-q", "--allow-empty", "-m", r)
        heads[r] = git(d, "rev-parse", "HEAD")
    log = tmp_path / "green.log"
    log.write_text("ok")
    (tmp_path / "counted.tsv").write_text("".join("\t".join(x) + "\n" for x in (
        ("elements", heads["drishti-elements"][:10], "0", str(log)), ("engines-python", "0" * 40, "0", str(log)),
        ("lake-containers", heads["drishti-lake"], "1", str(log)), ("api-pins", heads["drishti-api"], "0", str(tmp_path / "gone.log")))))
    r = subprocess.run(["bash", str(ROOT / "drill" / "side.sh"), "--release", "t1", "--plan"], capture_output=True, text=True, env=site(tmp_path, DRILL_COUNTED=tmp_path / "counted.tsv"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.findall(r"== side (counted|run): (\S+)", r.stdout) == [("counted", "elements"), ("run", "engines-python"), ("run", "lake-containers"), ("run", "api-pins")]


def test_the_limits_fit_into_each_other():
    """The unit allows the sum of the legs' limits on the longest path, a heavy job what its leg allows, and Banking's console part less than its leg."""
    chain, par = ((ROOT / "drill" / f).read_text() for f in ("chain.sh", "parallel.sh"))
    table = re.search(r'case "\$1" in (libs\) echo .*?)esac', chain).group(1)
    kill = {leg: int(m) for legs, m in re.findall(r"([\w|]+)\) echo (\d+);;", table) for leg in legs.split("|")}
    proof = int(re.search(r"DRILL_KILL_MIN_proof:-(\d+)", par).group(1))
    path = max(kill["libs"], kill["extras"]) + kill["framework"] + kill["homes"] + max(kill["rupaka"] + max(kill["on"], proof), kill["app2"]) + kill["app1"] + kill["stores"]
    assert path == 640 and path < int(re.search(r"RuntimeMaxSec=(\d+)h", chain).group(1)) * 60
    assert int(re.search(r"HEAVY_TIMEOUT=(\d+)m", (ROOT / "drill/legs/extras.sh").read_text()).group(1)) == kill["extras"]
    assert int(re.search(r"DRILL_APP1_CONSOLE_TIMEOUT:=(\d+)m", (ROOT / "drill/drill.env").read_text()).group(1)) < kill["app1"]


# ---------------------------------------------------------------------------------------------------------------- release
SCRIPT = ROOT / "drill" / "release-i12.sh"
VERSION = "9.9.9"
WHEEL = b"the lake wheel"


def versioned(repo: str) -> dict[str, str]:
    log = {"CHANGELOG.md": f"# Changes\n\n## {VERSION}\n\nwhat changed\n\n## 9.9.8\n\nold\n"}
    if repo == "drishti":
        return {"CHANGELOG.md": "## 2.9.11.i99\n\nwhat changed\n", ".mvn/maven.config": "-Drevision=2.9.11.i99\n", "tools/docs/product_docs.py": "",
                "lib/lake-wheel.pin": f"ref=v{VERSION}\nversion={VERSION}\nsha256={hashlib.sha256(WHEEL).hexdigest()}\n",
                "lib/api-wheel.pin": f"ref=v{VERSION}\nversion={VERSION}\nsha256={hashlib.sha256(WHEEL).hexdigest()}\n"}
    if repo == "drishti-elements":
        return {**log, "elements/drishti_train.json": json.dumps({"elements": VERSION})}
    if repo in ("drishti-banking", "drishti-rupaka"):
        return {**log, f"modules/{repo.split('-')[1]}/module.yaml": f"id: x\nversion: {VERSION}\n"}
    if repo == "drishti-genomics":
        return {**log, "pom.xml": f"<project><version>{VERSION}</version></project>"}
    return {**log, "java/pom.xml": f"<project><parent><version>1</version></parent><version>{VERSION}</version></project>"}


@pytest.fixture
def fake(tmp_path):
    """Clones with a bare origin each: the index (this repository's scripts, one small test, a pending row i99) and every repository the newest row pins, each at version 9.9.9.
    `uv` is a stand-in that writes the pinned wheel."""
    src = tmp_path / "clones"
    ix = src / "drishti-platform"
    shutil.copytree(ROOT, ix, ignore=shutil.ignore_patterns(".git", "__pycache__", "tests", "target", ".idea", "*.zip", "*.whl"))
    (ix / "tests").mkdir()
    (ix / "tests" / "test_one.py").write_text("import platform_lib as pl\ndef test_row():\n    assert pl.load()['releases']['i99']['status'] == 'released'\n")
    (ix / "conftest.py").write_text("")
    text = (ix / "platform.yaml").read_text(encoding="utf-8")
    cfg = pl.load()
    keys = {"framework": f"v{VERSION}", "application": f"v{VERSION}", "catalogue": "i99", "publication": "i99"}
    pins = pl.pinned(cfg, next(iter(cfg["releases"])))          # the newest row, pending or released: a repository it adds (since:) is in i99 too
    row = "  i99:\n    status: pending\n    note: \"x\"\n" + "".join(f"    {p['key']}: {'v2.9.11.i_99' if p['repo'] == 'drishti' else keys[p['kind']]}\n" for p in pins)
    text = text.replace("\nreleases:\n", "\nreleases:\n" + row, 1)
    for p in pins:
        if p["kind"] == "application":
            i = text.index("    releases:\n", text.index(f"\n  {p['app']}:\n", text.index("\napplications:\n"))) + len("    releases:\n")
            text = text[:i] + f"      {VERSION}:\n        status: pending\n        note: \"x\"\n        framework: i99\n        module: v{VERSION}\n" + text[i:]
    (ix / "platform.yaml").write_text(text, encoding="utf-8")
    for p in pins:
        for name, body in versioned(p["repo"]).items():
            f = src / p["repo"] / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body)
    lines = []
    for d in sorted(src.iterdir()):
        git(d, "init", "-q")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "c")
        bare = tmp_path / "origin" / f"{d.name}.git"
        git(tmp_path, "init", "-q", "--bare", str(bare))
        git(d, "remote", "add", "origin", str(bare))
        git(d, "push", "-q", "origin", "develop", "develop:main")
        lines.append(f"{d.name} {d.name} develop {git(d, 'rev-parse', 'HEAD')} -")
    shas = tmp_path / "shas.txt"
    shas.write_text("\n".join(lines) + "\n")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "uv").write_text(f"#!/bin/sh\nmkdir -p \"$5\" && case \"$3\" in */api/python) n=drishti_client;; *) n=drishti_lake;; esac && printf %s '{WHEEL.decode()}' > \"$5/$n-{VERSION}-py3-none-any.whl\"\n")
    (tmp_path / "bin" / "uv").chmod(0o755)
    env = {**os.environ, "SRC_ROOT": str(src), "RELEASE": "i99", "TMPDIR": str(tmp_path), "HOME": str(tmp_path), "DRISHTI_PYTHON": sys.executable, "DRILL_BENCH_ROOT": str(tmp_path / "b"),
           "TAG_DATE": "2030-01-02", "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    for k in ("GATE_OK", "OWNER_OK", "DRILL_GREEN", "UPGRADE_PROOF_OK", "FRESH_INSTALL_OK"):
        env.pop(k, None)

    def run(*args, **more):
        return subprocess.run(["bash", str(SCRIPT), "--shas", str(shas), *args], capture_output=True, text=True, env={**env, **more})

    def state():
        return {o.name: git(o, "for-each-ref") for o in (tmp_path / "origin").iterdir()}
    return src, shas, run, state


def recommit(src, shas, repo, name, body):
    d = src / repo
    (d / name).parent.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(body)
    git(d, "add", "-A", "-f")
    git(d, "commit", "-qm", "more")
    git(d, "push", "-q", "origin", "develop")
    new = f"{repo} {repo} develop {git(d, 'rev-parse', 'HEAD')} -"                          # its own line only: two fake repositories with the same files can have the same commit id
    shas.write_text(re.sub(rf"(?m)^{repo} .*$", new, shas.read_text()))


def test_release_is_a_dry_run_by_default_tests_the_index_first_and_changes_nothing(fake, tmp_path):
    src, _shas, run, state = fake
    before = state()
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    assert out.index("1. the index") < out.index("1 passed") < out.index("2. every commit") < out.index("4. bundles") and "dry run, nothing was tagged" in out
    assert state() == before and not any(git(d, "tag") for d in src.iterdir())
    assert "status: pending" in (src / "drishti-platform" / "platform.yaml").read_text().split("  i99:\n")[1][:60]            # the clone's own row is untouched
    zips = list((tmp_path / "b" / "release-i99-dry" / "bundles").glob("*.zip"))
    sources = {f"drishti-{n}-source.zip" for n in ("everything-i99", "platform-i99", *(f"{a}-{VERSION}" for a in ("banking", "genomics", "rupaka")))}
    assert {z.name for z in zips} == sources
    assert set(re.search(r"the release page's 7 files: (.*)", out)[1].split()) == {*sources, "RELEASE.yaml", "SHA256SUMS.txt"}          # and the four wheel zips with --with-wheels: 11
    with zipfile.ZipFile(next(z for z in zips if "everything" in z.name)) as f:             # the whole released index, the drill kit and the scripts its README names
        assert {f"drishti-platform/{n}" for n in ("clone_all.py", "make_bundle.py", "check_release.py", "quick.py", "drill/chain.sh", "tests/test_one.py")} <= set(f.namelist())
        assert f.read("platform.yaml") == f.read("drishti-platform/platform.yaml")
    for z in zips:
        with zipfile.ZipFile(z) as f:
            assert {f"drishti/lib/wheels/{n}-{VERSION}-py3-none-any.whl" for n in ("drishti_lake", "drishti_client")} <= set(f.namelist()), z
    plan = re.findall(r"  \. (\S+): (?:push tag|main to)", out)
    assert plan[-1] == "drishti-platform" and plan.index("drishti-api") < plan.index("drishti-rachana") < plan.index("drishti") < plan.index("drishti-banking")


def test_release_execute_without_every_approval_stops_before_anything(fake):
    _src, _shas, run, state = fake
    before = state()
    r = run("--execute", GATE_OK="1", OWNER_OK="1", DRILL_GREEN="1")
    assert r.returncode == 1 and "UPGRADE_PROOF_OK FRESH_INSTALL_OK" in r.stdout and "== " not in r.stdout and state() == before


def test_release_stops_on_a_wrong_version_a_moved_tag_and_code_after_the_drill(fake, tmp_path):
    src, shas, run, _state = fake
    cut = tmp_path / "cut.txt"
    shutil.copy(shas, cut)
    recommit(src, shas, "drishti-math", "README.md", "only words")
    recommit(src, shas, "drishti-lake", "src/A.java", "code")
    r = run("--cut", str(cut))
    assert r.returncode == 1 and "STOP: drishti-lake: more than documents changed" in r.stdout and "src/A.java" in r.stdout and "drishti-math v9.9.9" in r.stdout
    recommit(src, shas, "drishti-tools", "java/pom.xml", "<project><version>9.9.8</version></project>")
    r = run()
    assert r.returncode == 1 and "drishti-tools: the tag v9.9.9 of platform.yaml does not match the version" in r.stdout + r.stderr
    recommit(src, shas, "drishti-tools", "java/pom.xml", f"<project><version>{VERSION}</version></project>")
    d = src / "drishti-elements"
    git(d, "tag", "v9.9.9", "HEAD")
    git(d, "push", "-q", "origin", "v9.9.9")
    recommit(src, shas, "drishti-elements", "x.js", "1")
    r = run()
    assert r.returncode == 1 and "drishti-elements: tag v9.9.9 exists on" in r.stdout and "never moved" in r.stdout


def test_release_stops_without_a_row_and_on_red_index_tests(fake):
    src, shas, run, _state = fake
    r = run(RELEASE="i98")
    assert r.returncode == 1 and "has no release row i98" in r.stdout + r.stderr
    recommit(src, shas, "drishti-platform", "tests/test_one.py", "def test_red():\n    assert False\n")
    r = run()
    assert r.returncode == 1 and "the index tests are red" in r.stdout and "2. every commit" not in r.stdout


def test_a_bundle_with_an_environment_in_it_is_not_written(fake):
    src, shas, run, _state = fake
    recommit(src, shas, "drishti-modules", "target/engine-3.cmd.json", "{}")
    r = run()
    assert r.returncode == 1 and "engine-3.cmd.json" in r.stdout + r.stderr and "environment" in r.stdout + r.stderr


def test_the_release_script_has_no_force_and_no_version_in_it():
    text = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"push[^\n]*(--force|-f\b|\s\+)|--clobber|release delete|tag -d", text) and not re.search(r"v?2\.9\.11|\bv[0-9]+\.[0-9]+\.[0-9]+", text)


def test_an_engine_image_or_a_hot_file_from_before_the_drill_is_refused_before_the_unit_starts(tmp_path):
    cache, state = tmp_path / "lake-cache", tmp_path / "state"
    (state / "x" / "data").mkdir(parents=True)
    at = cache / "ab12" / "data" / "cache" / "engine-images" / "ccr" / "date=2026-11-06"
    at.mkdir(parents=True)
    env = {"DRISHTI_LAKE_CACHE": str(cache), "DRILL_STATE": str(state), "DRILL_ROOT": str(tmp_path / "not-there")}
    assert preflight.kept_row(env)[1:] == (True, "none in 2 folders")
    (at / "ccr-book_all-00ff.kept").write_text("x")
    _, ok, why = preflight.kept_row(env)
    assert not ok and "1 folder(s)" in why and str(at) in why and (at / "ccr-book_all-00ff.kept").exists()      # named, never deleted
    (at / "ccr-book_all-00ff.kept").rename(state / "x" / "data" / "arrowday1-00ff.hot")
    assert not preflight.kept_row(env)[1]
    (state / "x" / "data" / "arrowday1-00ff.hot").unlink()
    for fixture in ("src/test/resources/intraday", "target/test-classes/intraday"):      # a test's committed fixture and its build copy: no server kept them
        (state / "risk" / "java" / fixture).mkdir(parents=True)
        (state / "risk" / "java" / fixture / "book-0.2.8.kept").write_text("x")
    assert preflight.kept_row(env)[1:] == (True, "none in 2 folders")
    assert "rows.append(kept_row(env, run))" in (ROOT / "drill" / "preflight.py").read_text(encoding="utf-8").split("    if start:")[1].split("disk =")[0]


def test_a_stopped_run_goes_on_without_its_green_legs_takes_its_own_images_and_refuses_those_of_others(tmp_path):
    """The real parallel.sh and chain.sh with stand-in legs; of the preflight only the two rows a restart changes (the real functions)."""
    import signal
    import time
    d, home = tmp_path / "idx", tmp_path / "home"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n")
    shutil.copy(ROOT / "evidence_check.py", d)
    (d / "drill" / "gate0.py").write_text(             # a stand-in for the gate: the one row of the preflight that a run that goes on depends on
        "import os, sys\nfrom pathlib import Path\nimport preflight as p, run_id\nif '--only' in sys.argv: sys.exit(0)\nrun = Path(sys.argv[sys.argv.index('--run') + 1]) if '--run' in sys.argv else None\n"
        "row = p.kept_row(p.load_env('t1')[0], run)\nprint('need', run_id.need_gb(run_id.todo(run) if run else list(run_id.LEGS)))\nprint(row)\nsys.exit(0 if row[1] else 1)\n")
    (d / "drill" / "side.sh").write_text(              # a stand-in for the side parts: the one the verdict asks for counts
        '#!/usr/bin/env bash\necho "== side counted: lake-containers (stand-in)"\n', encoding="utf-8")
    ran = tmp_path / "ran"
    nap = 90000 + os.getpid() % 9000                 # a marker of this test run alone: two checkouts testing at once never match each other's leg
    for leg in ("libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment", "cleanroom", "upgrade"):
        more = {"homes": 'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n',
                "rupaka": 'mkdir -p "$DRILL_STATE/r"; echo x > "$DRILL_STATE/r/own.kept"\n', "app1": f'[ -e "{tmp_path}/go" ] || sleep {nap}\n',
                "cleanroom": '# makes: DRILL_ROOM_DIR\nmkdir -p "$DRILL_ROOM_DIR"\n', "upgrade": ': "${DRILL_ROOM_DIR:-}"\n'}.get(leg, "")   # as the real legs: the upgrade proof uses the clean room's build
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f'#!/usr/bin/env bash\necho {leg} >> "{ran}"\n{more}', encoding="utf-8")
    clone = tmp_path / "lanes" / "drill-t1" / "drishti"
    clone.mkdir(parents=True)
    git(clone, "init", "-q")
    git(clone, "commit", "-q", "--allow-empty", "-m", "x")
    site = tmp_path / "site.env"
    site.write_text(f"DRILL_BENCH_ROOT={tmp_path}/b\nDRILL_LANES_ROOT={tmp_path}/lanes\nDRILL_PLATFORM_ROOT={tmp_path}/p\nDRISHTI_PYTHON={sys.executable}\n"
                    "DRILL_APP1_HOME=/x/a1\nDRILL_APP2_HOME=/x/a2\nDRILL_APP2_ENGINE_BUILD=/x/t\nDRILL_API_VERSION=0.0.0\n"
                    f"DRILL_ROOM_DIR={tmp_path}/room\n")
    home.mkdir()
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_"))}, "DRILL_SITE_ENV": str(site), "TMPDIR": str(tmp_path), "HOME": str(home),
           "DRILL_NO_INDEXER_MASK": "1", "DRILL_STOP_FREE_GB": "0", "DRILL_CLEAN": "0", **{f"DRILL_LEG_FREE_GB_{x}": "0" for x in ("framework", "homes", "app1", "stores")}}
    cmd, base = ["bash", str(d / "drill" / "parallel.sh"), "--release", "t1"], tmp_path / "b" / "logs" / "t1" / "drill"
    again = lambda *a: subprocess.run([*cmd, *a], capture_output=True, text=True, env=env, timeout=120)
    run = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, start_new_session=True)
    try:
        stopped_run_goes_on(run, again, ran, tmp_path, clone, base, nap)
    finally:                                                                                    # whatever failed: nothing of this test outlives it
        try:
            os.killpg(run.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        mine = subprocess.run(["pgrep", "-fx", f"sleep {nap}"], capture_output=True, text=True).stdout.split()
        for pid in mine:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except ProcessLookupError:
                pass


def stopped_run_goes_on(run, again, ran, tmp_path, clone, base, nap):
    import signal
    import time
    until = time.monotonic() + 90
    stores = base / "stores" / "chain.journal.tsv"                                             # stores runs in wave 2, beside the legs before app1 (R7)
    while not (ran.exists() and "app1" in ran.read_text() and stores.is_file() and "\tstores\t" in stores.read_text()) and time.monotonic() < until:
        time.sleep(0.2)
    second = again("--resume")
    assert second.returncode == 3 and "still alive" in second.stderr                            # never two at once
    run.send_signal(signal.SIGTERM)                                                             # this one PID
    out = run.communicate(timeout=60)[0]
    assert run.returncode == 130 and "need 155" in out and "go on with --resume" in out, out
    assert subprocess.run(["pgrep", "-fx", f"sleep {nap}"], capture_output=True).returncode != 0  # its leg ended with it
    first = ran.read_text().split()
    assert sorted(first) == sorted(("libs", "extras", "events", "framework", "homes", "rupaka", "app2", "modules", "on", "p1b", "ai", "cluster", "containment", "stores", "app1", "cleanroom", "upgrade"))
    r = again()
    assert r.returncode == 4 and "holds a run already" in r.stderr                              # a new start over it
    # a file of another run: in the shared lakes, or in the drill's folder but not from the time the run was alive
    shared, late = tmp_path / "b" / "lake-cache" / "x.hot", tmp_path / "b" / "drill-t1-state" / "r" / "late.kept"
    shared.parent.mkdir(exist_ok=True)
    shared.write_text("x")
    r = again("--resume")
    assert r.returncode == 4 and "NOT STARTED (gate0)" in r.stdout and str(shared.parent) in r.stdout, r.stdout + r.stderr
    shared.unlink()
    late.write_text("x")
    os.utime(late, (time.time() - 86400,) * 2)
    r = again("--resume")
    assert r.returncode == 4 and "NOT STARTED (gate0)" in r.stdout and ran.read_text().split() == first
    late.unlink()
    (tmp_path / "go").write_text("")
    r = again("--resume")
    assert "still to run: app1\n" in r.stdout and "need 100" in r.stdout and "1 file(s) of this run's own" in r.stdout, r.stdout + r.stderr
    assert ran.read_text().split() == [*first, "app1"] and "failed=0" in r.stdout and "RED or not run" not in r.stdout, r.stdout + r.stderr + ran.read_text()
    # after a fix the run goes on: the legs whose key moved run (all that read the framework clone; not libs, extras or events), but never over the hot files of before the fix
    (clone / "fix.txt").write_text("fix")
    git(clone, "add", "-A")
    git(clone, "commit", "-q", "-m", "fix")
    r = again("--resume")
    assert r.returncode == 4 and "NOT STARTED (--resume)" in r.stdout and "own.kept" in r.stdout, r.stdout + r.stderr
    assert ran.read_text().split() == [*first, "app1"]
    (tmp_path / "b" / "drill-t1-state" / "r" / "own.kept").unlink()
    r = again("--resume")
    assert "goes on after a fix in drishti" in r.stdout, r.stdout
    again_ran = ran.read_text().split()[len(first) + 1:]
    assert r.returncode == 0 and sorted(again_ran) == sorted(set(first) - {"libs", "extras", "events"}), r.stdout + r.stderr


def test_a_library_without_one_test_report_is_red(tmp_path):
    (tmp_path / "drishti-lake" / "java").mkdir(parents=True)
    r = subprocess.run([sys.executable, str(ROOT / "drill" / "lib_skips.py"), str(tmp_path / "drishti-lake")], capture_output=True, text=True)
    assert r.returncode == 1 and "no test report" in r.stdout


def test_the_framework_leg_names_the_release_s_known_checks_and_they_pin_their_figures():
    """S13 (review ruling 2026-12-28): G20 is accepted at the framework gate only through drill/known-checks-<release>.txt, its tests listed and its figures pinned."""
    leg = (ROOT / "drill" / "legs" / "framework.sh").read_text(encoding="utf-8")
    assert 'known-checks-$DRILL_RELEASE.txt' in leg and "export DRILL_KNOWN_CHECKS" in leg
    for known in (ROOT / "drill").glob("known-checks-*.txt"):
        lines = [x for x in known.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
        ids = [x.split("|")[0].strip() for x in lines if not x.startswith("must ")]
        assert ids and all("::test_" in i for i in ids), known.name
        assert {i.split("::")[0] for i in ids} <= {x[5:].split("|")[0].strip() for x in lines if x.startswith("must ")}, f"{known.name}: a listed file without its figures"
