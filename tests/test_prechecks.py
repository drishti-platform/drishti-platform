# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""drill/prechecks.py (gate0's release rows module-versions, refs, env+, m2, fae, docs-checks, events-main) and release/plan.py main_state, on small
repositories of their own: no build, no server, no network beyond a local bare origin."""
import os
import subprocess
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "drill")]
import gate0  # noqa: E402
import prechecks  # noqa: E402
from release import plan  # noqa: E402


def git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=develop", *args], cwd=folder, check=True,
                          capture_output=True, text=True).stdout.strip()


def write(at: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (at / rel).parent.mkdir(parents=True, exist_ok=True)
        (at / rel).write_text(text, encoding="utf-8")


def commit(at: Path, files: dict[str, str], msg: str = "x") -> str:
    write(at, files)
    git(at, "add", "-A")
    git(at, "commit", "-qm", msg)
    return git(at, "rev-parse", "HEAD")


def repo(at: Path, files: dict[str, str]) -> Path:
    at.mkdir(parents=True)
    git(at, "init", "-q")
    commit(at, files)
    return at


def ctx(root: Path, **more):
    return types.SimpleNamespace(**{"root": root, "env": {}, "environ": {}, "heads": None, "unjudged": [], **more})


def module(v: str, body: str = "a") -> dict[str, str]:
    return {"module.yaml": f'id: m\nversion: "{v}"\n', "pom.xml": f"<artifactId>m-module</artifactId><version>{v}</version>\n", "f.txt": body}


def test_rows_are_in_the_release_gate_and_not_in_the_push_hook():
    assert set(prechecks.ROWS) == {"module-versions", "refs", "env+", "m2", "fae", "docs-checks", "events-main"}
    assert set(prechecks.ROWS) <= set(gate0.DRILL) and not set(prechecks.ROWS) & set(gate0.TREE)


def test_a_changed_module_needs_a_higher_number_and_both_files_say_it(tmp_path):
    tag = prechecks.last_release(__import__("platform_lib").load(ROOT / "platform.yaml"))
    mods = repo(tmp_path / "drishti-modules", {"catalogue.yaml": "x\n", **{f"modules/a/{k}": v for k, v in module("0.1.1").items()},
                                                 **{f"modules/z/{k}": v for k, v in module("0.2.0").items()}})
    git(mods, "tag", tag)
    (row,) = prechecks.module_versions(ctx(tmp_path))
    assert row[1] and "0 changed" in row[2]
    commit(mods, {"modules/a/f.txt": "b", "modules/n/module.yaml": 'version: "0.1.0"\n'})
    (row,) = prechecks.module_versions(ctx(tmp_path))
    assert not row[1] and "a changed since" in row[2] and "still 0.1.1" in row[2] and "z" not in row[2]
    commit(mods, {f"modules/a/{k}": v for k, v in module("0.1.2", "b").items()})
    (row,) = prechecks.module_versions(ctx(tmp_path))
    assert row[1] and "a 0.1.1->0.1.2" not in row[2] and "1 changed" in row[2] and "1 new" in row[2]
    commit(mods, {"modules/a/pom.xml": "<artifactId>m-module</artifactId><version>0.1.3</version>\n"})
    (row,) = prechecks.module_versions(ctx(tmp_path))
    assert not row[1] and "module.yaml says 0.1.2, pom.xml 0.1.3" in row[2]
    git(mods, "tag", "-d", tag)
    assert not prechecks.module_versions(ctx(tmp_path))[0][1]                     # no tag in the clone: a finding, never a pass


def test_refs_refuse_a_missing_a_stale_and_a_half_fetch_and_a_moved_list(tmp_path):
    origin = repo(tmp_path / "origin", {"a": "1"})
    root = tmp_path / "root"
    root.mkdir()
    subprocess.run(["git", "clone", "-q", "-b", "develop", str(origin), str(root / "r")], check=True)
    sha = git(origin, "rev-parse", "HEAD")
    heads = tmp_path / "shas.txt"
    heads.write_text(f"r r develop {sha}\n", encoding="utf-8")
    c = ctx(root, heads=str(heads))
    assert not prechecks.refs(c)[0][1] and "never fetched" in prechecks.refs(c)[0][2]       # a clone leaves no FETCH_HEAD
    git(root / "r", "fetch", "-q", "origin")
    assert prechecks.refs(c)[0][1]
    fh = root / "r" / ".git" / "FETCH_HEAD"
    old = time.time() - 13 * 3600
    os.utime(fh, (old, old))
    assert "h old" in prechecks.refs(c)[0][2]
    git(root / "r", "fetch", "-q", "origin", "refs/tags/*:refs/tags/*")                  # a later fetch that did not fetch the branch
    assert "did not fetch develop" in prechecks.refs(c)[0][2]
    git(root / "r", "fetch", "-q", "origin")
    new = commit(origin, {"a": "2"})
    heads.write_text(f"r r develop {new}\n", encoding="utf-8")
    assert "the list says" in prechecks.refs(c)[0][2]                                     # origin moved, the clone was not fetched again
    git(root / "r", "fetch", "-q", "origin")
    git(root / "r", "update-ref", "refs/remotes/origin/develop", sha)                    # the ref no longer what the fetch printed
    assert "the last fetch printed" in prechecks.refs(c)[0][2]
    assert not prechecks.refs(ctx(root))[0][1]                                           # no list at all


def test_env_more_reads_the_engines_home_the_sdk_readme_and_a_server_on_the_jar(tmp_path):
    good = '    (sdk / "settings.xml").write_text("s")\n    (sdk / "README.md").write_text("r")\n'
    only = '    (sdk / "settings.xml").write_text("s")\n    if framework:\n        (sdk / "README.md").write_text("r")\n'
    assert prechecks.sdk_readme_always(good) and not prechecks.sdk_readme_always(only) and not prechecks.sdk_readme_always("")
    root = tmp_path / "root"
    write(root, {"drishti/tools/launch/sdkbuild.py": good, "drishti/pom.xml": "<drishti.engines.version>0.7.1</drishti.engines.version>\n",
                 "drishti-engines/x": ""})
    host = tmp_path / "host"
    rows = dict((n, (ok, d)) for n, ok, d in prechecks.env_more(ctx(root, env={"DRILL_PLATFORM_ROOT": str(host)})))
    assert all(ok for ok, _ in rows.values()) and "drill's clone" in rows["engines home"][1]
    other = tmp_path / "eng"
    rows = dict((n, (ok, d)) for n, ok, d in prechecks.env_more(ctx(root, env={"DRILL_PLATFORM_ROOT": str(host), "DRISHTI_ENGINES_HOME": str(other)})))
    assert not rows["engines home"][0] and "engine-capacity-0.7.1.jar" in rows["engines home"][1]
    write(host, {"drishti-platform-engines/x": ""})
    rows = dict((n, (ok, d)) for n, ok, d in prechecks.env_more(ctx(root, env={"DRILL_PLATFORM_ROOT": str(host),
                                                                               "DRISHTI_ENGINES_HOME": str(host / "drishti-platform-engines")})))
    assert not rows["engines home"][0] and "host folder" in rows["engines home"][1]
    write(root, {"drishti/sdk/settings.xml": "", "drishti/tools/launch/sdkbuild.py": only})
    (ok, detail) = dict((n, (ok, d)) for n, ok, d in prechecks.env_more(ctx(root)))["SDK README"]
    assert not ok and "only for a --framework SDK" in detail and "sdk has no README" in detail
    assert prechecks.server_holds(root / "drishti" / "lib") == []


def test_each_leg_has_its_own_fresh_maven_folder_and_none_is_under_dot_m2(tmp_path):
    s = tmp_path / "state" / "m2"
    env = {"HOME": str(tmp_path / "home"), "DRISHTI_LOCAL_MAVEN_REPO": str(tmp_path / "fw-m2"), "DRILL_FW_M2": str(tmp_path / "fw-m2"),
           "DRILL_APP1_M2": str(s / "app1"), "DRILL_APP2_M2": str(s / "app2"), "DRILL_RUPAKA_M2": str(s / "rupaka")}
    assert prechecks.m2(ctx(tmp_path, env=env))[0][1]
    (_, ok, detail), = prechecks.m2(ctx(tmp_path, env={**env, "DRILL_APP2_M2": str(s / "app1")}))
    assert not ok and "share" in detail
    (_, ok, detail), = prechecks.m2(ctx(tmp_path, env={**env, "DRILL_APP1_M2": str(tmp_path / "home" / ".m2" / "x")}))
    assert not ok and "under ~/.m2" in detail
    (_, ok, detail), = prechecks.m2(ctx(tmp_path, env={**env, "DRILL_RUPAKA_M2": env["DRILL_FW_M2"]}))
    assert not ok and "framework's Maven folder" in detail
    assert {leg for leg, kind, _ in prechecks.leg_headers("DRILL_APP1_M2")} == {"app1"}       # the legs as shipped: app1's folder is its state
    assert ("rupaka", "makes") in {(leg, kind) for leg, kind, _ in prechecks.leg_headers("DRILL_RUPAKA_M2")}


def test_every_maven_call_goes_to_the_end(tmp_path):
    (_, ok, detail), = prechecks.fae(ctx(tmp_path))                     # the kit as shipped; no framework checkout here
    assert not ok and "no " in detail and "drill.sh" in detail and "legs/" not in detail
    write(tmp_path, {"drishti/tools/drill.sh": '# ./mvnw in a comment\necho "run ./mvnw"\n./mvnw -q -o clean package \\\n  ${DRILL_MVN_ARGS:-}\n'
                                               './mvnw -o test --fail-at-end\n'})
    assert prechecks.fae(ctx(tmp_path))[0][1]
    write(tmp_path, {"drishti/tools/drill.sh": "JAVA_HOME=x ./mvnw -q -o verify -Dx=1\n"})
    (_, ok, detail), = prechecks.fae(ctx(tmp_path))
    assert not ok and "drishti/tools/drill.sh:1" in detail
    py = tmp_path / "w.py"
    py.write_text('r = run(["./mvnw", "-B", "install"])\nprint("./mvnw is slow")\nr = run(["./mvnw", "-fae", "install"])\n', encoding="utf-8")
    assert [(i, ok) for i, _, ok in prechecks.maven_calls(py)] == [(1, False), (3, True)]


def test_docs_checks_judge_each_check_and_leave_jar_checks_to_the_jar_gate(tmp_path):
    fw = tmp_path / "drishti"
    ok_script, nojar = "import sys; sys.exit(0)\n", f"import sys; print('the server jar: {prechecks.NO_JAR}'); sys.exit(1)\n"
    write(fw, {"tools/drishti.py": "", "tools/settings_catalogue.py": nojar, "tools/docs/corpus.py": ok_script, "tools/docs/byd.py": "import sys; print('3 pages stale'); sys.exit(1)\n",
               "tools/domain_boundary.py": ok_script, "tools/test_docs_consolidation.py": "def test_a():\n    pass\n",
               "drishti-console/tests/test_docs_gates.py": 'CAPS = {"guides": 24, "tutorials": 24}\ndef test_a():\n    pass\n'})
    c = ctx(tmp_path, env={"DRISHTI_PYTHON": sys.executable})
    rows = {n: (ok, d) for n, ok, d in prechecks.docs_checks(c)}
    assert rows["settings catalogue"][0] and rows["settings catalogue"][1].startswith("NOT judged here") and c.unjudged == ["drishti"]
    assert rows["bring your data pages"] == (False, "3 pages stale") and rows["documentation corpus"][0] and rows["documentation caps"][0]
    assert rows["tutorial cap"] == (True, "24")
    write(fw, {"drishti-console/tests/test_docs_gates.py": 'CAPS = {"tutorials": 25}\ndef test_a():\n    pass\n'})
    rows = {n: (ok, d) for n, ok, d in prechecks.docs_checks(ctx(tmp_path, env={"DRISHTI_PYTHON": sys.executable}))}
    assert not rows["tutorial cap"][0] and "owner's word" in rows["tutorial cap"][1]
    write(fw, {"tools/docs/byd.py": f"import sys; print('Exit: {prechecks.STALE_MODULES}: modules/x changed since x-1.dmod was built'); sys.exit(1)\n"})
    c = ctx(tmp_path, env={"DRISHTI_PYTHON": sys.executable})
    rows = {n: (ok, d) for n, ok, d in prechecks.docs_checks(c)}
    assert rows["bring your data pages"][0] and "module packages" in rows["bring your data pages"][1]      # stale packages: the framework leg packs them


def test_a_repository_without_main_is_new_and_an_unfetched_main_is_a_finding(tmp_path):
    origin = repo(tmp_path / "origin-events", {"a": "1"})                # develop only: a first release
    root = tmp_path / "root"
    root.mkdir()
    subprocess.run(["git", "clone", "-q", str(origin), str(root / "drishti-events")], check=True)
    ev = root / "drishti-events"
    label, problem = plan.main_state(ev, git(ev, "rev-parse", "HEAD"))
    assert label.startswith("new") and problem is None
    (_, ok, detail), = prechecks.events_main(ctx(root))
    assert ok and "planned as new: drishti-events" in detail
    git(origin, "branch", "main")                                       # origin gets a main the clone has not fetched
    label, problem = plan.main_state(ev, git(ev, "rev-parse", "HEAD"))
    assert label == "NOT FETCHED" and "has not fetched" in problem
    assert not prechecks.events_main(ctx(root))[0][1]
    git(ev, "fetch", "-q", "origin")
    assert plan.main_state(ev, git(ev, "rev-parse", "HEAD")) == ("ff", None)
    commit(origin, {"b": "2"})
    git(origin, "branch", "-f", "main", "develop")
    git(ev, "fetch", "-q", "origin")
    label, problem = plan.main_state(ev, git(ev, "rev-parse", "HEAD~0"))
    assert label == "NO" and "would not fast-forward" in problem


def test_a_pushed_subject_with_a_process_word_is_acknowledged_only_by_its_row(tmp_path):
    import doors
    origin = repo(tmp_path / "origin-x", {"a": "1"})
    git(origin, "branch", "main")
    bad = commit(origin, {"a": "2"}, "Merge the docs lane")
    commit(origin, {"a": "3"}, "Lanes and lane servers: the test helper")
    root = tmp_path / "root"
    root.mkdir()
    subprocess.run(["git", "clone", "-q", str(origin), str(root / "drishti-x")], check=True)
    c = ctx(root)
    _, ok, why = doors.process_words(c)
    assert not ok and why.startswith("2:") and "drill/process-words-ack.tsv" in why
    ack = tmp_path / "ack.tsv"
    ack.write_text(f"# rows\ndrishti-x\t{bad[:10]}\tlane\tpushed before the gate read subjects\ndrishti-x\t{bad[:10]}\tlane\n", encoding="utf-8")
    rows = doors.words_ack(ack)
    assert rows == [("drishti-x", bad[:10], "lane")]                                   # a row without its reason acknowledges nothing
    word = doors.names()
    assert doors.acked("drishti-x", bad, "Merge the docs lane", rows, word) and not doors.acked("drishti-y", bad, "Merge the docs lane", rows, word)
    assert not doors.acked("drishti-x", "0" * 40, "Merge the docs lane", rows, word)
    doors.WORDS_ACK, kept = ack, doors.WORDS_ACK
    try:
        _, ok, why = doors.process_words(c)
        assert not ok and why.startswith("1:") and "test helper" in why
    finally:
        doors.WORDS_ACK = kept
    shipped = doors.words_ack()
    assert ("drishti", "6f5b2953d0", "lane") in shipped and ("drishti-platform", "e72361b", "lane") in shipped and len(shipped) == len(set(shipped))   # each pushed subject once


def test_a_repository_without_main_is_judged_new_for_skips_and_subjects(tmp_path):
    import doors
    origin = repo(tmp_path / "origin-events", {"tools/x": "1"})                        # develop only
    root = tmp_path / "root"
    root.mkdir()
    subprocess.run(["git", "clone", "-q", str(origin), str(root / "drishti-events")], check=True)
    c = types.SimpleNamespace(root=root, since=None, repo=None, env={}, environ={})
    assert gate0.base_of(c, root / "drishti-events") == gate0.EMPTY_TREE
    row = gate0.skips(c)[0]
    assert row[1] and "no base" not in row[2], row
    assert doors.new_repo(root / "drishti-events")
    git(origin, "branch", "main")                                                      # a main the clone has not fetched: no base, named
    assert gate0.base_of(c, root / "drishti-events") is None and "no base" in gate0.skips(c)[0][2]
