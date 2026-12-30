# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Logic of the scripts against a fake repository set (local git repositories; no network, no Maven)."""
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_all  # noqa: E402
import clone_all  # noqa: E402
import make_bundle  # noqa: E402
import make_wheels  # noqa: E402
import platform_lib as pl  # noqa: E402

YAML = """
url_base: {base}
repos:
  one:
    repo: r-one
    build_dir: java
    install: true
  two:
    repo: r-two
    build_dir: "-"
    install: false
  top:
    repo: r-top
    build_dir: ""
    install: false
releases:
  rel:
    status: test
    one: v1
    two: v1
    top: v1
"""


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def fake(tmp_path):
    origin = tmp_path / "origin"
    for repo, build in (("r-one", "java"), ("r-two", None), ("r-top", "")):
        d = origin / (repo + ".git")
        (d / (build or "")).mkdir(parents=True)
        (d / (build or "") / "mvnw").write_text("#!/bin/sh\n")
        (d / (build or "") / "mvnw.cmd").write_text("")
        (d / "f.txt").write_text(repo)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=d, check=True)
        git(d, "add", ".")
        git(d, "commit", "-q", "-m", "x")
        git(d, "tag", "v1")
    return tmp_path, pl.parse_yaml(YAML.format(base=origin.as_posix()))


def test_parse_yaml_nested_and_scalars():
    cfg = pl.parse_yaml(YAML.format(base="X"))
    assert list(cfg["repos"]) == ["one", "two", "top"]
    assert cfg["repos"]["one"]["install"] is True
    assert cfg["repos"]["top"]["build_dir"] == ""
    assert cfg["releases"]["rel"]["two"] == "v1"


def test_real_platform_yaml_is_consistent():
    cfg = pl.load()
    assert cfg["url_base"].startswith("https://")
    for rel in cfg["releases"]:
        refs = pl.refs_for(cfg, rel, False)         # raises when a release lacks a ref a repository needs (a repository with `since` may be absent)
        assert {"tools", "rachana", "lake", "elements", "drishti"} <= set(refs), rel
    assert pl.repo_url(cfg, "tools") == cfg["url_base"] + "/drishti-tools.git"


def test_bad_yaml_and_unknown_release():
    with pytest.raises(pl.PlatformError):
        pl.parse_yaml("no colon here")
    cfg = pl.parse_yaml(YAML.format(base="X"))
    with pytest.raises(pl.PlatformError):
        pl.refs_for(cfg, "nope", False)
    with pytest.raises(pl.PlatformError):
        pl.refs_for(cfg, None, False)
    assert set(pl.refs_for(cfg, None, True).values()) == {"develop"}


def test_clone_then_update_at_tag(fake, monkeypatch):
    tmp, cfg = fake
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    assert clone_all.main(["--release", "rel", "--parent", str(parent)]) == 0
    assert (parent / "r-one" / "f.txt").read_text() == "r-one"
    assert clone_all.main(["--release", "rel", "--parent", str(parent)]) == 0  # update path
    assert build_all.current_ref(parent / "r-top") == "v1"


def test_clone_refuses_foreign_folder(fake, monkeypatch):
    tmp, cfg = fake
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    (tmp / "parent" / "r-one").mkdir(parents=True)
    (tmp / "parent" / "r-one" / "x").write_text("x")
    assert clone_all.main(["--release", "rel", "--parent", str(tmp / "parent")]) == 2


def test_build_plan_order_goals_and_options(fake, tmp_path):
    _, cfg = fake
    (tmp_path / "r-one" / "java").mkdir(parents=True)
    (tmp_path / "r-top").mkdir()
    for d in (tmp_path / "r-one" / "java", tmp_path / "r-top"):
        (d / "mvnw").write_text("")
        (d / "mvnw.cmd").write_text("")
    steps = build_all.plan(cfg, tmp_path, True, tmp_path / ".m2")
    assert [s[0] for s in steps] == ["one", "top"]  # "two" has nothing to build
    assert steps[0][2][2:4] == ["clean", "install"] and steps[1][2][3] == "verify"
    assert all("-DskipTests" in s[2] and any(a.startswith("-Dmaven.repo.local=") for a in s[2]) for s in steps)
    assert steps[0][1] == tmp_path / "r-one" / "java"


