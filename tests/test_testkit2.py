# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Test kit part 2: the guards generator-registry, parse and leg-commands, quick.py merge and batch, the metrics writer and report. Each guard has a
failing fixture beside its passing one. Pure Python and git: no Maven, no server, no network."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "guards"))
sys.path.insert(0, str(ROOT))
import generator_registry  # noqa: E402
import guard_lib as gl  # noqa: E402
import leg_commands  # noqa: E402
import parse_check  # noqa: E402
import quick  # noqa: E402
import quick_batch  # noqa: E402
import quick_metrics  # noqa: E402
from test_guards import git_repo, run, write  # noqa: E402

HDR = "# Copyright (c) 2026 Ashutosh Sinha\n"
CHECKER = HDR + "import argparse\nap = argparse.ArgumentParser()\nap.add_argument('--check', action='store_true')\n"


def tree_of(tmp_path, files, name="demo"):
    write(tmp_path, {f"{name}/{k}": v for k, v in files.items()})
    return gl.FsTree(tmp_path / name, name)


# ---------------------------------------------------------------------------------------------------------------- generator registry
GATES = "repo: demo\ngenerators:\n  - name: icons\n    run: python3 tools/icons.py --check\n"


def test_generator_registry_passes_when_every_check_script_is_listed(tmp_path):
    t = tree_of(tmp_path, {"tools/gates.yaml": GATES, "tools/icons.py": CHECKER, "tools/plain.py": HDR + "print(1)\n"})
    assert generator_registry.check_tree("demo", t) == []


def test_generator_registry_fails_for_an_unlisted_generator_a_missing_script_and_a_line_without_check(tmp_path):
    t = tree_of(tmp_path, {"tools/gates.yaml": GATES + "  - name: gone\n    run: python3 tools/gone.py --check\n  - name: nocheck\n    run: python3 tools/icons.py\n",
                           "tools/icons.py": CHECKER, "tools/other_gen.py": CHECKER, "web/gen.mjs": "if (process.argv.includes('--check')) {}\n"})
    msgs = [f.line() for f in generator_registry.check_tree("demo", t)]
    assert any("tools/other_gen.py: accepts --check" in m for m in msgs)
    assert any("web/gen.mjs: accepts --check" in m for m in msgs)
    assert any("generator gone: tools/gone.py does not exist" in m for m in msgs)
    assert any("generator nocheck: the run line has no --check" in m for m in msgs)


def test_generator_registry_exempt_needs_a_reason_and_silences_the_script(tmp_path):
    ok = GATES + "exempt:\n  - path: tools/other_gen.py\n    reason: a one-off converter, not a generator\n"
    t = tree_of(tmp_path, {"tools/gates.yaml": ok, "tools/icons.py": CHECKER, "tools/other_gen.py": CHECKER})
    assert generator_registry.check_tree("demo", t) == []
    t = tree_of(tmp_path, {"tools/gates.yaml": GATES + "exempt:\n  - path: tools/other_gen.py\n", "tools/other_gen.py": CHECKER}, "demo2")
    assert any("needs a path and a reason" in f.message for f in generator_registry.check_tree("demo2", t))


def test_generator_registry_does_not_read_tests_and_counts_a_merge_entry_as_listed(tmp_path):
    g = GATES + "merge:\n  - name: m\n    run: python3 tools/other_gen.py --check\n"
    t = tree_of(tmp_path, {"tools/gates.yaml": g, "tools/icons.py": CHECKER, "tools/other_gen.py": CHECKER, "tests/test_x.py": CHECKER})
    assert generator_registry.check_tree("demo", t) == []


# ---------------------------------------------------------------------------------------------------------------- parse
def test_parse_passes_for_good_files_and_skips_fixtures(tmp_path):
    t = tree_of(tmp_path, {"tools/gates.yaml": GATES, "a.py": "x = 1\n", "d/a.json": '{"a": 1}', "tests/fixtures/broken.py": "def (:\n", "vendor/x/broken.json": "{"})
    assert parse_check.check_tree("demo", t) == []


