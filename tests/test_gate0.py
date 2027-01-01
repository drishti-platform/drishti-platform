# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/gate0.py and drill/hooks.py on small fake repositories: no build, no server."""
import hashlib
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "drill")]
import gate0  # noqa: E402
import hooks  # noqa: E402

PY = "py" + "test"          # the fake tests' skips, spelled so that this file adds none itself


def git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=develop", *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


def repo(parent: Path, name: str, files: dict[str, str]) -> Path:
    at = parent / name
    at.mkdir(parents=True)
    git(at, "init", "-q")
    commit(at, files)
    git(at, "branch", "main")
    return at


def commit(at: Path, files: dict[str, str]) -> str:
    for rel, text in files.items():
        (at / rel).parent.mkdir(parents=True, exist_ok=True)
        (at / rel).write_text(text, encoding="utf-8")
    git(at, "add", "-A")
    git(at, "commit", "-qm", "x")
    return git(at, "rev-parse", "HEAD")


def ctx(at: Path, **more):
    return types.SimpleNamespace(**{"repo": None, "root": at, "since": None, **more})


def test_one_checkout_is_judged_with_the_acknowledgements_elements_keeps(tmp_path):
    repo(tmp_path, "drishti-elements", {"docs/api-breaks.tsv": "old\tbehaviour\told\\(\t1.0.0\tn\n", "docs/api-breaks-ack.tsv": "old\tdrishti/a.py\tchecked: ok\tread\n"})
    repo(tmp_path, "drishti", {"a.py": "old()\n"})
    (_, ok, detail), = gate0.api_breaks(ctx(tmp_path, repo=tmp_path / "drishti", env=None))
    assert ok, detail


def test_line_caps_count_sources_and_leave_vendor_and_bundles(tmp_path):
    repo(tmp_path, "drishti", {"tools/code_cap.py": "CODE_LINE_CAP = 3\n", "a.py": "1\n2\n3\n", "vendor/b.py": "1\n" * 9, "drishti-console/web/c.py": "1\n" * 9})
    assert gate0.line_caps(ctx(tmp_path))[0][1]
    commit(tmp_path / "drishti", {"k.yaml": "a\n" * 4})
    (_, ok, detail), = gate0.line_caps(ctx(tmp_path))
    assert not ok and "drishti/k.yaml 4" in detail


def test_manifest_names_a_changed_and_an_unlisted_file(tmp_path):
    sha = hashlib.sha384(b"x\n").hexdigest()
    at = repo(tmp_path, "r", {"lib/MANIFEST.sha384": f"{sha}  a.txt\n", "lib/a.txt": "x\n"})
    assert gate0.manifests(ctx(tmp_path))[0][1]
    commit(at, {"lib/a.txt": "y\n", "lib/b.txt": "z\n"})
    (_, ok, detail), = gate0.manifests(ctx(tmp_path))
    assert not ok and "a.txt" in detail and "b.txt" in detail


def test_a_new_skip_needs_a_row_whose_reason_is_in_the_file(tmp_path):
    at = repo(tmp_path, "r", {"tools/skips-known.txt": "# c\n", "tests/test_a.py": "def test_a():\n    pass\n"})

    def skips():
        return gate0.skips(ctx(tmp_path, since="main"))[0]
    assert skips()[1]
    commit(at, {"tests/test_a.py": f"import pytest\n{PY}.importorskip('playwright.sync_api', reason='needs Playwright')\ndef test_a():\n    {PY}.skip('no docker')\n"})
    assert not skips()[1] and "r/tests/test_a.py" in skips()[2]
    commit(at, {"tools/skips-known.txt": "tests/test_a.py\tanother reason\tlead: why\n"})
    assert not skips()[1]
    commit(at, {"tools/skips-known.txt": "tests/test_a.py\tno docker\tlead: why\n"})
    assert skips()[1]
    git(at, "branch", "-f", "main")
    commit(at, {"tools/skips-known.txt": "# c\n"})                       # the row goes, the skip stays: a finding though no skip line was added
    assert not skips()[1]
    commit(at, {"tools/skips-known.txt": "tests/test_a.py no docker\n"})
    assert not skips()[1]