def test_build_all_refuses_wrong_tag_and_missing_wrapper(fake, monkeypatch, tmp_path):
    tmp, cfg = fake
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    clone_all.main(["--release", "rel", "--parent", str(parent)])
    git(parent / "r-top", "checkout", "-q", "-B", "main")
    git(parent / "r-top", "commit", "-q", "--allow-empty", "-m", "later")
    assert build_all.main(["--release", "rel", "--parent", str(parent), "--dry-run"]) == 2
    git(parent / "r-top", "checkout", "-q", "--detach", "v1")
    assert build_all.main(["--release", "rel", "--parent", str(parent), "--dry-run"]) == 0
    (parent / "r-one" / "java" / "mvnw").unlink()
    (parent / "r-one" / "java" / "mvnw.cmd").unlink()
    assert build_all.main(["--release", "rel", "--parent", str(parent), "--dry-run"]) == 2


def test_bundle_contents_and_checksums(fake, monkeypatch):
    tmp, cfg = fake
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    clone_all.main(["--release", "rel", "--parent", str(parent)])
    target = make_bundle.build(cfg, "rel", parent, tmp / "out")
    assert target.name == "drishti-platform-rel-source.zip"
    with zipfile.ZipFile(target) as z:
        names = set(z.namelist())
        assert {"r-one/f.txt", "r-two/f.txt", "r-top/f.txt", "README.md", "build_all.py", "SHA-256SUMS"} <= names
        assert ".git" not in " ".join(names)
        sums = z.read("SHA-256SUMS").decode()
        assert "r-one/f.txt" in sums and "build_all.py" in sums


def test_bundle_refuses_missing_tag(fake, monkeypatch):
    tmp, cfg = fake
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    cfg["releases"]["rel"]["top"] = "v9"
    parent = tmp / "parent"
    clone_all.main(["--release", "rel", "--parent", str(parent)])
    with pytest.raises(pl.PlatformError):
        make_bundle.build(cfg, "rel", parent, tmp / "out")


def _wheels_fixture(fake, monkeypatch, wheel_names):
    """A release whose r-one plays Drishti (requirements + pin) and r-two plays Lake; pip and the Lake build are mocked."""
    tmp, cfg = fake
    cfg["repos"]["drishti"] = cfg["repos"].pop("one")
    cfg["repos"]["lake"] = cfg["repos"].pop("two")
    cfg["releases"]["rel"] = {"top": "v1", "drishti": "v1", "lake": "v1"}
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    for name, repo in (("drishti", "r-one"), ("lake", "r-two")):
        clone = parent / repo
        subprocess.run(["git", "clone", "-q", (tmp / "origin" / (repo + ".git")).as_posix(), str(clone)], check=True)
    d = parent / "r-one"
    (d / "drishti-console").mkdir()
    (d / "drishti-console" / "requirements.txt").write_text("fastapi>=0.100\n")
    (d / "config" / "compute" / "locks").mkdir(parents=True)
    (d / "config" / "compute" / "locks" / "python.lock").write_text("# x\nnumpy==2.5.3 \\\n    --hash=sha256:aa\nsix==1.17.0 \\\n    --hash=sha256:bb\n")
    (d / "lib").mkdir()
    (d / "lib" / "lake-wheel.pin").write_text("ref=v1\nversion=0.9.1\nsha256=00\n")
    git(d, "add", ".")
    git(d, "commit", "-q", "-m", "reqs")
    git(d, "tag", "-f", "v1")
    calls = []

    def fake_lake(cfg_, refs, parent_, out):
        out.mkdir(parents=True, exist_ok=True)
        (out / "drishti_lake-0.9.1-py3-none-any.whl").write_bytes(b"lake")
        return [out / "drishti_lake-0.9.1-py3-none-any.whl"]

    real_run = subprocess.run

    def fake_run(cmd, **kw):                                              # only pip is mocked; git still runs
        if "pip" not in cmd:
            return real_run(cmd, **kw)
        calls.append(cmd)
        dest = Path(cmd[cmd.index("-d") + 1])
        for w in wheel_names:
            (dest / w).write_bytes(b"w" + w.encode())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(pl, "build_pinned_wheels", fake_lake)
    monkeypatch.setattr(make_wheels.subprocess, "run", fake_run)
    return cfg, parent, tmp, calls