def test_parse_fails_for_a_python_file_a_json_file_and_a_gate_table_that_do_not_parse(tmp_path):
    t = tree_of(tmp_path, {"tools/gates.yaml": "repo: demo\ncommit:\n  - name: x\n", "tests/test_a.py": "def test_a(:\n    pass\n", "d/a.json": '{"a": '})
    msgs = {f.path: f.message for f in parse_check.check_tree("demo", t)}
    assert "does not parse" in msgs["tests/test_a.py"] and "does not parse" in msgs["d/a.json"]
    assert "needs a name and a run line" in msgs["tools/gates.yaml"]


def test_parse_exempt_silences_a_file_on_purpose(tmp_path):
    t = tree_of(tmp_path, {"tools/gates.yaml": GATES + "exempt:\n  - path: legacy/*.py\n    reason: py2 sample\n", "legacy/a.py": "print 1\n"})
    assert parse_check.check_tree("demo", t) == []


# ---------------------------------------------------------------------------------------------------------------- leg commands
TREE = {"module": ["pack", "verify"], "build": ["sdk", "jar"], "doctor": [], "sutra": ["lint"]}


def test_leg_calls_finds_the_group_and_command_and_skips_variables_paths_and_comments():
    text = ('python3 tools/drishti.py module verify "$d" --jar x\n# python3 tools/drishti.py nothing here\n'
            'python3 tools/drishti.py --settings s.ini build sdk --framework\npython3 tools/drishti.py doctor --server\npython3 drishti.py $CMD x\n')
    assert [(g, c) for _, g, c in leg_commands.leg_calls(text)] == [("module", "verify"), ("build", "sdk"), ("doctor", None)]
    assert leg_commands.leg_calls('S=(tools/drishti.py --settings "$P/a.ini,$P/b.ini"); C=(--cluster x)\n') == []        # an assignment after the call is no group


def test_leg_commands_pass_and_fail_against_a_command_tree(tmp_path):
    good = tmp_path / "legs" / "a.sh"
    bad = tmp_path / "legs" / "b.sh"
    write(tmp_path, {"legs/a.sh": "python3 tools/drishti.py module verify x\npython3 tools/drishti.py build sdk\n",
                     "legs/b.sh": "python3 tools/drishti.py module nonsense x\npython3 tools/drishti.py frobnicate\n", "tree.json": json.dumps(TREE)})
    assert leg_commands.check(gl.RepoSet(None), [str(good)], str(tmp_path / "tree.json"))[0] == []
    f, _ = leg_commands.check(gl.RepoSet(None), [str(bad)], str(tmp_path / "tree.json"))
    assert len(f) == 2 and "no command 'nonsense'" in f[0].message and "no group 'frobnicate'" in f[1].message
    r = run(ROOT / "guards" / "leg_commands.py", "--legs", bad, "--tree", tmp_path / "tree.json")
    assert r.returncode == 1 and "frobnicate" in r.stdout


def test_leg_commands_walks_the_real_parser_of_a_framework_clone_and_never_passes_by_not_looking(tmp_path):
    parser = ("import argparse\ndef build_parser():\n    ap = argparse.ArgumentParser()\n    g = ap.add_subparsers(dest='group')\n"
              "    m = g.add_parser('module').add_subparsers(dest='cmd')\n    m.add_parser('verify')\n    g.add_parser('doctor')\n    return ap\n")
    write(tmp_path, {"drishti/tools/drishti.py": parser, "legs/a.sh": "python3 tools/drishti.py module verify x\n", "legs/b.sh": "python3 tools/drishti.py module pack x\n"})
    rs = gl.RepoSet(tmp_path)
    assert leg_commands.check(rs, [str(tmp_path / "legs" / "a.sh")])[0] == []
    f, _ = leg_commands.check(rs, [str(tmp_path / "legs" / "b.sh")])
    assert len(f) == 1 and "no command 'pack'" in f[0].message
    f, _ = leg_commands.check(gl.RepoSet(tmp_path / "nowhere"), [str(tmp_path / "legs" / "a.sh")])
    assert len(f) == 1 and "no framework clone" in f[0].message
    f, notes = leg_commands.check(gl.RepoSet(None), [], None)
    assert f == [] and "no drill/ leg files" in notes[0]


