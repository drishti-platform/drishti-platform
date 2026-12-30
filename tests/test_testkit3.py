# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Test kit K0: ``quick.py metric --tier 3``, ``quick.py batch --run`` (every repository's batch entries on a set, logs, summary, refusals), the drill chain's
dry run and journal. Pure Python and bash: no Maven, no server, no network."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "guards"))
import quick  # noqa: E402
from test_guards import run, write  # noqa: E402


def fake_set(tmp_path, entries: str, extra_repo: str | None = None) -> Path:
    """A batch set: BATCH.json, an env.sh that exports what the runner needs, and one clone folder with a gates.yaml."""
    s = tmp_path / "B07"
    write(s, {"BATCH.json": "{}", "src/drishti/tools/gates.yaml": "repo: drishti\nbatch:\n" + entries,
              "env.sh": 'export DRISHTI_PYTHON="${DRISHTI_PYTHON:-' + sys.executable + '}"\ncd "$1"\n'})
    if extra_repo:
        write(s, {"src/drishti-banking/tools/gates.yaml": extra_repo})
    return s


def test_metric_accepts_tier_3_and_the_report_names_the_release_tier(tmp_path):
    f = tmp_path / "metrics.jsonl"
    env = {"DRISHTI_METRICS": str(f)}
    assert run(ROOT / "quick.py", "metric", "--tier", "3", "--repository", "drishti-platform", "--run-s", "60", "--lane", "chain-libs", env=env).returncode == 0
    assert run(ROOT / "quick.py", "metric", "--tier", "4", "--repository", "x", "--run-s", "1", env=env).returncode != 0
    r = run(ROOT / "quick.py", "report", "--batch", tmp_path / "none", env=env)
    assert "3 release" in r.stdout and json.loads(f.read_text().splitlines()[0])["tier"] == "3"


def test_batch_run_runs_every_repositorys_batch_entries_in_its_clone_and_writes_a_summary(tmp_path):
    s = fake_set(tmp_path, '  - name: green\n    run: python3 -c "import os,sys;print(os.path.basename(os.getcwd()))"\n    heavy: none\n'
                           '  - name: red\n    run: python3 -c "raise SystemExit(3)"\n    heavy: none\n    timeout: 5m\n',
                 "repo: drishti-banking\nbatch:\n  - name: pytest-leg\n    run: python3 -m pytest --version\n    heavy: none\n")
    logs = tmp_path / "logs"
    r = run(ROOT / "quick.py", "batch", "--run", "--set", s, "--logs", logs, "--foreground", "--no-heavy", env={"DRISHTI_METRICS": str(tmp_path / "m.jsonl")})
    assert r.returncode == 1, r.stdout + r.stderr          # one red entry fails the run; the others still ran
    rows = {tuple(l.split("\t")[:3]) for l in (logs / "summary.tsv").read_text().splitlines()}
    assert ("drishti", "green", "0") in rows and ("drishti", "red", "3") in rows and ("drishti-banking", "pytest-leg", "0") in rows
    assert (logs / "drishti--green.log").read_text().strip() == "drishti"          # run in its own clone
    assert (logs / "DONE").read_text().strip() == "1"
    assert [json.loads(l)["tier"] for l in (tmp_path / "m.jsonl").read_text().splitlines()] == ["2", "2", "2"]


def test_batch_run_refuses_an_entry_whose_needs_are_unmet_as_a_failure_and_only_selects_a_repository(tmp_path):
    s = fake_set(tmp_path, '  - name: wants-node-home\n    run: python3 -c "pass"\n    needs: sibling:drishti-nowhere\n    heavy: none\n',
                 "repo: drishti-banking\nbatch:\n  - name: fine\n    run: python3 -c \"pass\"\n    heavy: none\n")
    plan = quick.batch_plan(s)
    assert {e["name"]: bool(e["refuse"]) for e in plan} == {"wants-node-home": True, "fine": False}
    assert [e["name"] for e in quick.batch_plan(s, ["drishti-banking"])] == ["fine"]
    logs = tmp_path / "logs"
    r = run(ROOT / "quick.py", "batch", "--run", "--set", s, "--logs", logs, "--foreground", "--no-heavy", env={"DRISHTI_METRICS": "/dev/null"})
    assert r.returncode == 1 and "REFUSED" in (logs / "drishti--wants-node-home.log").read_text()