def test_the_house_playwright_line_needs_no_row(tmp_path):
    at = repo(tmp_path, "r", {"a": "1\n"})
    commit(at, {"tests/test_b.py": f'sync_api = {PY}.importorskip("playwright.sync_api", reason="needs Playwright (pip install playwright)")\n'})
    assert gate0.skips(ctx(tmp_path, since="main"))[0][1]


def test_each_start_of_a_leg_is_run_and_must_give_the_homes_modules(tmp_path):
    (_, ok, detail), = gate0.module_paths(ctx(ROOT.parent, repo=ROOT))
    assert ok and detail.startswith("3 starts"), detail
    line = 'DRISHTI_MODULES_HOME="$H/modules" DRISHTI_MODULES_HOME=/elsewhere python3 tools/drishti.py --settings s start all --home "$H"\n'
    at = repo(tmp_path, "idx", {"drill/legs/x.sh": line})          # the words are all there; what the server gets is wrong
    (_, ok, detail), = gate0.module_paths(ctx(tmp_path, repo=at))
    assert not ok and "x.sh:1 gives the server /elsewhere" in detail


def test_a_missing_jar_waives_only_the_entries_that_failed_for_it():
    jar = "quick: FAILED  generator a (0.1s): \nTraceback\nresolved.Unbuilt: the tools read where everything is from the kernel jar, and there is none: x\nresolved.Unbuilt: again, and there is none\n"
    end = "quick: FAILED: generator a in 1.0s\n"
    assert gate0.jarless(jar + end) == 1
    assert gate0.jarless(jar + "quick: FAILED  generator b (0.1s): \n1 file is stale\n" + end) == 0
    assert gate0.jarless("quick: FAILED  generator a (0.1s): \nresolved.Unbuilt: the resolver refused\n" + end) == 0
    block = "____ ERROR collecting tests/test_a.py ____\nE resolved.Unbuilt: ... and there is none\n"
    assert gate0.collection_jarless(block + "2 errors")
    assert not gate0.collection_jarless(block + "____ ERROR collecting tests/test_b.py ____\nE SyntaxError\n")
    assert not gate0.collection_jarless(block + "1 failed, 1 error")


def test_contract_literals_name_the_stale_assertion(tmp_path):
    repo(tmp_path, "drishti-api", {"java/pom.xml": "<engine.api.contract.version>0.1.12</engine.api.contract.version>\n"})
    repo(tmp_path, "drishti-rachana", {"java/rachana-core/src/main/java/com/ash/drishtiplatform/rachana/view/ViewModel.java": 'NEWEST = "1.9";\n',
                                       "python/tests/test_l.py": 'assert rachana.levels()["default"] == "1.9"\nassert vm["contract"] == "1.2"\n'})
    engines = repo(tmp_path, "drishti-platform-engines", {"g/PythonEngineTest.java": 'assertTrue(text.contains("api: \\"0.1.12\\""));\n'})
    assert gate0.literals(ctx(tmp_path))[0][1], gate0.literals(ctx(tmp_path))
    commit(engines, {"g/PythonEngineTest.java": 'assertTrue(text.contains("api: \\"0.1.3\\""));\n'})
    commit(tmp_path / "drishti-rachana", {"python/tests/test_l.py": 'assert rachana.levels()["default"] == "1.8"\nassert Grammar.DEFAULT_LEVEL == "1.8"   # gate0: pinned\n'})
    (_, ok, detail), = gate0.literals(ctx(tmp_path))
    assert not ok and "says 0.1.3, engine API contract is 0.1.12" in detail and "test_l.py:1 says 1.8" in detail and "test_l.py:2" not in detail


def test_a_pushed_worktree_of_a_repository_without_gates_keeps_its_name(tmp_path):
    at = repo(tmp_path, "drishti-engines", {"a": "1\n"})
    git(at, "worktree", "add", "-q", "--detach", str(tmp_path / "t" / "tree"))
    assert gate0.name_of(tmp_path / "t" / "tree") == gate0.name_of(at) == "drishti-platform-engines"


