# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The fresh start (drill/fresh_start.py): what it unpacks and copies, what its sandbox shows, and that a failed step stops what was started."""
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLAIN = Path(sys.base_prefix) / "bin" / "python3.13"                          # the Python below the test one: nothing installed
sys.path.insert(0, str(ROOT / "drill"))
import fresh_start as F  # noqa: E402

needs_sandbox = pytest.mark.skipif(not F.sandbox_possible(), reason="this machine lets no ordinary user make a namespace")


def make_zip(path, files, spoil=None):
    with zipfile.ZipFile(path, "w") as z:
        for n, (data, mode) in files.items():
            i = zipfile.ZipInfo(n)
            i.external_attr = mode << 16
            z.writestr(i, data)
        z.writestr("SHA-256SUMS", "".join(f"{hashlib.sha256(b'other' if n == spoil else d).hexdigest()}  {n}\n" for n, (d, _) in files.items()))
    return path


def seed(tmp_path):
    for f in ("org/x/x.jar", "com/other/o.jar", "com/ash/drishtiplatform/ours.jar"):
        (tmp_path / "seed" / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "seed" / f).write_text("x")
    return tmp_path / "seed"


def args(tmp_path, *more):
    z = tmp_path / "e.zip"
    if not z.exists():
        make_zip(z, {"build_all.py": (b"print('hello')", 0o644), "drishti/mvnw": (b"#!/bin/sh\n", 0o755)})
    with zipfile.ZipFile(tmp_path / "w.zip", "w") as w:
        w.writestr("x-1.whl", "x")
    return ["--zip", str(z), "--wheels", str(tmp_path / "w.zip"), "--work", str(tmp_path / "work"), "--m2-seed", str(seed(tmp_path)), "--python", str(PLAIN), "--java-home", "/usr/lib/jvm/x", "--maven-dist", str(tmp_path / "none"), *more]


def test_the_folder_holds_the_zip_with_its_modes_and_third_party_maven_files_only(tmp_path):
    assert F.main(args(tmp_path, "--prepare-only")) == 0
    home = tmp_path / "work" / "home"
    assert (home / F.UNPACKED / "drishti" / "mvnw").stat().st_mode & 0o777 == 0o755
    m2 = home / ".m2" / "repository"
    assert (m2 / "org/x/x.jar").is_file() and (m2 / "com/other/o.jar").is_file() and not (m2 / "com" / "ash").exists()


def test_a_used_folder_the_owner_s_ports_and_a_changed_zip_are_refused(tmp_path, capsys):
    assert F.main(args(tmp_path, "--prepare-only", "--server-port", "18480")) == 1 and "ports" in capsys.readouterr().out
    assert F.main(args(tmp_path, "--prepare-only")) == 0
    assert F.main(args(tmp_path, "--prepare-only")) == 1 and "not empty" in capsys.readouterr().out
    bad = make_zip(tmp_path / "bad.zip", {"a.txt": (b"a", 0o644)}, spoil="a.txt")
    with pytest.raises(F.Stop, match="SHA-256SUMS"):
        F.unpack(bad, tmp_path / "out")
    with pytest.raises(F.Stop, match="outside its folder"):
        F.unpack(make_zip(tmp_path / "up.zip", {"../a.txt": (b"a", 0o644)}), tmp_path / "out")


@needs_sandbox
def test_the_sandbox_shows_the_rehearsal_s_home_only_no_network_and_no_variable_of_the_caller(tmp_path, monkeypatch):
    monkeypatch.setenv("DRISHTI_API_HOME", "/somewhere")
    a = F.argparse.Namespace(python=PLAIN, java_home=Path("/usr/lib/jvm/x"), server_port=28480, console_port=27480)
    home = tmp_path / "home"
    (home / "tmp").mkdir(parents=True)
    probe = "import os,socket; print(sorted(os.listdir(os.path.expanduser('~')))); print(sorted(k for k in os.environ if k.startswith('DRISHTI_'))); print([n for _, n in socket.if_nameindex()])\n" \
            "try: socket.create_connection(('192.0.2.1', 80), 3); print('connected')\nexcept TimeoutError: print('waits')\nexcept OSError: print('no way out')\n" \
            "print([x.split()[1] for x in open('/proc/self/status') if x.startswith('CapEff')][0])\n" \
            "import subprocess; print(subprocess.run(['unshare', '--user', '--net', 'true']).returncode)\n" \
            "print(os.access('/usr', os.W_OK))"
    (home / "fresh_start.py").write_text(probe)
    out = subprocess.run(F.sandbox(a, home, []), capture_output=True, text=True, check=True).stdout.splitlines()
    shown = eval(out[0])
    assert {"fresh_start.py", "tmp"} <= set(shown) and not {"drishti-envs", ".m2", ".ssh", "Downloads"} & set(shown)
    assert eval(out[1]) == ["DRISHTI_CONSOLE_PORT", "DRISHTI_ENVS", "DRISHTI_PORT"] and eval(out[2]) == ["lo", "eth0"]
    assert out[3] == "no way out" and int(out[4], 16) == 0 and out[5] == "0" and out[6] == "False"                     # its one address leads nowhere, and the programs hold no right to change that