# ---------------------------------------------------------------------------------------------------------------- quick merge
def merge_repo(tmp_path, merge_yaml, files=None):
    return git_repo(tmp_path / "demo", {"tools/gates.yaml": "repo: demo\nmerge:\n" + merge_yaml, "a.txt": "x", **(files or {})})


def qmerge(repo, *args, env=None):
    return run(ROOT / "quick.py", "merge", "--repo", repo, "--no-doctor", "--no-heavy", *args, env=env)


def test_quick_merge_runs_the_entries_reports_the_budget_and_fails_on_a_red_entry(tmp_path):
    repo = merge_repo(tmp_path, '  - name: green\n    run: python3 -c "pass"\n  - name: red\n    run: python3 -c "raise SystemExit(3)"\n')
    r = qmerge(repo)
    assert r.returncode == 1 and "ok      merge green" in r.stdout and "FAILED  merge red" in r.stdout
    assert "merge tier" in r.stdout and "of 600 s budget" in r.stdout
    g = merge_repo(tmp_path / "g", '  - name: green\n    run: python3 -c "pass"\n')
    assert qmerge(g).returncode == 0


def test_quick_merge_fills_changed_modules_and_refuses_an_unfillable_template_and_unmet_needs(tmp_path):
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": "repo: demo\nmerge:\n  - name: mods\n    run: python3 -c \"print('<changed modules>')\" # x\n"
                                          "  - name: pfx\n    run: python3 -c \"pass\" <prefix>\n  - name: needs\n    run: python3 -c \"pass\"\n    needs: env:DRISHTI_NOT_SET_ANYWHERE\n",
                                          "java/mod-a/pom.xml": "<p/>", "java/mod-a/src/A.java": "class A {}"})
    write(repo, {"java/mod-a/src/B.java": "class B {}"})
    r = qmerge(repo)
    out = r.stdout
    assert r.returncode == 1 and "no java module changed" not in out
    assert "ok      merge mods" in out
    assert "FAILED  merge pfx" in out and "needs --prefix" in out
    assert "REFUSED: needs DRISHTI_NOT_SET_ANYWHERE set" in out
    assert "planned" in qmerge(repo, "--dry-run").stdout


def test_quick_merge_skips_a_path_gated_entry_and_a_module_entry_with_no_module_changed(tmp_path):
    repo = merge_repo(tmp_path, '  - name: java-only\n    run: python3 -c "raise SystemExit(5)"\n    paths: ["**/*.java"]\n  - name: mods\n    run: python3 -c "raise SystemExit(6)" <changed modules>\n')
    r = qmerge(repo)
    assert r.returncode == 0 and "java-only" not in r.stdout and "skipped merge mods" in r.stdout


def test_quick_merge_fails_when_the_owner_settings_folder_changes_and_writes_a_metrics_line(tmp_path):
    envs = tmp_path / "owner-envs"
    write(tmp_path, {"owner-envs/dev.ini": "a=1\n"})
    repo = merge_repo(tmp_path, f'  - name: touches\n    run: python3 -c "open(\'{envs}/dev.ini\', \'w\').write(\'b=2\')"\n')
    metrics = tmp_path / "cache" / "metrics.jsonl"
    metrics.parent.mkdir()
    r = qmerge(repo, env={"DRISHTI_OWNER_ENVS": str(envs), "DRISHTI_METRICS": str(metrics)})
    assert r.returncode == 1 and "FAILED  owner envs unchanged" in r.stdout and "dev.ini" in r.stdout
    row = json.loads(metrics.read_text().splitlines()[-1])
    assert row["tier"] == "1" and row["repository"] == "demo" and row["rc"] == 1 and {"lane", "sha", "wait_s", "run_s", "build_kind"} <= row.keys()