def test_batch_run_needs_a_set_and_a_batch_entry_and_dry_run_writes_nothing(tmp_path):
    assert run(ROOT / "quick.py", "batch", "--run", "--set", tmp_path / "none").returncode != 0
    s = fake_set(tmp_path, '  - name: green\n    run: python3 -c "pass"\n    heavy: none\n')
    logs = tmp_path / "logs"
    r = run(ROOT / "quick.py", "batch", "--run", "--set", s, "--logs", logs, "--dry-run")
    assert r.returncode == 0 and "green" in r.stdout and not logs.exists()


def test_batch_run_detaches_by_default_and_the_run_finishes_on_its_own(tmp_path):
    import time
    s = fake_set(tmp_path, '  - name: green\n    run: python3 -c "pass"\n    heavy: none\n')
    logs = tmp_path / "logs"
    r = run(ROOT / "quick.py", "batch", "--run", "--set", s, "--logs", logs, "--no-heavy", env={"DRISHTI_METRICS": "/dev/null"})
    assert r.returncode == 0 and "detached" in r.stdout
    for _ in range(100):
        if (logs / "DONE").is_file():
            break
        time.sleep(0.1)
    assert (logs / "DONE").read_text().strip() == "0"


# ---------------------------------------------------------------------------------------------------------------- the drill chain
def chain_env(tmp_path):
    site = tmp_path / "site.env"
    site.write_text(f"DRILL_BENCH_ROOT={tmp_path}/b\nDRILL_LANES_ROOT={tmp_path}/lanes\nDRILL_PLATFORM_ROOT={tmp_path}/p\nDRISHTI_PYTHON={sys.executable}\n"
                    f"DRILL_APP1_HOME=/x/a1\nDRILL_APP2_HOME=/x/a2\nDRILL_APP2_ENGINE_BUILD=/x/t\nDRILL_API_VERSION=0.0.0\n", encoding="utf-8")
    return {"DRILL_SITE_ENV": str(site), "TMPDIR": str(tmp_path), "HOME": str(tmp_path), "DRILL_NO_INDEXER_MASK": "1",
            "DRILL_START_MIN_FREE_GB": "0", "DRILL_CLEAN": "0", "DRILL_PREFLIGHT": "0"}      # the disk guard and the clean-up have their own tests (test_testkit4.py)


def test_chain_dry_run_lists_the_legs_in_order_and_checks_the_leg_files(tmp_path):
    r = subprocess.run(["bash", str(ROOT / "drill" / "chain.sh"), "--release", "t1", "--dry"], capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)})
    assert r.returncode == 0, r.stdout + r.stderr
    legs = [l.split()[2].rstrip(":") for l in r.stdout.splitlines() if l.startswith("chain: leg ")]
    assert legs == ["libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster"] and "dry run ok" in r.stdout
    r = subprocess.run(["bash", str(ROOT / "drill" / "chain.sh"), "--release", "t1", "--dry", "--only", "nope"], capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)})
    assert r.returncode == 3 and "no leg nope" in r.stderr