def test_the_guide_s_own_command_block_is_what_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    top = tmp_path / F.UNPACKED
    top.mkdir(parents=True)
    (top / F.GUIDE).write_text((ROOT / F.GUIDE).read_text(encoding="utf-8"), encoding="utf-8")
    steps = F.Run(1, 2).guide()
    assert steps[0] == ("python3.13 build_all.py --skip-tests", top)
    pips = [(c, at) for c, at in steps if " pip install " in c]
    assert len(pips) == 2 and all(f'"{tmp_path}/drishti-wheels"' in c and at == top / "drishti" / "drishti-console" for c, at in pips)
    assert [c for c, at in steps if at == top / "drishti"] == ["python3.13 tools/drishti.py setup", "python3.13 tools/drishti.py lake demo --engine java", "python3.13 tools/drishti.py start all --demo"]


def test_a_python_that_holds_libraries_or_is_a_virtual_environment_is_refused(monkeypatch, tmp_path):
    def says(line):
        monkeypatch.setattr(F.subprocess, "run", lambda *a, **k: F.argparse.Namespace(stdout=f"{line}\n{tmp_path}\n"))
    says("True True /opt/py")
    assert F.base_of(Path("p")) == Path("/opt/py")
    (tmp_path / "pandas").mkdir()
    for line in ("True True /opt/py", "True False /opt/py", "False True /opt/py"):
        says(line)
        with pytest.raises(F.Stop, match="nothing but pip"):
            F.base_of(Path("p"))


def test_a_failed_step_is_told_and_what_runs_is_stopped(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "logs").mkdir()
    (tmp_path / F.UNPACKED / "drishti").mkdir(parents=True)

    def framework(r):
        r.up = ([sys.executable, "-c", "print('stopped it')"], {})
        r.step("start", [sys.executable, "-c", "import sys; print('no jar'); sys.exit(3)"], tmp_path)

    monkeypatch.setattr(F.Run, "framework", framework)
    assert F.main(["--inside", "--server-port", "28480", "--console-port", "27480"]) == 1
    out = capsys.readouterr().out
    assert "start failed (rc 3)" in out and "no jar" in out
    assert "stopped it" in (tmp_path / "logs" / "stop-after-failure.log").read_text()
    with pytest.raises(F.Stop):
        F.Run(1, 2).step("quiet", [sys.executable, "-c", "print('PASS kernel only')"], tmp_path, want="VaR 99%")


def test_the_run_goes_on_past_a_red_part_and_lists_every_fault(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "logs").mkdir()
    (tmp_path / F.UNPACKED / "drishti").mkdir(parents=True)
    ran = []

    def red(name):
        def part(r, **_kw):
            ran.append(name)
            r.step(name, [sys.executable, "-c", "raise SystemExit(3)"], tmp_path)
        return part

    def missing(r, **_kw):
        ran.append("python-module")
        [][-1]

    for name in ("framework", "module", "genomics", "rupaka", "banking"):
        monkeypatch.setattr(F.Run, name, red(name) if name in ("module", "rupaka") else (lambda n: lambda r, **_kw: ran.append(n))(name))
    monkeypatch.setattr(F.Run, "python_module", missing)
    assert F.main(["--inside", "--server-port", "28480", "--console-port", "27480"]) == 1
    assert ran == ["framework", "module", "python-module", "genomics", "rupaka", "banking"]
    said = [x for x in capsys.readouterr().out.splitlines() if x.startswith("fault: ")]
    assert [x.split(":")[1].strip() for x in said] == ["module", "python-module", "rupaka"], said