def test_quick_merge_calls_heavy_sh_with_the_quick_flag_for_a_quick_entry(tmp_path):
    fake = tmp_path / "heavy.sh"
    fake.write_text('#!/usr/bin/env bash\necho "[heavy.sh] quick slot 00:00:00: $*" >&2\necho "HEAVY_QUICK=${HEAVY_QUICK:-no}" > "$MARK"\nexec "$@"\n')
    fake.chmod(0o755)
    repo = merge_repo(tmp_path, '  - name: q\n    run: python3 -c "pass"\n    heavy: quick\n  - name: s\n    run: python3 -c "pass"\n    heavy: slot\n')
    mark = tmp_path / "mark"
    r = run(ROOT / "quick.py", "merge", "--repo", repo, "--no-doctor", env={"DRISHTI_HEAVY": str(fake), "MARK": str(mark)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert mark.read_text().strip() == "HEAVY_QUICK=no"       # the last call was the slot entry: no quick flag


# ---------------------------------------------------------------------------------------------------------------- metrics
def test_metrics_append_read_summary_and_table_flag_an_over_budget_tier(tmp_path):
    f = tmp_path / "m" / "metrics.jsonl"
    f.parent.mkdir()
    for run_s, rc in ((10, 0), (20, 0), (200, 1)):
        assert quick_metrics.append("0", "demo", "abc", run_s, rc, target=f)
    quick_metrics.append("1", "demo", "abc", 100, 0, wait_s=400, build_kind="incremental", target=f)
    quick_metrics.append("2", "batch-set", "abc", 100, 0, build_kind="chain", target=f)
    f.write_text(f.read_text() + "{torn line\n")
    rows = quick_metrics.read(f)
    s = quick_metrics.summary(rows)
    assert len(rows) == 5 and s["0"]["median_s"] == 20 and s["0"]["failed"] == 1 and s["0"]["over_budget"] == 1 and s["builds_per_merge"] == 1.0
    assert quick_metrics.append("0", "demo", "abc", 1, 0, target=tmp_path / "nofolder" / "m.jsonl") is None
    text = quick_metrics.table(rows)
    assert "0 commit" in text and "FLAG: heavy queue wait median 400" in text and quick_metrics.read(f, lane="nobody") == []


def test_quick_metric_and_report_commands(tmp_path):
    f = tmp_path / "metrics.jsonl"
    env = {"DRISHTI_METRICS": str(f)}
    assert run(ROOT / "quick.py", "metric", "--tier", "0", "--repository", "demo", "--run-s", "12.5", env=env).returncode == 0
    r = run(ROOT / "quick.py", "report", "--batch", tmp_path / "none", env=env)
    assert r.returncode == 0 and "0 commit" in r.stdout and "no measure over its target" in r.stdout
    assert json.loads(run(ROOT / "quick.py", "report", "--json", "--batch", tmp_path, env=env).stdout)["runs"] == 1


# ---------------------------------------------------------------------------------------------------------------- the batch set
def fake_parent(tmp_path):
    fw = git_repo(tmp_path / "parent" / "drishti", {"lib/drishti-server-2.9.12-exec.jar": "JAR", "lib/lake-wheel.pin": "ref=v0.9.5\nversion=0.9.5\nsha256=ab\n",
                                                    "sdk/settings.xml": "<s/>", "modules/first-party.yaml": "a: 1\n", "modules/core.dmod": "DMOD",
                                                    "vendor/drishti-elements/4.0.0/drishti-elements.json": '{"version": "4.0.0"}', "vendor/drishti-elements/4.0.0/a.js": "x"})
    git_repo(tmp_path / "parent" / "drishti-tools", {"README.md": "x"})
    return tmp_path / "parent"


def test_batch_build_set_writes_the_plans_batch_json_env_sh_the_current_link_and_keeps_two_sets(tmp_path):
    parent, root = fake_parent(tmp_path), tmp_path / "i11-batch"
    for _ in range(3):
        assert quick_batch.build_set(ROOT, parent, root, ["HEAD"], skip_build=True, python=sys.executable) == 0
    try:
        assert quick_batch.set_ids(root) == ["B02", "B03"] and (root / "current").resolve() == (root / "B03").resolve()
        doc = json.loads((root / "current" / "BATCH.json").read_text())
        assert doc["batch"] == "B03" and set(doc["repositories"]) == {"drishti", "drishti-tools"} and len(doc["repositories"]["drishti"]) == 40
        assert doc["jar"]["file"] == "drishti-server-2.9.12-exec.jar" and len(doc["jar"]["sha256"]) == 64
        assert doc["sdk"]["files"] == 1 and doc["dmods"] == {"core.dmod": gl.sha256(b"DMOD")} and doc["first_party_yaml"]
        assert doc["pack"]["elements"]["label"] == "4.0.0" and len(doc["pack"]["elements"]["tree_sha256"]) == 64
        assert doc["lake"]["wheel_ref"] == "v0.9.5" and doc["lake"]["wheel_sha256"] == "ab" and doc["m2"] == "m2"
        assert not os.access(root / "B03" / "BATCH.json", os.W_OK)                        # chmod -R a-w
        lane = tmp_path / "lane"
        (lane / "drishti-tools").mkdir(parents=True)
        probe = ("source \"$1/env.sh\" \"$2\" && echo \"$BATCH|$DRISHTI_ENVS|$DRISHTI_TOOLS_HOME|$DRISHTI_FRAMEWORK|$DRISHTI_BATCH_JAR|$DRISHTI_LAKE_WHEEL|$DRISHTI_FRAMEWORK_VERSION|$DRISHTI_PORT_BASE|$MAVEN_OPTS\"")
        r = subprocess.run(["bash", "-c", probe, "x", str(root / "current"), str(lane)], capture_output=True, text=True, env={**os.environ, "DRISHTI_PYTHON": sys.executable})
        assert r.returncode == 0, r.stderr
        batch, envs, tools, fw, jar, wheel, ver, port, mvn = r.stdout.strip().split("|")
        assert envs == f"{lane}/envs" and tools == f"{lane}/drishti-tools"                 # the lane's own worktree wins
        assert fw == f"{batch}/src/drishti" and jar.endswith("drishti-server-2.9.12-exec.jar") and wheel.endswith("lib/wheels/drishti_lake-0.9.5-py3-none-any.whl")
        assert ver == "2.9.12" and 20000 <= int(port) < 28000 and f"maven.repo.local.tail={batch}/m2" in mvn
        assert subprocess.run(["bash", "-n", str(root / "current" / "env.sh")]).returncode == 0
        refused = run(ROOT / "quick.py", "doctor", "--repo", ROOT, env={"TMPDIR": str(Path.home()), "DRISHTI_ENVS": str(tmp_path / "e"), "DRISHTI_PYTHON": sys.executable, "BATCH": str(root / "current")})
        assert "REFUSED" not in refused.stdout or "batch's jar" not in refused.stdout
        assert any("batch 'B03'" in l or "batch B03" in l for l in quick_batch.describe(root / "current"))
    finally:
        quick_batch._writable(root)


def test_batch_set_finds_a_clone_by_repository_name_or_origin_url_not_by_folder_name(tmp_path):
    parent = tmp_path / "parent"
    git_repo(parent / "drishti-engines", {"README.md": "x"})                                   # the host's folder; platform.yaml's repository is drishti-platform-engines
    git_repo(parent / "other", {"README.md": "y"})
    subprocess.run(["git", "-C", str(parent / "drishti-engines"), "remote", "add", "origin", "https://github.com/drishti-platform/drishti-platform-engines.git"], check=True)
    assert quick_batch.find_clone(parent, "drishti-platform-engines", "https://github.com/drishti-platform") == parent / "drishti-engines"
    assert quick_batch.find_clone(parent, "drishti-risk") is None
    (tmp_path / "dest").mkdir()
    shas = quick_batch.clone_set(parent, tmp_path / "dest", ["drishti-platform-engines"], ["HEAD"], "https://github.com/drishti-platform")
    assert set(shas) == {"drishti-platform-engines"} and (tmp_path / "dest" / "drishti-platform-engines" / "README.md").is_file()


def test_batch_env_exports_the_drills_python_overlay_and_playwright_path(tmp_path):
    parent, root = fake_parent(tmp_path), tmp_path / "i11-batch"
    assert quick_batch.build_set(ROOT, parent, root, ["HEAD"], skip_build=True, python=sys.executable) == 0
    try:
        probe = 'source "$1/env.sh" "$2" && echo "$DRILL_PYOVERLAY|$PLAYWRIGHT_BROWSERS_PATH|$PYTHONPATH"'
        lane = tmp_path / "lane"
        lane.mkdir()
        r = subprocess.run(["bash", "-c", probe, "x", str(root / "current"), str(lane)], capture_output=True, text=True,
                           env={**{k: v for k, v in os.environ.items() if k not in ("DRILL_PYOVERLAY", "PLAYWRIGHT_BROWSERS_PATH", "DRISHTI_LAKE_WHEEL")}, "DRISHTI_PYTHON": sys.executable, "HOME": str(tmp_path), "XDG_CACHE_HOME": "", "PYTHONPATH": ""})
        assert r.returncode == 0, r.stderr
        overlay, browsers, pypath = r.stdout.strip().split("|")
        assert overlay == f"{tmp_path}/drishti-bench-scratch/i9b-pyoverlay" and browsers == f"{tmp_path}/.cache/ms-playwright"
        assert pypath.startswith(f"{root.resolve()}/B01/src/drishti/lib/wheels/drishti_lake-0.9.5-py3-none-any.whl:{overlay}")
    finally:
        quick_batch._writable(root)


def test_batch_set_without_a_server_jar_is_refused_and_not_published(tmp_path):
    parent, root = tmp_path / "parent", tmp_path / "i11-batch"
    git_repo(parent / "drishti", {"README.md": "x"})
    try:
        quick_batch.build_set(ROOT, parent, root, ["HEAD"], skip_build=True)
        raise AssertionError("a set with no jar was published")
    except SystemExit as e:
        assert "no lib/drishti-server" in str(e)
    assert not (root / "current").exists()


def test_batch_plan_names_the_chain_sdk_and_pack_steps_and_envs_digest_sees_a_change(tmp_path):
    steps = quick_batch.build_steps(ROOT, tmp_path / "B01")
    assert [s["step"] for s in steps][:2] == ["chain", "sdk"] and "build_all.py" in steps[0]["run"] and f"maven.repo.local={tmp_path}/B01/m2" in steps[0]["env"]["MAVEN_OPTS"]
    write(tmp_path, {"envs/dev.ini": "a"})
    before = quick_batch.envs_digest(tmp_path / "envs")
    write(tmp_path, {"envs/dev.ini": "b"})
    assert quick_batch.envs_digest(tmp_path / "envs") != before
    r = run(ROOT / "quick.py", "batch", "--build", "--dry-run", "--parent", tmp_path, "--root", tmp_path / "r")
    assert r.returncode == 0 and "would build B01" in r.stdout and "step chain" in r.stdout


def test_quick_commit_runs_every_guard_listed_and_refuses_an_unknown_one(tmp_path):
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": GATES + "commit:\n  - name: g1\n    run: guard generator-registry\n  - name: g2\n    run: guard parse\n  - name: g3\n    run: guard nonsense\n",
                                        "tools/icons.py": CHECKER, "tools/new_gen.py": CHECKER})
    r = run(ROOT / "quick.py", "commit", "--repo", repo, "--parent", tmp_path)
    assert r.returncode == 1 and "FAILED  commit g1" in r.stdout and "new_gen.py: accepts --check" in r.stdout
    assert "ok      commit g2" in r.stdout and "FAILED  commit g3" in r.stdout and "unknown guard" in r.stdout


def test_changed_tests_are_collected_per_test_tree_and_each_error_keeps_its_own_reason(tmp_path):
    import quick
    for f in ("tools/conftest.py", "tools/lake/test_a.py", "console/tests/conftest.py", "console/tests/test_b.py", "loose/test_c.py"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("")
    assert quick.collect_groups(tmp_path, ["tools/lake/test_a.py", "console/tests/test_b.py", "loose/test_c.py"]) == {
        "tools": ["tools/lake/test_a.py"], "console/tests": ["console/tests/test_b.py"], "": ["loose/test_c.py"]}
    out = ("____ ERROR collecting tools/lake/test_a.py ____\nE   javacmd.JarError: x\nE   resolved.Unbuilt: the kernel jar, and there is none: y\n"
           "__ ERROR collecting console/tests/test_b.py __\nimport line\n=== short test summary info ===\nERROR tools/lake/test_a.py - resolved.Unbuilt: the tools...\n")
    assert quick.collect_errors(out) == ["ERROR tools/lake/test_a.py: resolved.Unbuilt: the kernel jar, and there is none: y",
                                         "ERROR console/tests/test_b.py: no reason printed"]