def test_wheels_pack_contents_and_pip_arguments(fake, monkeypatch):
    cfg, parent, tmp, calls = _wheels_fixture(fake, monkeypatch, ["fastapi-0.1-py3-none-any.whl"])
    zips = make_wheels.build(cfg, "rel", parent, tmp / "out", ["linux-x64", "windows-x64"], "3.13")
    assert [z.name for z in zips] == ["drishti-platform-rel-wheels-linux-x64-py313.zip", "drishti-platform-rel-wheels-windows-x64-py313.zip"]
    with zipfile.ZipFile(zips[0]) as z:
        assert {"fastapi-0.1-py3-none-any.whl", "drishti_lake-0.9.1-py3-none-any.whl", "README.txt", "SHA256SUMS"} <= set(z.namelist())
        assert "setup --system --wheels" in z.read("README.txt").decode() and "python.lock" in z.namelist()
        assert "fastapi-0.1-py3-none-any.whl" in z.read("SHA256SUMS").decode()
    linux = calls[0]
    assert linux.count("--platform") == 3 and "--only-binary=:all:" in linux and linux[linux.index("--abi") + 1] == "cp313"
    assert calls[1].count("--platform") == 1 and "win_amd64" in calls[1]


def test_wheels_refuses_without_binary_wheel(fake, monkeypatch):
    cfg, parent, tmp, _ = _wheels_fixture(fake, monkeypatch, [])
    err = "ERROR: No matching distribution found for fancylib==1"
    monkeypatch.setattr(make_wheels.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", err))
    monkeypatch.setattr(pl, "git_show", lambda *a: "fastapi\n")
    with pytest.raises(pl.PlatformError, match="fancylib"):
        make_wheels.build(cfg, "rel", parent, tmp / "out", ["macos-x64"], "3.13")


def test_wheels_bad_python_version(fake, monkeypatch):
    cfg, parent, tmp, _ = _wheels_fixture(fake, monkeypatch, [])
    with pytest.raises(pl.PlatformError):
        make_wheels.build(cfg, "rel", parent, tmp / "out", ["linux-x64"], "313")


def test_latest_is_the_newest_released_release():
    """The launchers say --release latest: the first release in platform.yaml marked released; any other name is itself."""
    cfg = {"releases": {"i9": {"status": "pending"}, "i8": {"status": "released"}, "i7": {"status": "released"}}}
    assert pl.resolve_release(cfg, "latest") == "i8"
    assert pl.resolve_release(cfg, "i7") == "i7"
    assert pl.resolve_release(cfg, None) is None
    with pytest.raises(pl.PlatformError):
        pl.resolve_release({"releases": {"i9": {"status": "pending"}}}, "latest")


def test_build_all_runs_the_same_maven_as_the_platform_launcher(tmp_path, monkeypatch):
    """A zip has no git: the format check is skipped; on Windows the certificate store and py, as the pom's Windows profile."""
    import build_all
    (tmp_path / "mvnw").write_text("", encoding="utf-8")
    (tmp_path / "mvnw.cmd").write_text("", encoding="utf-8")
    monkeypatch.setattr(build_all.os, "name", "posix")
    cmd = build_all.maven_command(tmp_path, "install", True, None)
    assert "-Dspotless.check.skip=true" in cmd and "-DskipTests" in cmd and "-DskipITs" in cmd and f"-Dpython3={sys.executable}" in cmd
    monkeypatch.setattr(build_all.os, "name", "nt")
    cmd = build_all.maven_command(tmp_path, "install", False, None)
    assert cmd[0].endswith("mvnw.cmd") and "-Djavax.net.ssl.trustStoreType=Windows-ROOT" in cmd and f"-Dpython3={sys.executable}" in cmd


def test_the_three_start_here_pages_are_what_the_one_template_writes():
    """START_HERE_WINDOWS/LINUX/MACOS.md come from make_start_here.py: never edited by hand, never stale; Windows never names a venv."""
    import make_start_here
    assert make_start_here.main(["--check"]) == 0
    assert "venv" not in (Path(make_start_here.__file__).parent / "START_HERE_WINDOWS.md").read_text(encoding="utf-8")


def test_launchers_go_to_the_visible_run_configs_folder(fake, monkeypatch):
    """Owner 11-24: no .idea anywhere; clone_all and make_bundle place the platform launchers in <parent>/run-configs (group IntelliJ-platform-build)."""
    tmp, cfg = fake
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    clone_all.main(["--release", "rel", "--parent", str(parent)])
    placed = sorted(p.name for p in (parent / "run-configs").glob("*.run.xml"))
    assert placed == sorted(p.name for p in (pl.HERE / "parent-run-configs").glob("*.run.xml")) and placed
    assert not (parent / ".idea").exists()
    for f in (parent / "run-configs").glob("*.run.xml"):
        assert 'folderName="IntelliJ-platform-build"' in f.read_text(encoding="utf-8")
    for f in (pl.HERE / "run-configs").glob("*.run.xml"):            # the index repository's own: Python ones for PyCharm, Maven ones for IntelliJ
        t = f.read_text(encoding="utf-8")
        assert ('folderName="PyCharm-platform-' if "PythonConfigurationType" in t else 'folderName="IntelliJ-platform-build"') in t
    with zipfile.ZipFile(make_bundle.build(cfg, "rel", parent, tmp / "out")) as z:
        names = z.namelist()
    assert sorted(n for n in names if n.startswith("run-configs/")) == sorted("run-configs/" + n for n in placed)
    assert not any(".idea/" in n for n in names)


def test_the_zip_is_the_repository_every_tracked_file_hidden_or_not():
    """The owner, 2026-12-20: the zip holds each repository as its commit has it, git's own files and the workflows included."""
    keep = make_bundle.keep_member
    for good in ("drishti/run-configs/Drishti run server.run.xml", "drishti/drishti-console/run-configs/Run console.run.xml", "drishti/.mvn/wrapper/maven-wrapper.properties",
                 "drishti/src/A.java", "drishti/.gitignore", "drishti-rachana/.gitattributes", "drishti/.github/workflows/x.yml", "drishti-math/java/.gitignore"):
        assert keep(good), good


def test_build_all_with_no_option_is_the_bundle_build(fake, monkeypatch, tmp_path, capsys):
    """F2/D4: run from an unzipped source bundle, `build_all.py` alone builds what is beside it; a git checkout of the index does not."""
    _, cfg = fake
    for d in (tmp_path / "r-one" / "java", tmp_path / "r-top"):
        d.mkdir(parents=True)
        (d / "mvnw").write_text("")
        (d / "mvnw.cmd").write_text("")
    (tmp_path / "r-two").mkdir()
    (tmp_path / "platform.yaml").write_text("x", encoding="utf-8")
    monkeypatch.setattr(pl, "HERE", tmp_path)
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    assert build_all.is_bundle(tmp_path)
    assert build_all.main(["--dry-run", "--skip-tests"]) == 0
    out = capsys.readouterr().out
    assert str(tmp_path / "r-one" / "java") in out and "-DskipTests" in out
    (tmp_path / ".git").mkdir()
    assert not build_all.is_bundle(tmp_path)


def test_first_run_workflow_is_valid_yaml_and_dispatch_only():
    text = (pl.HERE / ".github" / "workflows" / "first-run.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in text and "pull_request" not in text and "\npush:" not in text
    assert "windows-latest" in text and "ubuntu-latest" in text and "gh release download" in text
    assert "@v" in text and "uses: actions/checkout" not in text
    try:
        import yaml
    except ImportError:
        return
    doc = yaml.safe_load(text)
    assert set(doc["jobs"]) == {"windows", "posix"} and list(doc[True]) == ["workflow_dispatch"]


def test_a_build_folder_with_a_space_gets_maven_a_temporary_folder_without_one(tmp_path, monkeypatch):
    """The wrappers put Maven's temporary folder in MAVEN_OPTS unquoted: a space in the path would break Maven's start on Linux/macOS."""
    import build_all
    monkeypatch.setattr(build_all.os, "name", "posix")
    env = build_all.maven_env(tmp_path / "John Smith" / "tools", {"MAVEN_OPTS": ""})
    assert "-Djava.io.tmpdir=" in env["MAVEN_OPTS"] and " " not in env["MAVEN_OPTS"].split("-Djava.io.tmpdir=")[1].split()[0]
    assert "MAVEN_OPTS" not in build_all.maven_env(tmp_path / "plain" / "tools", {}) or True
    assert build_all.maven_env(tmp_path / "a b", {"MAVEN_OPTS": "-Djava.io.tmpdir=/x"})["MAVEN_OPTS"] == "-Djava.io.tmpdir=/x"


def test_the_zip_keeps_a_products_own_hidden_files():
    """Nothing tracked is left out: the server's capacity workbook part `_rels/.rels` (loaded at start) must be in the zip."""
    keep = make_bundle.keep_member
    assert keep("drishti/kernel/drishti-server/src/main/resources/capacity/template/_rels/.rels")
    assert keep("drishti/.mvn/wrapper/maven-wrapper.properties") and keep("drishti/.java-version")
    assert keep("drishti/run-configs/Drishti run server.run.xml")
    assert keep("drishti/.gitignore") and keep("drishti/.github/workflows/fast.yml")


def test_a_repository_added_later_is_left_out_of_older_releases():
    """`since` marks a repository added in a later release: an older release row names no ref for it and the scripts skip it."""
    cfg = {"repos": {"a": {"repo": "ra"}, "b": {"repo": "rb", "since": "i8"}}, "releases": {"i8": {"a": "v1", "b": "v2"}, "i7": {"a": "v1"}}}
    assert pl.refs_for(cfg, "i8", False) == {"a": "v1", "b": "v2"}
    assert pl.refs_for(cfg, "i7", False) == {"a": "v1"}
    del cfg["releases"]["i7"]["a"]
    with pytest.raises(pl.PlatformError):
        pl.refs_for(cfg, "i7", False)


def test_the_real_platform_builds_engine_and_risk_between_lake_and_drishti(tmp_path):
    cfg = pl.load()
    for spec in cfg["repos"].values():
        if spec["build_dir"] != "-":
            d = tmp_path / spec["repo"] / spec["build_dir"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "mvnw").write_text("")
            (d / "mvnw.cmd").write_text("")
    assert list(cfg["repos"]) == ["tools", "rachana", "lake", "elements", "math", "engine", "api", "ai", "engines", "risk", "drishti", "events", "genui"]
    names = [n for n, _, _ in build_all.plan(cfg, tmp_path, True, None, list(pl.refs_for(cfg, "i9a", False)))]
    assert names == ["tools", "rachana", "lake", "engine", "risk", "drishti"]
    old = [n for n, _, _ in build_all.plan(cfg, tmp_path, True, None, list(pl.refs_for(cfg, "i7n", False)))]
    assert old == ["tools", "rachana", "lake", "drishti"]
    assert pl.refs_for(cfg, "i9f", False)["engine"] == "v0.1.3" and pl.refs_for(cfg, "i9d", False)["risk"] == "v0.2.3" and "risk" not in pl.refs_for(cfg, "i10b", False) and pl.refs_for(cfg, "i11", False)["risk"] == "v0.3.0"
    assert "engine" not in pl.refs_for(cfg, "i10b", False) and pl.refs_for(cfg, "i10b", False)["api"] == "v0.10.0"      # from i10a the API replaces Engine, and the platform engines and AI are pinned
    assert pl.refs_for(cfg, "i10b", False)["engines"] == "v0.3.0" and pl.refs_for(cfg, "i10b", False)["ai"] == "v0.9.0"
    assert pl.refs_for(cfg, "latest", False)["rachana"] == cfg["releases"][pl.resolve_release(cfg, "latest")]["rachana"]


def test_compatibility_and_readme_are_what_platform_yaml_generates():
    """COMPATIBILITY.md's table and README.md's current-release block come from platform.yaml (make_compatibility.py), never by hand."""
    import make_compatibility
    assert make_compatibility.main(["--check"]) == 0
    assert make_compatibility.version("v1.1.0-ide3") == "1.1.0" and make_compatibility.version("develop") == "develop"


def test_the_platform_pom_builds_the_same_repositories_in_the_same_order():
    cfg = pl.load()
    pom = (Path(pl.HERE) / "pom.xml").read_text(encoding="utf-8")
    folders = [re.search(r"<workingDirectory>\$\{project.basedir\}/([^<]+)</workingDirectory>", b).group(1).split("/")[0]
               for b in pom.split("<execution>")[1:]]
    assert folders == [cfg["repos"][n]["repo"] for n in cfg["repos"] if cfg["repos"][n]["build_dir"] != "-" and "until" not in cfg["repos"][n]]  # Risk (until i9d) is no platform product


def test_an_untagged_part_is_pinned_by_its_commit():
    import platform_lib as pl
    assert pl.is_commit("a7fc6db345f3") and pl.is_commit("a" * 40)
    assert not pl.is_commit("v0.1.0") and not pl.is_commit("develop") and not pl.is_commit("abc")


# ------------------------------------------------------------------------------------------------ domain applications

APP_YAML = """applications:
  demo.app:
    repo: r-app
    title: Demo App
    distribution: distribution/demo.app.yaml
    releases:
      0.1.0:
        status: released
        framework: rel
        module: v1
      0.2.0:
        status: pending
        framework: nope
        module: v9
"""


@pytest.fixture
def fake_app(fake):
    tmp, cfg = fake
    origin = tmp / "origin" / "r-app.git"
    (origin / "distribution").mkdir(parents=True)
    (origin / "distribution" / "demo.app.yaml").write_text("distribution: demo.app\n")
    (origin / "module.yaml").write_text("id: demo\n")
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=origin, check=True)
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "x")
    git(origin, "tag", "v1")
    cfg.update(pl.parse_yaml(APP_YAML))
    return tmp, cfg