def test_chain_journals_every_leg_keeps_going_past_a_red_and_resume_skips_the_green_ones(tmp_path):
    import shutil
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    for leg in ("libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment"):
        mk = 'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n' if leg == "homes" else ""
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f"#!/usr/bin/env bash\necho {leg}\n{mk}" + ("exit 1\n" if leg == "app1" else ""), encoding="utf-8")
    clone = tmp_path / "lanes" / "drill-t1" / "drishti"
    clone.mkdir(parents=True)
    subprocess.run(["git", "-C", str(clone), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    env = {**os.environ, **chain_env(tmp_path)}
    chain = ["bash", str(d / "drill" / "chain.sh"), "--release", "t1"]
    r = subprocess.run(chain + ["--keep-going"], capture_output=True, text=True, env=env)
    journal = tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv"
    assert r.returncode == 1 and "chain continues" in r.stdout, r.stdout + r.stderr
    rows = [l.split("\t") for l in journal.read_text().splitlines()]
    assert [x[1] for x in rows] == ["libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster"] and {x[1]: x[3] for x in rows}["app1"] == "1"
    r = subprocess.run(chain, capture_output=True, text=True, env=env)                       # no --keep-going: stops at the red leg
    assert r.returncode == 1 and "leg app2 start" not in r.stdout
    r = subprocess.run(chain + ["--keep-going", "--resume", "--to", "on"], capture_output=True, text=True, env=env)
    assert r.returncode == 0 and r.stdout.count("skipped") == 6


# ---------------------------------------------------------------------------------------------------------------- skips are findings
def test_skips_known_list_passes_unknown_fails_and_a_missing_artefact_fails_even_when_listed(tmp_path):
    repo = tmp_path / "r"
    write(repo, {"tools/skips-known.txt": "# file\treason\towner\ntests/test_arrow.py\tonly with DRISHTI_ARROW_BENCH=1\tlead: a benchmark\n"
                                          "tests/test_model.py\tNo such file or directory\tlead\n"})
    log = tmp_path / "a.log"
    log.write_text("SKIPPED [3] tests/test_arrow.py:29: the Arrow benchmark runs only with DRISHTI_ARROW_BENCH=1\n", encoding="utf-8")
    assert run(ROOT / "quick.py", "skips", log, "--repo", repo).returncode == 0
    log.write_text("SKIPPED [1] tests/test_new.py:9: some new reason\n", encoding="utf-8")
    r = run(ROOT / "quick.py", "skips", log, "--repo", repo)
    assert r.returncode == 1 and "UNKNOWN SKIP" in r.stdout
    log.write_text("SKIPPED [1] tests/test_model.py:3: [Errno 2] No such file or directory: 'x'\n", encoding="utf-8")
    r = run(ROOT / "quick.py", "skips", log, "--repo", repo)
    assert r.returncode == 1 and "MISSING ARTEFACT" in r.stdout
    xml = tmp_path / "j.xml"
    xml.write_text('<testsuite><testcase classname="tests.test_arrow" name="t" file="tests/test_arrow.py"><skipped message="only with DRISHTI_ARROW_BENCH=1"/></testcase></testsuite>', encoding="utf-8")
    assert run(ROOT / "quick.py", "skips", xml, "--repo", repo).returncode == 0


def test_skips_reads_surefire_and_failsafe_xml_and_a_missing_feature_assumption_is_a_red(tmp_path):
    repo = tmp_path / "r"
    write(repo, {"tools/skips-known.txt": "tests/it/src/Slow.java\tonly with a flag\tlead: a flag\n"})
    rep = tmp_path / "failsafe-reports"
    rep.mkdir()
    (rep / "TEST-com.ash.x.LanguagesApiTest.xml").write_text(
        '<testsuite name="com.ash.x.LanguagesApiTest"><testcase name="runs" classname="com.ash.x.LanguagesApiTest"><skipped message="Python does not run here: compute is off (compute.enabled)"/></testcase>'
        '<testcase name="ok" classname="com.ash.x.LanguagesApiTest"/></testsuite>', encoding="utf-8")
    r = run(ROOT / "quick.py", "skips", rep, "--repo", repo)
    assert r.returncode == 1 and "com/ash/x/LanguagesApiTest.java" in r.stdout and "MISSING ARTEFACT" in r.stdout and "UNKNOWN SKIP" in r.stdout
    one = rep / "TEST-com.ash.x.LanguagesApiTest.xml"
    from quick_skips import parse_junit
    assert parse_junit(one) == {("com/ash/x/LanguagesApiTest.java", "Python does not run here: compute is off (compute.enabled)")}
    assert parse_junit(rep) == parse_junit(one)


SLOW_GATES = ('repo: demo\ncommit:\n  - name: js-bundles-conformance\n    run: python3 -c "raise SystemExit(9)"\n'
              '  - name: browser-walk\n    run: python3 -m pytest tests/test_x_browser.py\n  - name: marked\n    run: python3 -c "raise SystemExit(9)"\n    tier: 1\n'
              '  - name: quick-one\n    run: python3 -c "pass"\n')


def test_quick_commit_leaves_a_conformance_teavm_or_browser_suite_to_tier_1(tmp_path):
    from test_guards import git_repo
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": SLOW_GATES, "a.txt": "x"})
    r = run(ROOT / "quick.py", "commit", "--repo", repo, "--parent", tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    for n in ("js-bundles-conformance", "browser-walk", "marked"):
        assert f"skipped commit {n}" in r.stdout and "tier 1 (merge)" in r.stdout
    assert "ok      commit quick-one" in r.stdout
    assert quick.slow_reason({"name": "t", "run": "cd java && ./mvnw clean verify"}) and quick.slow_reason({"name": "teavm-parity", "run": "x"})
    assert quick.slow_reason({"name": "guard-pins", "run": "guard pins"}) is None


def test_quick_commit_with_a_parent_that_holds_none_of_the_repositories_is_an_error_naming_them(tmp_path):
    from test_guards import git_repo
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": "repo: demo\ncommit:\n  - name: guard-pins\n    run: guard pins\n", "a.txt": "x"})
    empty = tmp_path / "nothing"
    empty.mkdir()
    for extra in (["--all-guards"], []):
        r = run(ROOT / "quick.py", "commit", "--repo", repo, "--parent", empty, *extra)
        assert r.returncode == 2 and "none of the repositories" in r.stdout and "drishti-rachana" in r.stdout and "drishti-elements" in r.stdout, r.stdout + r.stderr
    write(tmp_path, {"drishti-banking/x.txt": "x"})
    assert run(ROOT / "quick.py", "commit", "--repo", repo, "--parent", tmp_path, "--all-guards").returncode != 2      # one other repository: the guards compare something (a finding is then a plain 1)


def test_chain_smoke_runs_every_leg_with_drill_smoke_set_keeps_going_and_writes_its_own_journal(tmp_path):
    import shutil
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    for leg in ("libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment"):
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f"#!/usr/bin/env bash\necho {leg} smoke=$DRILL_SMOKE\n" + ("exit 1\n" if leg == "app1" else ""), encoding="utf-8")
    clone = tmp_path / "lanes" / "drill-t1" / "drishti"
    clone.mkdir(parents=True)
    subprocess.run(["git", "-C", str(clone), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    r = subprocess.run(["bash", str(d / "drill" / "chain.sh"), "--release", "t1", "--smoke"], capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)})
    assert r.returncode == 1 and "chain continues" in r.stdout, r.stdout + r.stderr          # a red leg does not stop a smoke run
    logs = tmp_path / "b" / "logs" / "t1" / "drill" / "smoke"
    rows = [l.split("\t") for l in (logs / "chain.journal.tsv").read_text().splitlines()]
    assert [x[1] for x in rows] == ["libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment"]        # extras included
    assert (logs / "leg-cluster.log").read_text().strip() == "cluster smoke=1"
    assert not (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").exists()          # the release journal is untouched


def test_parallel_runs_every_leg_in_waves_one_journal_per_group_and_a_red_leg_fails_the_unit(tmp_path):
    import shutil
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    shutil.copy(ROOT / "evidence_check.py", d)
    legs = ("libs", "framework", "homes", "p1b", "rupaka", "on", "app1", "stores", "app2", "ai", "cluster", "extras", "events", "modules", "containment")
    def stubs(red):
        for leg in legs:
            mk = 'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n' if leg == "homes" else ""
            (d / "drill" / "legs" / f"{leg}.sh").write_text(f"#!/usr/bin/env bash\necho {leg}\n{mk}" + ("exit 1\n" if leg == red else ""), encoding="utf-8")
    clone = tmp_path / "lanes" / "drill-t1" / "drishti"
    clone.mkdir(parents=True)
    subprocess.run(["git", "-C", str(clone), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    cmd = ["bash", str(d / "drill" / "parallel.sh"), "--release", "t1"]
    assert subprocess.run(["bash", "-n", str(d / "drill" / "parallel.sh")]).returncode == 0
    assert subprocess.run(cmd + ["--bogus"], capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)}).returncode == 3
    base = tmp_path / "b" / "logs" / "t1" / "drill"
    stubs(None)
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)})
    assert r.returncode == 0 and "failed=0" in r.stdout and "RED or not run" not in r.stdout, r.stdout + r.stderr
    rows = [l.split("\t") for l in (base / "chain.journal.tsv").read_text().splitlines()]
    assert sorted(x[1] for x in rows) == sorted(legs) and {x[3] for x in rows} == {"0"}
    assert all((base / g / "chain.journal.tsv").exists() for g in ("spine", "apps", "stores", "on", "proof", "app2", "extras"))
    shutil.rmtree(tmp_path / "b")
    # p1b, ai and cluster share one kill time: each gets its own limit, never more than what is left; with none left the rest is not run
    for leg in ("p1b", "ai", "cluster"):
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f"#!/usr/bin/env bash\necho limit $DRILL_KILL_MIN_{leg}\n", encoding="utf-8")
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)})
    got = [int((base / "proof" / f"leg-{leg}.log").read_text().split()[1]) for leg in ("p1b", "ai", "cluster")]
    assert r.returncode == 0 and got[:2] == [10, 10] and 25 <= got[2] <= 30, got
    shutil.rmtree(tmp_path / "b")
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path), "DRILL_KILL_MIN_proof": "0"})
    assert r.returncode == 1 and all(f"RED or not run: {leg}" in r.stdout for leg in ("p1b", "ai", "cluster"))
    assert (base / "proof.out").read_text().count("is not run") == 3
    shutil.rmtree(tmp_path / "b")
    stubs("app1")
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **chain_env(tmp_path)})
    assert r.returncode == 1 and "RED or not run: app1" in r.stdout and "failed=1" in r.stdout, r.stdout + r.stderr