def test_a_module_is_made_from_the_sdks_own_template_with_the_values_of_the_guides_command(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda c: tmp_path))
    r = F.Run(28480, 27480)
    r.logs.mkdir()
    at = r.fw / "sdk" / "repo" / "com" / "x" / "arch" / "1.0.0"
    at.mkdir(parents=True)
    with zipfile.ZipFile(at / "arch-1.0.0.jar", "w") as z:
        z.writestr("META-INF/maven/archetype-metadata.xml", '<requiredProperty key="version"><defaultValue>0.1.0</defaultValue></requiredProperty>')
        z.writestr("archetype-resources/module.yaml", "id: ${artifactId}\nkind: ${artifactId.toUpperCase()}\nversion: ${version}\n")
        z.writestr("archetype-resources/java/__artifactId__/src/main/java/A.java", "package ${package};\n")
    r.archetype("mvn -B -s sdk/settings.xml archetype:generate -DarchetypeGroupId=com.x -DarchetypeArtifactId=arch -DarchetypeVersion=$(ls sdk/repo/com/x/arch) "
                "-DarchetypeRepository=file://$PWD/sdk/repo -DgroupId=com.e.greet -DartifactId=greet -Dpackage=com.e.greet")
    assert (r.fw / "greet" / "module.yaml").read_text() == "id: greet\nkind: GREET\nversion: 0.1.0\n"
    assert (r.fw / "greet" / "java" / "greet" / "src" / "main" / "java" / "com" / "e" / "greet" / "A.java").read_text() == "package com.e.greet;\n"


def engine_jar(path, eid, version, product):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"META-INF/drishti-engine/{eid}.engine.yaml", f"engine: 1\nid: {eid}\nversion: {version}\nproduct: {product}\n")
    return path


@pytest.fixture
def production_home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda c: tmp_path))
    r = F.Run(28480, 27480)
    r.logs.mkdir()
    (tmp_path / "drishti-envs").mkdir()
    (tmp_path / "drishti-envs" / "dev.ini").write_text("drishti.home=/x\ndrishti.python=/py/bin/python3.13\n")
    (tmp_path / "banking.ini").write_text("[banking]\ndrishti.distribution=/d.yaml\n")
    schema = r.fw / "kernel/drishti-identity/src/main/resources/db"
    schema.mkdir(parents=True)
    (schema / "schema-sqlite.sql").write_text("CREATE TABLE IF NOT EXISTS drishti_user (name TEXT);")
    engine_jar(r.fw / "lib/engines/engine-plain-1.jar", "plain", "0.5.0", "drishti-platform")
    jar = engine_jar(tmp_path / "app/engines/risk-1.jar", "market-risk", "0.2.9", "drishti-risk-market")
    r.profile_calls = []
    real_run = F.subprocess.run

    def profile(cmd, **kw):
        """`drishti.py production profile` as the framework's tool answers (its own tests in the drishti repository): a JAR with a certificate in a kit
        folder gets it copied beside it and is pinned; one without stays blocked."""
        cmd = [str(c) for c in cmd]
        if "production" not in cmd or "profile" not in cmd:
            return real_run(cmd, **kw)
        r.profile_calls.append(cmd)
        folders = [Path(cmd[i + 1]) for i, c in enumerate(cmd) if c == "--engines"]
        kits = [Path(cmd[i + 1]) for i, c in enumerate(cmd) if c == "--kit"]
        engines, written = [], []
        for j in sorted(x for d in folders for x in d.glob("*.jar")):
            cert = next((c for k in kits for c in k.rglob(j.name + ".certificate.json")), None)
            if cert:
                F.shutil.copy(cert, j.with_name(cert.name))
                written.append(str(j.with_name(cert.name)))
            engines.append({"id": j.stem, "state": "ok" if cert else "blocked", "reason": None if cert else f"no certificate ({j.name})"})
        out = json.dumps({"engines": engines, "blocked": sum(e["state"] != "ok" for e in engines), "written": written})
        return F.subprocess.CompletedProcess(cmd, 0 if all(e["state"] == "ok" for e in engines) else 1, out, "")
    monkeypatch.setattr(F.subprocess, "run", profile)
    return r, jar