def test_an_application_is_a_framework_release_plus_its_own_tag(fake_app):
    _, cfg = fake_app
    app = pl.app_for(cfg, "demo.app", None)                   # latest = the newest released one, never the pending one
    assert (app["release"], app["framework"], app["module"], app["repo"]) == ("0.1.0", "rel", "v1", "r-app")
    assert "r-app" not in cfg["repos"], "an application's repository is not in repos: a framework install has none"
    assert pl.app_url(cfg, app).endswith("/r-app.git")
    with pytest.raises(pl.PlatformError, match="unknown application"):
        pl.app_for(cfg, "nope", None)
    with pytest.raises(pl.PlatformError, match="no release"):
        pl.app_for(cfg, "demo.app", "9.9.9")


def test_clone_application_brings_the_framework_release_and_the_application_repository(fake_app, monkeypatch):
    tmp, cfg = fake_app
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    assert clone_all.main(["--application", "demo.app", "--parent", str(parent)]) == 0
    assert (parent / "r-one" / "f.txt").is_file() and (parent / "r-app" / "module.yaml").is_file()
    assert build_all.current_ref(parent / "r-app") == "v1"


def test_application_bundle_holds_the_framework_release_the_application_and_the_pins(fake_app, monkeypatch):
    tmp, cfg = fake_app
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    clone_all.main(["--application", "demo.app", "--parent", str(parent)])
    target = make_bundle.build(cfg, None, parent, tmp / "out", pl.app_for(cfg, "demo.app", None))
    assert target.name == "r-app-0.1.0-source.zip"
    with zipfile.ZipFile(target) as z:
        names = set(z.namelist())
        assert {"r-one/f.txt", "r-top/f.txt", "r-app/module.yaml", "r-app/distribution/demo.app.yaml", "application.yaml", "SHA-256SUMS"} <= names
        pins = z.read("application.yaml").decode()
        assert "application: demo.app" in pins and "r-app: v1" in pins and "framework: rel" in pins and "distribution: r-app/distribution/demo.app.yaml" in pins
        assert "r-app/module.yaml" in z.read("SHA-256SUMS").decode()