def test_every_leg_has_a_smoke_branch_that_exits_and_the_batch_env_names_a_writable_data_folder():
    for leg in ("libs", "framework", "rupaka", "on", "app1", "stores", "app2", "extras"):
        text = (ROOT / "drill" / "legs" / f"{leg}.sh").read_text(encoding="utf-8")
        assert "smoke" in text and "exit $RED" in text, leg
    import quick_batch
    env = quick_batch.env_sh({"batch": "B99", "built": "x", "jar": {"file": "drishti-server-1-exec.jar"}}, "python3")
    assert 'export DRISHTI_DATA_DIR="${DRISHTI_DATA_DIR:-$LANE/data}"' in env


def test_batch_build_steps_install_risk_and_the_framework_entry_gets_its_own_maven_repository(tmp_path):
    import quick_batch
    s = tmp_path / "B09"
    for r in ("drishti", "drishti-rupaka", "drishti-banking"):
        (s / "src" / r).mkdir(parents=True)
    (s / "src" / "drishti-risk" / "java").mkdir(parents=True)
    names = [x["step"] for x in quick_batch.build_steps(ROOT, s)]
    assert names == ["chain", "sdk", "install-drishti-risk", "pack-drishti-rupaka", "pack-drishti-banking", "shared-lake"]
    last = quick_batch.build_steps(ROOT, s)[-1]
    assert last["cwd"] == str(s / "src" / "drishti") and "DRISHTI_LAKE_CACHE" in last["env"] and last["run"].endswith("lake_cache.py shared")
    plan = [{"folder": "drishti", "name": "lanes", "run": "bash tools/drill.sh --lanes N-java", "heavy": "slot", "timeout": "5h"}]
    script = quick_batch.run_script(s, plan, tmp_path / "run", True, ROOT)
    assert "m2-fw" in script and "--exclude /com/ash/drishtiplatform/framework/" in script and "export RUN=" in script