def test_a_repository_without_gates_is_named(tmp_path):
    repo(tmp_path, "bare", {"a": "1\n"})
    (_, ok, detail), = gate0.commit_tier(ctx(tmp_path, env=None, parent=None, unjudged=[]))
    assert ok and "NOT GUARDED" in detail and "bare" in detail


def test_a_commit_tier_keeps_its_whole_log_and_node_repositories_run_one_at_a_time_after(tmp_path, monkeypatch):
    for name, cmd in (("a-node", "node test.mjs"), ("b-py", "pytest -q")):
        repo(tmp_path, name, {"tools/gates.yaml": f"commit:\n  - {{name: x, run: {cmd}}}\n"})
    ran = []
    real = gate0.run
    monkeypatch.setattr(gate0, "run", lambda cmd, **k: real(cmd, **k) if "--repo" not in cmd else
                        ran.append(Path(cmd[cmd.index("--repo") + 1]).name) or (1, "first line\n" + "x\n" * 20 + "FAILED y"))
    monkeypatch.setattr(gate0, "base_of", lambda c, r: None)
    got = gate0.commit_tier(ctx(tmp_path, env={"TMPDIR": str(tmp_path / "tmp")}, parent=None, unjudged=[]))
    assert ran == ["b-py", "a-node"]
    log = tmp_path / "tmp" / "gate0" / "commit-b-py.log"
    assert log.read_text().startswith("first line") and str(log) in got[0][2]