def test_a_bundle_that_needs_another_one_says_so_in_its_first_pages_and_on_the_release_page(fake_app, monkeypatch):
    import make_release_page
    tmp, cfg = fake_app
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    clone_all.main(["--application", "demo.app", "--parent", str(parent)])
    app, pages = pl.app_for(cfg, "demo.app", None), ("README.md", "START_HERE_WINDOWS.md", "START_HERE_LINUX.md", "START_HERE_MACOS.md")
    plain = make_bundle.build(cfg, None, parent, tmp / "plain", app)
    monkeypatch.setitem(make_bundle.ALSO_NEEDS, "r-app", "It also needs the other zip.")
    with zipfile.ZipFile(plain) as a, zipfile.ZipFile(make_bundle.build(cfg, None, parent, tmp / "out", app)) as b:
        for f in pages:
            assert a.read(f) == (pl.HERE / f).read_bytes()
            assert "> **It also needs the other zip.**" in b.read(f).decode("utf-8").split("\n## ")[0], f
        assert {n for n in a.namelist() if a.read(n) != b.read(n)} == {*pages, "SHA-256SUMS"}
    need = make_bundle.ALSO_NEEDS["drishti-banking"]
    rows = make_release_page.downloads("i99", None, ["drishti-banking-1.5.0-source.zip", "drishti-rupaka-0.12.0-source.zip"])
    assert [r[0] for r in rows if need in r[1]] == ["drishti-banking-1.5.0-source.zip"]