def test_a_leg_refuses_to_start_without_the_framework_maven_repository_and_the_env_defaults_it(tmp_path):
    lib = ROOT / "drill" / "legs" / "lib.sh"
    base = {"PATH": os.environ["PATH"], "DRILL_BENCH_ROOT": str(tmp_path), "DRILL_ROOT": str(tmp_path), "DRILL_LOG_DIR": str(tmp_path / "l"), "DRILL_STATE": str(tmp_path / "s"), "TMPDIR": str(tmp_path)}
    r = subprocess.run(["bash", "-c", f". {lib}; echo reached"], capture_output=True, text=True, env=base)
    assert r.returncode == 0 and "reached" in r.stdout                  # lib.sh no longer names it: only the legs that copy it (their files decide what they build on: legkeys.py)
    for leg in ("rupaka", "app1", "app2"):                               # cp -a "$EMPTY/." copies the root folder: it must never run
        text = (ROOT / "drill" / "legs" / f"{leg}.sh").read_text(encoding="utf-8")
        guard = text.index(': "${DRILL_FW_M2:?DRILL_FW_M2 is not set')
        assert guard < text.index('cp -a "$DRILL_FW_M2'), leg
        r = subprocess.run(["bash", "-c", f". {lib}; {text[guard:].splitlines()[0]}; echo reached"], capture_output=True, text=True, env=base)
        assert r.returncode != 0 and "DRILL_FW_M2 is not set" in r.stderr and "reached" not in r.stdout
    env_file = (ROOT / "drill" / "drill.env").read_text(encoding="utf-8")
    assert ': "${DRILL_FW_M2:=$DRISHTI_LOCAL_MAVEN_REPO}"' in env_file


