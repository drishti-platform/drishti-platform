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
    return root


def test_preflight_names_each_missing_thing_in_its_own_line(tmp_path):
    if not Path("/usr/lib/jvm/java-25-openjdk-amd64/bin/java").is_file():
        pytest.skip("no JDK 25 at the drill's default place")
    minio = tmp_path / "minio"
    minio.write_text("#!/bin/sh\n")
    minio.chmod(0o755)
    root = tree(tmp_path / "src")
    env, why = preflight.load_env("t1", site(tmp_path, DRISHTI_MINIO_BIN=minio))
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
    assert bad() >= {f"{preflight.ENGINES_LINK} beside drishti", "drishti_client wheel", "names the framework's drill keeps", "-Ddrishti.risk.jars", "DRISHTI_RISK_HOME", "JAVA_HOME", "DRISHTI_MINIO_BIN"}
    assert {n for n, ok, _ in preflight.built_rows(env, root) if not ok} == {"Risk engine JARs", "platform engine JARs", "Genomics engine build"}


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


def test_maven_is_offline_in_the_gate_and_in_every_leg_unless_the_caller_says_otherwise(tmp_path):
    e = site(tmp_path)
    e.pop("MAVEN_ARGS", None)
    assert preflight.load_env("t1", e)[0]["MAVEN_ARGS"] == "-o" and preflight.load_env("t1", {**e, "MAVEN_ARGS": "-q"})[0]["MAVEN_ARGS"] == "-q"
    r = subprocess.run(["bash", str(ROOT / "drill" / "heavy.sh"), "bash", "-c", "echo args=$MAVEN_ARGS"], capture_output=True, text=True,
                       env={**e, "HEAVY_HOME": str(tmp_path / "slots"), "HEAVY_MIN_FREE_GB": "0", "HEAVY_STOP_FREE_GB": "0"})
    assert "args=-o" in r.stdout, r.stdout + r.stderr


# -------------------------------------------------------------------------------------------------------------- side parts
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
    pins = pl.pinned(cfg, pl.resolve_release(cfg, "latest"))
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
    assert any("everything-i99" in z.name for z in zips) and len(zips) == 2, zips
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