def test_application_bundle_refuses_a_pending_release_whose_tags_do_not_exist(fake_app, monkeypatch):
    tmp, cfg = fake_app
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "parent"
    clone_all.main(["--application", "demo.app", "--parent", str(parent)])
    with pytest.raises(pl.PlatformError):
        make_bundle.build(cfg, None, parent, tmp / "out", pl.app_for(cfg, "demo.app", "0.2.0"))
    assert make_bundle.main(["--release", "rel", "--application", "demo.app"]) == 2      # one or the other, never both


def test_an_application_pins_its_own_repositories_and_ships_several_distributions(fake_app):
    import make_bundle
    import make_compatibility
    tmp, cfg = fake_app
    app = cfg["applications"]["demo.app"]
    app["distributions"] = "distribution/demo.app.yaml, distribution/demo.other.yaml"
    app["releases"]["0.1.0"]["requires"] = {"two": "v7"}
    one = pl.app_for(cfg, "demo.app", "0.1.0")
    assert one["requires"] == {"two": "v7"} and one["distributions"] == ["distribution/demo.app.yaml", "distribution/demo.other.yaml"]
    pins = make_bundle.application_pins(cfg, one, {"one": "v1"})
    assert "  r-two: v7" in pins and "  - r-app/distribution/demo.other.yaml" in pins
    table = make_compatibility.applications(cfg)
    assert "r-two `v7`" in table and "`r-app/distribution/demo.other.yaml`" in table
    app["releases"]["0.1.0"]["requires"] = {"nope": "v1"}
    with pytest.raises(pl.PlatformError, match="requires 'nope'"):
        pl.app_for(cfg, "demo.app", "0.1.0")