def test_the_production_site_holds_what_the_standard_asks_and_nothing_of_the_demo(production_home, tmp_path):
    r, jar = production_home
    kit = r.top / "drishti-risk/java/m/target/kit/market-risk"
    kit.mkdir(parents=True)
    (kit / "risk-1.jar.certificate.json").write_text("{}")
    site, env = r.production_site(tmp_path / "app", tmp_path / "banking.ini")
    base = (site / "base.ini").read_text()
    for line in ("drishti.profile=production", "drishti.engine-lib.trust=pinned", "drishti.production.tls=proxy", "drishti.python=/py/bin/python3.13", f"drishti.site.dir={site}"):
        assert line in base.splitlines()
    assert not any(str(x).startswith(str(r.fw)) for x in (site, tmp_path / "production/data"))
    assert "request-seconds" not in base and "answers" not in base                                  # the limits stay as shipped
    call = r.profile_calls[0]                                                                       # the one command of the operations guide, step 4
    assert call[call.index("--site") + 1] == str(site) and str(jar.parent) in call and str(r.top / "drishti-risk/java") in call and "--json" in call
    assert (jar.parent / "risk-1.jar.certificate.json").is_file()
    assert "drishti.var.access.admin[MGMT~BANK]=positions" in (site / "banking.ini").read_text()          # VaR is closed by default: the site gives its administrators the bank
    assert "drishti-risk-market" in (site / "licence.yaml").read_text() and "engine-plain-1.jar" in r.tsv.read_text()
    given = dict(x.split("=", 1) for x in env.read_text().splitlines())
    assert env.stat().st_mode & 0o777 == 0o600 and len(given["DRISHTI_TOKEN_SECRET"]) == 64 and given["DRISHTI_SEED_USERNAME"] != "drishti-dev-admin"
    assert given["DRISHTI_SEED_PASSWORD"] not in r.tsv.read_text()
    with F.sqlite3.connect(tmp_path / "production/data/identity/drishti.db") as db:
        assert db.execute("select count(*) from drishti_user").fetchone() == (0,)


def test_a_build_without_an_engine_certificate_is_told(production_home, tmp_path):
    with pytest.raises(F.Stop, match="no engine certificate"):
        production_home[0].production_site(tmp_path / "app", tmp_path / "banking.ini")


def test_the_var_answer_waits_while_the_date_is_prepared_and_a_wrong_or_missing_figure_is_red(production_home, tmp_path, monkeypatch):
    r, _ = production_home
    (tmp_path / "a.yaml").write_text("      get: /m/banking/api/var/scope?scope=BANK\n        - {label: VaR, field: var, equals: 167}\n        - {label: ES, field: es, equals: 210}\n")
    monkeypatch.setattr(F.time, "sleep", lambda s: None)

    def says(*answers):
        left = list(answers)
        monkeypatch.setattr(r, "ask", lambda port, path, headers=None, form=None: left.pop(0))
    says((503, {"retry-after": "2"}, "{}"), (200, {}, '{"var": 167.2, "es": 209.9}'))
    r.production_var(tmp_path / "a.yaml", {})
    assert "after 1 of 'preparing'" in r.tsv.read_text()
    for answer in ((200, {}, '{"var": 168, "es": 210}'), (200, {}, '{"es": 210}'), (504, {}, "the engine's limit"), (200, {}, "<html>")):
        says(answer)
        with pytest.raises(F.Stop, match="production-var"):
            r.production_var(tmp_path / "a.yaml", {})


def test_a_module_s_own_lakes_are_what_its_build_command_loads(tmp_path):
    """Each Python module's data is loaded by its own `build --lake` before the start: its lakes whole, a kind kept in another lake with --only."""
    def module(name, cli, lakes):
        (tmp_path / name / "cli").mkdir(parents=True)
        (tmp_path / name / "cli" / f"{name}_cli.py").write_text(cli, encoding="utf-8")
        (tmp_path / name / "lakes").mkdir()
        for lake in lakes:
            (tmp_path / name / "lakes" / f"{lake}.yaml").write_text(f"# a lake\nlake: {lake}\nformat: delta\n", encoding="utf-8")
        return tmp_path / name
    usage = '''"""    drishti.py m build --lake <name or folder> [--only <kind>]"""\n'''
    assert F.module_lakes(module("store", usage, ["store"])) == [("store", "", "")]
    tables = usage + 'TABLES = {"k-1": {"lake": "demo", "domain": "credit"}}\n'
    assert F.module_lakes(module("both", tables, ["both"])) == [("both", "", ""), ("demo", "k-1", "credit/k-1")]
    assert F.module_lakes(module("derived", '"""kinds and lookup only"""\n', ["derived"])) == [], "no build command: nothing is loaded"
    assert F.module_lakes(tmp_path / "absent") == []
    with pytest.raises(F.Stop, match="one-line literal"):
        F.module_lakes(module("split", usage + 'TABLES = {\n    "k-1": {"lake": "demo"}}\n', ["split"]))