def test_the_version_row_follows_the_cut(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(gate0, "run", lambda cmd, **k: seen.append(cmd) or (0, ""))
    monkeypatch.setattr(gate0.cutpy, "cut_commit", lambda *a: "s14 cut (drishti 1.0): versions, pins and manifests" if done else "")
    (tmp_path / "drishti" / ".git").mkdir(parents=True)
    done = False
    assert gate0.versions(ctx(tmp_path, release="s14"))[0][1] and "flip" in seen[-1] and "--dry-run" in seen[-1]
    done = True
    assert gate0.versions(ctx(tmp_path, release="s14r"))[0][1] and "check" in seen[-2] and "dates" in seen[-1]     # once cut: the literals, then the dates
    assert not gate0.versions(ctx(tmp_path, release="s99"))[0][1]


def test_the_written_site_file_is_recognised_and_a_hand_edit_is_not(tmp_path):
    f = tmp_path / "site" / "site.env"
    f.parent.mkdir()
    args = ["--release", "s15", "--write-site", str(f), "--bench-root", str(tmp_path / "b"), "--lanes-root", str(tmp_path / "l"), "--platform-root", str(tmp_path / "p"), "--python", sys.executable]
    assert gate0.main(args) == 0
    text = f.read_text()
    assert "export HEAVY_DURING_DRILL=1" in text and "<release>" not in text and os.access(f.parent / "bin" / "python3", os.X_OK)

    def lint(**env):
        return {r: ok for r, ok, _ in gate0.site_lint(ctx(tmp_path, env={"DRILL_SITE_ENV": str(f), "HEAVY_DURING_DRILL": "1", **env}))}
    assert all(lint().values())
    assert not lint(DRILL_SKIPS="off")["no relaxing override"] and not lint(DRILL_KILL_MIN_app1="0")["no relaxing override"]
    f.write_text(text + "export DRILL_LOG_DIR=/x\n")
    got = lint()
    assert not got["site file generated"] and not got["DRILL_LOG_DIR"]


def test_cut_list_against_the_heads(tmp_path):
    root = tmp_path / "root"
    at = repo(root, "r", {"a": "1\n"})
    heads = tmp_path / "shas.txt"
    heads.write_text(f"r r s15/cut {git(at, 'rev-parse', 'HEAD')}\n")
    c = ctx(root, heads=str(heads), env={})
    assert gate0.cut_list(c)[0][1]
    commit(at, {"a": "2\n"})
    assert not gate0.cut_list(c)[0][1]
    assert not gate0.cut_list(ctx(root, heads=None, env={}))[0][1]


def test_confidentiality_without_a_publication_checkout_is_red(tmp_path):
    assert not gate0.confidentiality(ctx(tmp_path, env={}))[0][1]


def test_tree_mode_ends_red_on_a_finding(tmp_path):
    at = repo(tmp_path, "r", {"a.py": "1\n" * 2501})
    assert gate0.main(["--tree", "--repo", str(at), "--only", "line-caps"]) == 1
    with pytest.raises(SystemExit):
        gate0.main(["--tree", "--repo", str(at), "--only", "nothing"])


def test_pre_push_judges_the_range_as_a_whole_in_a_worktree_under_tmpdir(tmp_path, monkeypatch, capsys):
    at = repo(tmp_path, "r", {"tests/test_a.py": "def test_a():\n    pass\n"})
    old = git(at, "rev-parse", "HEAD")
    bad = commit(at, {"tests/test_a.py": f"import pytest\n\n@{PY}.mark.skip('later')\ndef test_a():\n    pass\n"})
    good = commit(at, {"tools/skips-known.txt": "tests/test_a.py\tlater\tlead: why\n"})
    assert hooks.pre_push(at, [f"refs/heads/develop {good} refs/heads/develop {old}"]) == 0          # the row came a commit later: the range holds it
    trees = []
    real = gate0.main
    monkeypatch.setattr(gate0, "main", lambda argv: trees.append(argv[2]) or real(argv))
    tmp = tmp_path / "bench-tmp"
    tmp.mkdir()
    monkeypatch.setattr(hooks.tempfile, "tempdir", str(tmp))
    assert hooks.pre_push(at, [f"refs/heads/develop {bad} refs/heads/develop {old}"]) == 1          # not what is checked out: a worktree
    assert trees[0].startswith(str(tmp)) and not list(tmp.iterdir())
    assert "NOT pushed" in capsys.readouterr().out
    assert hooks.pre_push(at, [f"refs/heads/x {bad} refs/heads/x {old}"]) == 0          # not develop


def test_install_writes_pre_push_only_and_leaves_a_foreign_one(tmp_path):
    clones = tmp_path / "c"
    a = repo(clones, "a", {"f": "1\n"})
    b = repo(clones, "b", {"f": "1\n"})
    (b / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n")
    assert hooks.install(clones, sys.executable, tmp_path / "bench") == 1
    text = (a / ".git" / "hooks" / "pre-push").read_text()
    assert hooks.OURS in text and f"TMPDIR={tmp_path}/bench/tmp" in text and f"--siblings {clones}" in text
    assert not (a / ".git" / "hooks" / "post-merge").exists() and (b / ".git" / "hooks" / "pre-push").read_text() == "#!/bin/sh\n"


def test_a_lanes_repository_goes_only_when_every_repository_has_merged_it(tmp_path, monkeypatch):
    monkeypatch.delenv("DRISHTI_LOCAL_MAVEN_REPO", raising=False)
    clones, bench = tmp_path / "c", tmp_path / "bench"
    for name in ("a", "b"):
        at = repo(clones, name, {"f": "1\n"})
        git(at, "checkout", "-qb", "s15/lane")
        commit(at, {"g": "1\n"})
        git(at, "checkout", "-q", "develop")
    (bench / "s15-lane-m2").mkdir(parents=True)
    git(clones / "a", "merge", "-q", "--no-ff", "s15/lane")
    assert (bench / "s15-lane-m2").is_dir() and hooks.lane_done(bench / "s15-lane-m2", clones) == 1
    git(clones / "b", "merge", "-q", "--no-ff", "s15/lane")
    monkeypatch.setenv("DRISHTI_LOCAL_MAVEN_REPO", str(bench / "s15-lane-m2"))
    assert hooks.lane_done(bench / "s15-lane-m2", clones) == 1
    monkeypatch.delenv("DRISHTI_LOCAL_MAVEN_REPO")
    for drills in ("x-drill-m2", "s14r-m2"):
        (bench / drills).mkdir()
        assert hooks.lane_done(bench / drills, clones) == 1
    (bench / "other-m2").mkdir()
    assert hooks.lane_done(bench / "other-m2", clones) == 1          # no branch shows it merged
    assert hooks.lane_done(bench / "s15-lane-m2", clones) == 0 and not (bench / "s15-lane-m2").exists()


def test_a_packed_module_the_legs_make_is_waived_like_the_jar_and_nothing_else():
    packed = "quick: FAILED  pytest --collect-only of 2 changed test file(s) (1s): \nitlake: /x/modules hold no banking package: pack and install first (tools/app.py pack)\n"
    jar = "quick: FAILED  generator a (0.1s): \nresolved.Unbuilt: the kernel jar, and there is none: x\n"
    assert gate0.jarless(packed + jar + "quick: FAILED: a, b in 2s\n") == 2
    assert gate0.jarless(packed + "quick: FAILED  generator c (0.1s): \n1 file is stale\n") == 0
    assert gate0.collection_jarless("____ ERROR collecting tests/test_a.py ____\nE SystemExit: itlake: ... pack and install first\n1 error")
    stale = "quick: FAILED  pytest --collect-only of 219 changed test file(s) (2.4s): ! _pytest.outcomes.Exit: the modules are not current:\n"
    assert gate0.jarless(stale) == 1                                         # stale module packages: the framework leg packs them again


def test_the_framework_readiness_leaves_the_boms_of_leg_libs_to_the_framework_leg():
    lake = "drill: pre-check failed: the BOM com.ash.drishtiplatform.lake:lake-bom:0.11.3 is not in the Maven repository /m2 (lake-bom-0.11.3.pom missing)\n"
    tools = "drill: pre-check failed: the BOM com.ash.drishtiplatform.tools:tools-bom:1.3.1 is not in the Maven repository /m2\n"
    ok, why = gate0.readiness(1, lake)
    assert ok and "NOT judged here: lake" in why and "leg libs" in why
    ok, why = gate0.readiness(1, lake + tools)                                  # Tools comes from wave0: still judged
    assert not ok and "tools-bom" in why and "lake-bom" not in why
    assert not gate0.readiness(1, "drill: pre-check failed: pyarrow is missing\n")[0] and gate0.readiness(0, "") == (True, "ok")


def test_a_rolling_run_reports_the_quiet_machine_and_needs_no_stack_snapshot_without_the_upgrade(monkeypatch, tmp_path):
    import preflight
    import room
    busy = [("no heavy slot held", False, "1: heavy-1"), ("no ticket queued", True, "none"), ("no foreign JVM", False, "2: pid 9"), ("disk", False, "full")]
    monkeypatch.setattr(preflight, "rows", lambda *a, **k: busy[:])
    monkeypatch.setattr(preflight, "judged", lambda *a, **k: [])
    drill = {n: ok for n, ok, _ in gate0.machine(ctx(tmp_path, release="s15", start=False, run=None, environ={}, env={}, rolling=False))}
    assert not drill["no heavy slot held"] and not drill["no foreign JVM"]
    got = {n: (ok, d) for n, ok, d in gate0.machine(ctx(tmp_path, release="s15roll", start=False, run=None, environ={}, env={}, rolling=True))}
    assert got["no heavy slot held"][0] and got["no foreign JVM"][0] and "NOT judged in a rolling run" in got["no foreign JVM"][1] and not got["disk"][0]
    snap = [("release settings", True, "x"), ("stack snapshot of the upgrade proof", False, "none")]
    monkeypatch.setattr(room, "check", lambda env: snap[:])
    fn = gate0.side_legs
    assert not dict((n, ok) for n, ok, _ in fn(ctx(tmp_path, env={}, rolling=False)))["stack snapshot of the upgrade proof"]
    assert dict((n, ok) for n, ok, _ in fn(ctx(tmp_path, env={}, rolling=True)))["stack snapshot of the upgrade proof"]
    assert not dict((n, ok) for n, ok, _ in fn(ctx(tmp_path, env={}, rolling=True, with_upgrade=True)))["stack snapshot of the upgrade proof"]
    assert '"--rolling"' in (ROOT / "drill" / "rolling.py").read_text()