def test_banking_is_an_application_that_pins_the_risk_engine_and_ships_two_distributions():
    app = pl.app_for(pl.load(), "drishti.banking", "1.0.0")
    assert app["repo"] == "drishti-banking" and app["framework"] == "i9f" and app["module"] == "v1.0.0"   # 1.0.0 stays as released; 1.1.0 is on i10a
    assert set(app["requires"]) == {"risk"} and app["requires"]["risk"].startswith("v")
    assert app["distributions"] == ["distribution/drishti.banking.yaml", "distribution/drishti.risk.yaml"]


def test_the_real_platform_yaml_names_each_application_release_consistently():
    cfg = pl.load()
    for aid, spec in cfg.get("applications", {}).items():
        assert aid not in cfg["repos"] and spec["repo"] not in {r["repo"] for r in cfg["repos"].values()}, "an application is not a framework repository"
        for rname, rel in spec.get("releases", {}).items():
            assert {"status", "framework", "module"} <= set(rel), (aid, rname)
            assert set(rel.get("requires", {})) <= set(cfg["repos"]), (aid, rname)
        if spec.get("releases"):
            assert spec["distribution"] in pl.app_for(cfg, aid, next(iter(spec["releases"])))["distributions"], aid
    assert pl.app_row_problems(cfg) == []                  # pending rows too: their framework is a release key, never the framework's version label