def test_on_leg_names_test_files_that_exist_in_the_framework():
    import re
    fw = os.environ.get("DRISHTI_FRAMEWORK")
    if not fw or not Path(fw).is_dir():
        import pytest
        pytest.skip("DRISHTI_FRAMEWORK is not set: the framework checkout the legs name tests of")
    for leg in sorted((ROOT / "drill" / "legs").glob("*.sh")):
        for rel in sorted(set(re.findall(r"drishti-console/tests/[\w./-]+\.py", leg.read_text(encoding="utf-8")))):
            assert (Path(fw) / rel).is_file(), f"{leg.name} names {rel}, which the framework does not have"


def test_lib_removes_settings_overrides_and_keeps_harness_variables(tmp_path):
    lib = ROOT / "drill" / "legs" / "lib.sh"
    env = {"PATH": os.environ["PATH"], "DRISHTI_CONSOLE__PLUGINS__DIRS": "x", "DRISHTI_PYTHON": "y", "DRILL_BENCH_ROOT": str(tmp_path), "DRILL_ROOT": str(tmp_path),
           "DRILL_FW_M2": str(tmp_path / "m2"), "DRILL_LOG_DIR": str(tmp_path / "l"), "DRILL_STATE": str(tmp_path / "s"), "TMPDIR": str(tmp_path / "t"), "LEG": "t"}
    r = subprocess.run(["bash", "-c", f'. {lib}; echo "${{DRISHTI_CONSOLE__PLUGINS__DIRS-unset}} $DRISHTI_PYTHON"'], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "unset y" and "removed from the environment: DRISHTI_CONSOLE__PLUGINS__DIRS" in r.stdout


def test_start_one_stops_what_it_started_when_the_start_fails():
    lib = (ROOT / "drill" / "legs" / "lib.sh").read_text(encoding="utf-8")
    body = lib.split("start_one() {", 1)[1].split("stop_one() {", 1)[0]
    assert body.count('stop_one "$H" "$E" "$DD"') == 2 and 'ports_free "$P" "$C"' in body
    assert "ports_free $P $C" in (ROOT / "drill" / "legs" / "p1b.sh").read_text(encoding="utf-8")


def test_one_jdk_for_every_leg(tmp_path):
    """drill.env names one JDK (25, or DRILL_JAVA_HOME) whatever JAVA_HOME the caller had; another Java release there stops the drill; no switch and no leg of its own."""
    env = {**os.environ, **chain_env(tmp_path), "DRILL_RELEASE": "t1"}
    env.pop("DRILL_JAVA_HOME", None)
    show = 'set -a; . "$DRILL_SITE_ENV"; . %s || exit 3; echo "$JAVA_HOME|$DRISHTI_JAVA_HOME|${PATH%%%%:*}"' % (ROOT / "drill" / "drill.env")
    jdk = "/usr/lib/jvm/java-25-openjdk-amd64"
    if Path(jdk, "bin", "java").is_file():
        r = subprocess.run(["bash", "-c", show], capture_output=True, text=True, env={**env, "JAVA_HOME": "/nowhere"})
        assert r.stdout.strip().endswith(f"{jdk}|{jdk}|{jdk}/bin"), r.stdout + r.stderr
    old = tmp_path / "old"
    (old / "bin").mkdir(parents=True)
    (old / "bin" / "java").write_text("#!/bin/sh\necho 'openjdk version \"17.0.1\"' >&2\n", encoding="utf-8")
    (old / "bin" / "java").chmod(0o755)
    r = subprocess.run(["bash", "-c", show], capture_output=True, text=True, env={**env, "DRILL_JAVA_HOME": str(old)})
    assert r.returncode != 0 and "|" not in r.stdout and "25" in r.stderr, r.stdout + r.stderr
    r = subprocess.run(["bash", str(ROOT / "drill" / "chain.sh"), "--release", "t1", "--dry", "--with-java25"], capture_output=True, text=True, env=env)
    assert r.returncode == 3 and not (ROOT / "drill" / "legs" / "java25.sh").exists()