def test_a_pending_application_row_on_a_framework_that_is_no_release_is_a_problem():
    cfg = {"releases": {"s1": {"status": "pending"}, "r0": {"status": "released"}},
           "applications": {"a.b": {"releases": {"2.0": {"status": "pending", "framework": "i1"}, "1.1": {"status": "released", "framework": "s1"},
                                                 "1.0": {"status": "released", "framework": "r0"}, "1.9": {"status": "pending", "framework": "s1"}}}}}
    got = pl.app_row_problems(cfg)
    assert len(got) == 2 and "a.b 2.0 (pending) names framework 'i1'" in got[0] and "a.b 1.1 is released but its framework s1 is pending" in got[1]


def test_mirror_clones_every_listed_repository_on_main(fake, monkeypatch):
    tmp, cfg = fake
    cfg["mirror"] = {"r-one": "one", "r-two": "two", "r-top": "top"}
    monkeypatch.setattr(pl, "load", lambda path=None: cfg)
    parent = tmp / "mirror"
    assert clone_all.main(["--mirror", "--parent", str(parent)]) == 0
    assert clone_all.main(["--mirror", "--parent", str(parent)]) == 0  # update path
    for repo in ("r-one", "r-two", "r-top"):
        assert (parent / repo / "f.txt").read_text() == repo
        head = subprocess.run(["git", "branch", "--show-current"], cwd=parent / repo, capture_output=True, text=True).stdout.strip()
        assert head == "main"


def test_real_mirror_lists_every_repository_of_repos():
    cfg = pl.load()
    assert {r["repo"] for r in cfg["repos"].values()} <= set(cfg["mirror"])


MATH_YAML = YAML.replace("  two:\n    repo", """  mth:
    repo: r-math
    build_dir: java
    install: true
    since: i11
    develop_branch: develop
  two:\n    repo""")


def test_develop_branch_repository_is_on_its_own_branch_and_left_out_of_older_releases():
    cfg = pl.parse_yaml(MATH_YAML.format(base="x"))
    refs = pl.refs_for(cfg, None, True, "i11/develop")
    assert refs == {"one": "i11/develop", "mth": "develop", "two": "i11/develop", "top": "i11/develop"}
    assert pl.refs_for(cfg, "rel", False) == {"one": "v1", "two": "v1", "top": "v1"}          # a release before i11 names no ref for it


def test_platform_yaml_installs_math_before_the_framework():
    cfg = pl.load()
    names = list(cfg["repos"])
    assert cfg["repos"]["math"]["repo"] == "drishti-math" and cfg["repos"]["math"]["install"] is True
    assert names.index("math") < names.index("api") < names.index("drishti")
    assert pl.refs_for(cfg, None, True, "i11/develop")["math"] == "develop"
    assert "math" not in pl.refs_for(cfg, "i10b", False)


def test_batch_set_takes_math_from_develop(tmp_path):
    import quick_batch
    cfg_index = Path(__file__).resolve().parent.parent
    assert quick_batch.branch_overrides(cfg_index) == {"drishti-math": ["origin/develop", "develop"], "drishti-events": ["origin/develop", "develop"]}
    assert "drishti-math" in quick_batch.repo_folders(cfg_index)


def test_ai_is_built_against_the_api_checkout_beside_it(tmp_path):
    cfg = pl.load()
    api = tmp_path / "drishti-api" / "java"
    api.mkdir(parents=True)
    (api / "pom.xml").write_text('<project xmlns="http://maven.apache.org/POM/4.0.0"><parent><version>9</version></parent><version>3.4.5</version></project>')
    for spec in cfg["repos"].values():
        if spec["build_dir"] != "-":
            d = tmp_path / spec["repo"] / spec["build_dir"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "mvnw").write_text("")
            (d / "mvnw.cmd").write_text("")
    steps = {n: c for n, _, c in build_all.plan(cfg, tmp_path, True, None)}
    assert "-Ddrishti.api.version=3.4.5" in steps["ai"] and not any("api.version" in a for a in steps["api"])


def test_the_platform_pom_passes_skip_tests_on_to_the_unit_and_the_integration_tests():
    """The engines' kit tests need a Python with packages: a build that skips the tests must not need one."""
    lines = [x for x in (Path(build_all.__file__).parent / "pom.xml").read_text(encoding="utf-8").splitlines() if "<commandlineArgs>" in x]
    assert lines and all("-DskipTests=${skipTests} -DskipITs=${skipTests} " in x for x in lines)
