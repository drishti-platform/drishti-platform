# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""drill/legkeys.py: per-leg input keys, the evidence store, stamps of artefacts, state folders, keyed resume (release process R3, plans/rel3-leg-keys-design.md).
Light Python and bash with stand-in legs: no Maven, no JVM, no server."""
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import legkeys as L  # noqa: E402
import stages  # noqa: E402

REPOS = sorted({r for leg in stages.READS for r in stages.READS[leg]})
#: parallel.sh's order of the legs (a producer must end before a leg that reads what it makes starts): wave by wave
WAVES = (("wave0",), ("libs", "extras", "cleanroom"), ("upgrade", "events"), ("framework",), ("homes",), ("app2", "rupaka", "stores", "modules"), ("on", "p1b"),
         ("ai", "containment"), ("cluster",), ("app1",))


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def commit(d, name, text=None):
    (d / name).parent.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text if text is not None else f"{name} {len(list(d.rglob('*')))}\n")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", name)


def make_root(root: Path):
    for r in REPOS:
        (root / r).mkdir(parents=True)
        git(root / r, "init", "-q")
        (root / r / ".gitignore").write_text("target/\n/data/\n")
        commit(root / r, "f.txt")
        commit(root / r, "docs/guide.md")


def leg_env(tmp_path: Path, root: Path) -> dict:
    b, st = tmp_path / "b", tmp_path / "b" / "drill-t1-state"
    m2 = b / "drill-t1-m2"
    return {"PATH": os.environ["PATH"], "DRILL_ROOT": str(root), "DRILL_RELEASE": "t1", "DRILL_BENCH_ROOT": str(b), "DRILL_STATE": str(st),
            "DRILL_LOG_DIR": str(b / "logs" / "t1" / "drill"), "DRILL_EVIDENCE": str(b / "evidence" / "legs.tsv"), "DRILL_TOOLS_PRINT": "tool java 25\ntool python 3.13",
            "DRISHTI_LOCAL_MAVEN_REPO": str(m2), "DRILL_WAVE0_M2": str(m2), "DRILL_FW_M2": str(m2), "DRILL_FW_LIB": str(root / "drishti" / "lib"),
            "DRILL_FW_DRILL_STATE": str(root / "drishti" / "data" / "drill"), "DRILL_RUPAKA_M2": str(st / "m2" / "rupaka"),
            "DRILL_RUPAKA_DMOD": str(root / "drishti-rupaka" / "target" / "dmod"), "DRILL_APP1_STATE": str(st / "app1"), "DRILL_APP1_M2": str(st / "m2" / "app1"),
            "DRILL_APP2_STATE": str(st / "app2"), "DRILL_APP2_M2": str(st / "m2" / "app2"), "DRILL_APP1_HOME": str(root / "drishti-banking"),
            "DRILL_RUPAKA_HOME": str(root / "drishti-rupaka"), "DRILL_MVN_ARGS": f"-fae -Dmaven.repo.local={m2}",
            **{f"DRILL_FW_HOME_{x}": str(b / f"drill-t1-home-{x.lower()}") for x in ("RUPAKA", "APP1", "APP2", "PROOF")}}


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "lanes" / "drill-t1"
    make_root(root)
    L.reset()
    yield root, leg_env(tmp_path, root)
    L.reset()


def keys(env, *legs):
    L.reset()
    return {leg: L.key_of(leg, env) for leg in (legs or L.ORDER)}


# ------------------------------------------------------------------------------------------------------------------- the kit: closures and the graph
def test_every_reference_of_the_kit_resolves_and_no_orchestration_file_is_an_input():
    for leg in L.ORDER:
        files, missing, _, _ = L.closure(leg)
        assert not missing, (leg, missing)
        assert not set(files) & L.ORCHESTRATION, leg
        if leg != "wave0":
            assert {"drill/leg_verdict.sh", "quick.py", "drill/drill.env", "drill/legs/lib.sh", f"drill/legs/{leg}.sh"} <= set(files), leg
    assert "drill/app1_reds.py" in L.closure("app1")[0] and "drill/on_reds.py" in L.closure("on")[0]
    # a name with a variable: its glob (a release's known checks file, when one exists, is an input of the framework leg)
    assert {str(p.relative_to(L.KIT)) for p in (L.KIT / "drill").glob("known-checks-*.txt")} <= set(L.closure("framework")[0])
    assert "drill/lib-skips-known.tsv" in L.closure("libs")[0] and "drill/legs/libs.sh" in L.closure("wave0")[0]


def test_an_unresolved_kit_reference_is_named(tmp_path, monkeypatch):
    kit = tmp_path / "kit"
    (kit / "drill" / "legs").mkdir(parents=True)
    (kit / "drill" / "legs" / "libs.sh").write_text('. "$(dirname "$(readlink -f "$0")")/lib.sh"\npython3 "$(dirname "$(readlink -f "$0")")/../gone_$X.py"\n')
    (kit / "drill" / "legs" / "lib.sh").write_text('cd "$(dirname "$(readlink -f "$0")")/.."\n')        # a folder names no file: no finding
    monkeypatch.setattr(L, "KIT", kit)
    L.reset()
    missing = L.closure("libs")[1]
    assert any("gone_$X.py" in m for m in missing) and not any("lib.sh:" in m for m in missing)
    L.reset()
    (kit / "drill" / "legs" / "libs.sh").write_text('. "$(dirname "$(readlink -f "$0")")/lib.sh"\nK="$(dirname "$(readlink -f "$0")")/../known-$DRILL_RELEASE.txt"\n')
    assert not any("known-" in m for m in L.closure("libs")[1])     # a file a release MAY have (its only variable is the release): none is no finding
    (kit / "drill" / "known-s99.txt").write_text("x\n")
    L.reset()
    assert "drill/known-s99.txt" in L.closure("libs")[0]
    L.reset()


def test_no_orchestration_file_decides_a_verdict():
    """Review 1: the verdict after a leg is leg_verdict.sh, keyed. stages.py is the judge: it reads the known-red files the legs wrote, at every judging, on the current keys."""
    for f in sorted(L.ORCHESTRATION - {"drill/stages.py"}):
        text = (ROOT / f).read_text(encoding="utf-8")
        for word in ("quick.py\" skips", "quick.py skips", "_reds.py", "skips-known", "known-checks", "lib-skips-known", "app1_reds", "on_reds"):
            assert word not in text, (f, word)
    assert "leg_verdict.sh" in (ROOT / "drill" / "chain.sh").read_text(encoding="utf-8")


def test_the_graph_of_makes_follows_the_wave_order_and_each_name_has_one_producer():
    rank = {leg: i for i, w in enumerate(WAVES) for leg in w}
    assert set(rank) == set(L.ORDER)
    made = {}
    for p in L.ORDER:
        for name in L.header(p, "makes"):
            assert name not in made, f"{name}: made by {made.get(name)} and {p}"
            made[name] = p
            assert name in L.assigned(ROOT / "drill" / "drill.env"), f"{name}: drill.env names no default for it"
    edges = {(p, leg) for leg in L.ORDER for p in L.upstream(leg)}
    assert all(rank[p] < rank[leg] for p, leg in edges), sorted(e for e in edges if rank[e[0]] >= rank[e[1]])
    assert {("wave0", "libs"), ("wave0", "extras"), ("libs", "framework"), ("framework", "homes"), ("homes", "rupaka"), ("rupaka", "on"), ("rupaka", "app1"),
            ("framework", "stores"), ("homes", "p1b")} <= edges
    assert not any(p == "libs" and leg == "extras" for p, leg in edges)                        # extras runs beside libs: it reads wave0's repository only


def test_every_name_of_drill_env_is_reviewed_as_keyed_or_place():
    names = L.assigned(ROOT / "drill" / "drill.env")
    loose = sorted(n for n in names if n not in L.KEYED and not L.place(n) and n not in ("B", "L", "P") and not n.startswith("_"))
    assert not loose, f"drill.env names in neither PLACE nor KEYED (legkeys.py): {loose}"
    assert not [n for n in L.KEYED if L.place(n)], "a KEYED name that PLACE also matches"


# ------------------------------------------------------------------------------------------------------------------- what moves a key
def test_keys_are_stable_and_name_every_part(world):
    root, env = world
    a, b = keys(env), keys(env)
    assert {k: v[0] for k, v in a.items()} == {k: v[0] for k, v in b.items()}
    lines = a["framework"][2]
    assert lines[0] == L.FORMAT and any(x.startswith("repo drishti . ") for x in lines) and any(x.startswith("kit drill/legs/framework.sh ") for x in lines)
    assert "env DRILL_MVN_ARGS=-fae -Dmaven.repo.local=<DRILL_FW_M2>" in lines and "tool java 25" in lines and f"up libs {a['libs'][0]}" in lines
    assert not any(str(root) in x or str(Path(env["DRILL_BENCH_ROOT"])) in x for x in lines)         # no folder of this run


@pytest.mark.parametrize("repo, path, moved", [
    ("drishti-genui-sample", "a.py", {"extras"}),
    ("drishti-banking", "testdata/market-risk/x.gz", {"libs", "events", "framework", "homes", "rupaka", "app2", "on", "p1b", "ai", "cluster", "modules", "containment", "app1", "stores"}),
    ("drishti-banking", "modules/banking/java/A.java", {"rupaka", "app1", "on"}),
    ("drishti-genomics", "a.java", {"app2"}),
    ("drishti-tools", "a.java", set(L.ORDER)),
    ("drishti", "kernel/A.java", set(L.ORDER) - {"wave0", "libs", "extras", "events"}),
])
def test_a_change_moves_the_key_of_the_legs_that_read_it_and_of_the_legs_built_on_them(world, repo, path, moved):
    root, env = world
    before = keys(env)
    commit(root / repo, path)
    after = keys(env)
    got, side = {x for x in L.ORDER if before[x][0] != after[x][0]}, {"cleanroom", "upgrade"}
    assert got - side == moved - side and side <= got                      # the clean room builds every repository here; the upgrade proof builds on it


def test_documents_move_the_key_not_the_doc_free_key_and_the_doc_free_key_chains_upstream(world):
    root, env = world
    before = keys(env)
    commit(root / "drishti-lake", "docs/new.md")
    after = keys(env)
    assert before["libs"][0] != after["libs"][0] and before["framework"][0] != after["framework"][0]
    assert all(before[x][1] == after[x][1] for x in L.ORDER)


def test_a_setting_named_after_a_leg_moves_that_leg_and_no_other(world):
    root, env = world
    before = keys(env)
    after = keys({**env, "DRILL_APP1_ARGS": "--resume"})
    moved = {x for x in L.ORDER if before[x][0] != after[x][0]}
    assert "app1" in moved
    assert not moved & {"framework", "app2", "rupaka", "cluster", "libs"}, moved


def index_of(root: Path) -> Path:
    ix = root / "drishti-platform"
    ix.mkdir()
    git(ix, "init", "-q")
    return ix


def test_the_ledgers_of_the_drill_move_no_key(world):
    root, env = world
    ix = index_of(root)
    commit(ix, "drill/accepted.tsv", "one\n")
    commit(ix, "tests/test_x.py", "x = 1\n")
    before = keys(env)
    commit(ix, "drill/accepted.tsv", "two\n")
    commit(ix, "drill/deferred.tsv", "later\n")
    commit(ix, "tests/test_x.py", "x = 2\n")
    assert {x: k[0] for x, k in keys(env).items()} == {x: k[0] for x, k in before.items()}
    commit(ix, "release/steps.py", "y = 1\n")                                   # what the clean room runs still counts
    assert keys(env)["cleanroom"][0] != before["cleanroom"][0]
    assert not any(L.is_ledger(f) for leg in L.ORDER for f in L.closure(leg)[0])


def test_writing_the_publish_day_in_platform_yaml_moves_no_key_and_any_other_change_of_it_does(world):
    root, env = world
    ix = index_of(root)
    text = "releases:\n  t1:\n    date: unreleased\n    note: a\n  t0:\n    date: 2026-01-01\n"
    commit(ix, "platform.yaml", text)
    before = keys(env)
    commit(ix, "platform.yaml", text.replace("unreleased", "2027-01-02"))
    assert keys(env)["cleanroom"][:2] == before["cleanroom"][:2]
    for other in (text.replace("note: a", "note: b"), text.replace("2026-01-01", "2026-01-03")):
        commit(ix, "platform.yaml", other)
        assert keys(env)["cleanroom"][0] != before["cleanroom"][0], other
    kit = (L.KIT / "platform.yaml").read_bytes()                                  # the kit's own copy, which the legs' closures hold
    m = L.sys.modules["platform_lib"].release_row_date(kit.decode(), re.search(r"(?m)^releases:\n(?:[ \t]*(?:#.*)?\n)*  (\S+):", kit.decode())[1])
    assert L.undated(kit) == (kit.decode()[:m.start(2)] + "unreleased" + kit.decode()[m.end(2):]).encode()


def test_settings_tools_and_relaxing_switches_move_the_key_place_names_do_not(world, tmp_path):
    root, env = world
    base = keys(env)["framework"]
    for change in ({"DRILL_MVN_ARGS": "-fae -X"}, {"DRILL_TOOLS_PRINT": "tool java 26"}, {"DRILL_SKIPS": "off"}, {"MAVEN_OPTS": "-Xmx1g"}, {"PYTEST_ADDOPTS": "-x"}):
        assert keys({**env, **change})["framework"][0] != base[0], change
    assert keys({**env, "DRILL_SKIPS": "advisory"})["framework"][3] == base[3]                       # the state key leaves the relaxing switches out
    for change in ({"DRILL_LOG_DIR": "/elsewhere/logs"}, {"DRILL_KILL_MIN_framework": "999"}, {"DRILL_PART_N_JAVA_WORKERS": "9"}, {"HEAVY_DURING_DRILL": "1"},
                   {"DRILL_NO_INDEXER_MASK": "1"}, {"TMPDIR": "/x"}):
        assert keys({**env, **change})["framework"][0] == base[0], change
    # another release label and another bench folder: the same inputs, the same keys
    other = {k: v.replace("drill-t1", "drill-t2").replace("/t1/", "/t2/") for k, v in env.items()}
    other["DRILL_RELEASE"] = "t2"
    shutil.copytree(root, Path(other["DRILL_ROOT"]), symlinks=True)
    assert keys(other)["framework"][0] == base[0]


def test_an_untracked_or_changed_file_under_a_read_path_refuses_the_key_our_stamps_and_ignored_files_do_not(world):
    root, env = world
    (root / "drishti" / "target").mkdir()
    (root / "drishti" / "target" / "x.jar").write_text("x")                                 # ignored
    (root / "drishti" / "lib" / "leg-keys").mkdir(parents=True)
    (root / "drishti" / "lib" / "leg-keys" / "framework.key").write_text("k")             # our own stamp
    (root / "drishti-banking" / "loose.txt").write_text("x")                               # libs reads only three paths of Banking
    keys(env, "libs", "framework")
    (root / "drishti" / "stray.txt").write_text("x")
    with pytest.raises(L.KeyError_, match="untracked|changed"):
        keys(env, "framework")
    (root / "drishti" / "stray.txt").unlink()
    (root / "drishti" / "f.txt").write_text("edited")
    with pytest.raises(L.KeyError_):
        keys(env, "framework")
    assert keys(env, "libs")


def test_a_builds_scratch_under_data_tmp_is_no_input_but_a_tracked_change_there_still_is(world):
    root, env = world
    before = keys(env, "framework")
    (root / "drishti" / "java" / "data" / "tmp" / "maven").mkdir(parents=True)
    (root / "drishti" / "java" / "data" / "tmp" / "maven" / "libjansi.so").write_text("x")   # a leg beside builds here
    assert keys(env, "framework") == before
    (root / "drishti" / "data-tmp-stray.txt").write_text("x")
    with pytest.raises(L.KeyError_, match="untracked"):
        keys(env, "framework")


def test_a_checkout_a_leg_names_outside_the_drill_root_refuses_the_key(world, tmp_path):
    root, env = world
    out = tmp_path / "elsewhere"
    out.mkdir()
    git(out, "init", "-q")
    with pytest.raises(L.KeyError_, match="outside the drill root"):
        keys({**env, "DRILL_APP1_HOME": str(out)}, "libs")


# ------------------------------------------------------------------------------------------------------------------- the store, stamps and state
def test_green_is_the_latest_line_of_this_host_and_a_red_after_a_green_is_unstable(world):
    root, env = world
    k = keys(env, "extras")["extras"][0]
    L.record("extras", k, "0", "5", "log", "t1", env)
    assert L.green(L.rows(env), "extras", k)
    L.record("extras", k, "1", "5", "log", "t1", env)
    rows = L.rows(env)
    assert not L.green(rows, "extras", k) and L.unstable(rows, "extras", k)
    with open(L.store(env), "a") as f:
        f.write("\t".join(("2026-12-30 00:00:00", "another-host", "extras", k, "x", "0", "1", "log", "t1")) + "\n")
    assert not L.green(L.rows(env), "extras", k) and L.green(L.rows(env, "another-host"), "extras", k)
    assert socket.gethostname() in L.store(env).read_text() and (L.store(env).parent / "keys" / f"{k}.json").is_file()


def test_the_framework_journal_basis_leaves_out_only_the_drishti_tree(world):
    """legkeys.py basis: a drishti commit moves the framework key, not its journal's basis; a commit of another repository it reads, or a setting, moves both."""
    root, env = world
    k0, b0 = keys(env, "framework")["framework"][0], L.basis("framework", "drishti", env)
    commit(root / "drishti", "fix.txt")
    L.reset()
    assert keys(env, "framework")["framework"][0] != k0 and L.basis("framework", "drishti", env) == b0
    commit(root / "drishti-api", "api.txt")
    L.reset()
    assert L.basis("framework", "drishti", env) != b0
    L.reset()
    b1 = L.basis("framework", "drishti", env)
    L.reset()
    assert L.basis("framework", "drishti", {**env, "DRILL_MVN_ARGS": "-X"}) != b1
    assert "DRILL_FW_MODE" not in L.RELAX                                         # no mode switch: the leg's key is the judge's key


def test_the_store_reads_lines_of_9_and_of_10_fields_and_names_what_moved(world):
    """The store gained a last column, what moved since the leg's previous line: a line written before it (9 fields) still counts, a new one too."""
    root, env = world
    k = keys(env, "extras")["extras"][0]
    L.store(env).parent.mkdir(parents=True)
    L.store(env).write_text("\t".join(("2026-12-30 00:00:00", socket.gethostname(), "extras", "old", "d", "0", "1", "log", "t0")) + "\n")
    L.record("extras", k, "0", "5", "log", "t1", env)
    rows = L.rows(env)
    assert [r["key"] for r in rows] == ["old", k] and L.green(rows, "extras", "old") and L.green(rows, "extras", k)
    assert rows[0]["moved"] == "" and rows[1]["moved"] == "?"                 # the old key's input lines were never kept
    L.record("extras", k, "0", "5", "log", "t2", env)
    assert L.rows(env)[-1]["moved"] == "-"                                    # the same key: nothing moved
    repo = sorted(stages.READS["extras"])[0]
    commit(root / repo, "more.txt")
    env2 = {**env, "DRILL_MVN_ARGS": env["DRILL_MVN_ARGS"] + " -X"}
    k2 = keys(env2, "extras")["extras"][0]
    L.record("extras", k2, "1", "5", "log", "t3", env2)
    assert {"env DRILL_MVN_ARGS", f"repo {repo}"} <= set(L.rows(env2)[-1]["moved"].split(",")) and "-X" not in L.rows(env2)[-1]["moved"]   # names, never values
    assert L.rows(env2)[-1]["rc"] == "1" and not L.green(L.rows(env2), "extras", k2) and L.green(L.rows(env2), "extras", k)


def test_a_stale_producer_joins_the_plan_and_wave0_is_named_when_its_repository_is_not_of_its_key(world):
    """Review 3: a Tools change moves wave0's key; libs must not run on the old jars."""
    root, env = world
    k = keys(env)
    m2 = Path(env["DRILL_WAVE0_M2"])
    L.write_stamp(m2, "wave0", k["wave0"][0])
    for leg in ("libs", "extras", "framework"):
        L.record(leg, k[leg][0], "0", "1", "log", "t1", {**env})
        if leg in ("libs", "framework"):
            L.write_stamp(m2, leg, k[leg][0])
    L.reset()
    assert L.plan(["libs", "extras", "framework"], env) == []
    commit(root / "drishti-tools", "a.java")
    L.reset()
    with pytest.raises(L.KeyError_, match="wave0"):
        L.plan(["libs"], env)
    L.write_stamp(m2, "wave0", keys(env)["wave0"][0])                                    # wave0.py ran on the new Tools
    L.reset()
    assert L.plan(["libs", "extras", "framework"], env) == ["libs", "extras", "framework"]


def test_a_producer_killed_half_way_and_then_reverted_proves_nothing(world):
    """Review 4: begin removes the producer's stamp; with no green end it stays unstamped, so the old green line does not bring back half-new artefacts."""
    root, env = world
    k = keys(env)
    m2 = Path(env["DRILL_WAVE0_M2"])
    L.write_stamp(m2, "wave0", k["wave0"][0])
    L.record("libs", k["libs"][0], "0", "1", "log", "t1", env)
    assert L.stamp_of(m2, "libs") == k["libs"][0]
    old = git(root / "drishti-lake", "rev-parse", "HEAD")
    commit(root / "drishti-lake", "a.java")
    new = keys(env)["libs"][0]
    L.begin("libs", new, env)                                                             # the leg starts on new commits ... and is killed: no record
    assert not L.stamp_of(m2, "libs")
    git(root / "drishti-lake", "reset", "-q", "--hard", old)                              # the commit is reverted: the key is the old green one again
    L.reset()
    assert keys(env)["libs"][0] == k["libs"][0] and L.green(L.rows(env), "libs", k["libs"][0])
    L.reset()
    assert L.ready("framework", env) and L.plan(["framework"], env) == ["libs", "framework"]


def test_a_state_folder_of_other_inputs_starts_empty_and_a_resume_on_the_same_inputs_keeps_it(world):
    """Review 5: app1's own journal and copied Maven repository, the framework's own drill state."""
    root, env = world
    st, m2c = Path(env["DRILL_APP1_STATE"]), Path(env["DRILL_APP1_M2"])
    k = keys(env, "app1")["app1"][0]
    L.begin("app1", k, env)
    (st / "out").mkdir(parents=True)
    (st / "out" / "journal.jsonl").write_text("parts passed\n")
    (m2c / "com").mkdir(parents=True)
    L.reset()
    L.begin("app1", k, env)                                                               # the same inputs: the journal stays
    assert (st / "out" / "journal.jsonl").is_file() and (m2c / "com").is_dir()
    commit(root / "drishti-banking", "modules/banking/java/B.java")
    k2 = keys(env, "app1")["app1"][0]
    out = L.begin("app1", k2, env)
    assert out is None and not (st / "out").exists() and not (m2c / "com").exists()      # app1 copies the framework repository again: the copy of other inputs went
    assert (st.parent / "app1-stale" / "out" / "journal.jsonl").is_file()
    fw = Path(env["DRILL_FW_DRILL_STATE"])
    kf = keys(env, "framework")["framework"][0]
    L.begin("framework", kf, env)
    (fw / "journal.jsonl").write_text("x")
    L.reset()
    L.begin("framework", keys({**env, "DRILL_SKIPS": "advisory"}, "framework")["framework"][0], {**env, "DRILL_SKIPS": "advisory"})
    assert (fw / "journal.jsonl").is_file()                                               # a resume of the framework drill on the same inputs keeps its state


def test_clean_removes_the_stamp_before_any_part_of_a_stamped_folder(tmp_path, monkeypatch):
    import clean
    m2 = tmp_path / "b" / "m2"
    (m2 / "com" / "ash" / "drishtiplatform" / "framework").mkdir(parents=True)
    for leg in ("wave0", "libs", "framework"):
        L.write_stamp(m2, leg, "k")
    roots = [tmp_path / "b"]
    clean.remove(m2 / "com" / "ash" / "drishtiplatform" / "framework", roots, stamps={"framework"})
    assert not L.stamp_of(m2, "framework") and L.stamp_of(m2, "libs") == "k" and L.stamp_of(m2, "wave0") == "k"
    (m2 / "com" / "x").mkdir(parents=True)
    clean.remove(m2 / "com" / "x", roots)
    assert not L.stamp_of(m2, "libs") and not L.stamp_of(m2, "wave0")


# ------------------------------------------------------------------------------------------------------------------- the chain with stand-in legs
def stand_in_kit(tmp_path: Path) -> Path:
    d = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", d / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "quick.py").write_text("import sys\n", encoding="utf-8")
    ran = tmp_path / "ran"
    made = {"framework": "# makes: DRILL_FW_LIB\nmkdir -p \"$DRILL_FW_LIB\"\n", "homes": "# makes: DRILL_FW_HOME_PROOF\n: \"$DRILL_FW_LIB\"\nmkdir -p \"$DRILL_FW_HOME_PROOF\"\n",
            "p1b": ': "$DRILL_FW_HOME_PROOF"\n', "ai": ': "$DRILL_FW_HOME_PROOF"\n'}
    for leg in L.LEGS:
        (d / "drill" / "legs" / f"{leg}.sh").write_text(f'#!/usr/bin/env bash\n{made.get(leg, "")}echo {leg} >> "{ran}"\n', encoding="utf-8")
    return d


def chain_world(tmp_path):
    d = stand_in_kit(tmp_path)
    root = tmp_path / "lanes" / "drill-t1"
    for r in ("drishti", "drishti-genui-sample", "drishti-rachana"):
        (root / r).mkdir(parents=True)
        git(root / r, "init", "-q")
        (root / r / ".gitignore").write_text("/lib/\n")
        commit(root / r, "f.txt")
    site = tmp_path / "site.env"
    site.write_text(f"DRILL_BENCH_ROOT={tmp_path}/b\nDRILL_LANES_ROOT={tmp_path}/lanes\nDRILL_PLATFORM_ROOT={tmp_path}/p\nDRISHTI_PYTHON={sys.executable}\n"
                    f"DRILL_APP1_HOME={root}/drishti-banking\nDRILL_APP2_HOME={root}/drishti-genomics\nDRILL_APP2_ENGINE_BUILD=/x/t\nDRILL_API_VERSION=0.0.0\n")
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_"))}, "DRILL_SITE_ENV": str(site), "TMPDIR": str(tmp_path), "HOME": str(tmp_path),
           "DRILL_NO_INDEXER_MASK": "1", "DRILL_START_MIN_FREE_GB": "0", "DRILL_STOP_FREE_GB": "0", "DRILL_CLEAN": "0",
           **{f"DRILL_LEG_FREE_GB_{x}": "0" for x in L.LEGS}}
    run = lambda *a, **e: subprocess.run(["bash", str(d / "drill" / "chain.sh"), "--release", "t1", "--keep-going", *a], capture_output=True, text=True,
                                         env={**env, **e}, timeout=180)
    return d, root, env, run, tmp_path / "ran"


def test_the_chain_records_keys_and_after_a_fix_resume_runs_only_the_legs_whose_key_moved(tmp_path):
    d, root, env, run, ran = chain_world(tmp_path)
    r = run("--with-extras")
    assert r.returncode == 0, r.stdout + r.stderr
    store = tmp_path / "b" / "evidence" / "legs.tsv"
    rows = [x.split("\t") for x in store.read_text().splitlines()]
    assert sorted(x[2] for x in rows) == sorted(L.LEGS) and {x[5] for x in rows} == {"0"}
    journal = (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text().splitlines()
    assert {x.split("\t")[2] for x in journal} == {x[3] for x in rows}                     # the journal's third column is each leg's key
    assert (root / "drishti" / "lib" / "leg-keys" / "framework.key").is_file()
    ran.unlink()
    r = run("--with-extras", "--resume")
    assert r.returncode == 0 and not ran.exists() and r.stdout.count("skipped (green for its key") == len(L.LEGS), r.stdout + r.stderr
    commit(root / "drishti-genui-sample", "fix.py")                                       # a fix only extras reads
    r = run("--with-extras", "--resume")
    assert r.returncode == 0 and ran.read_text().split() == ["extras"], r.stdout + r.stderr
    ran.unlink()
    (d / "drill" / "legs" / "ai.sh").write_text((d / "drill" / "legs" / "ai.sh").read_text() + "# a kit change\n")
    r = run("--with-extras", "--resume")
    assert r.returncode == 0 and ran.read_text().split() == ["ai"], r.stdout + r.stderr   # the kit part: only the leg whose file changed
    ran.unlink()
    shutil.rmtree(tmp_path / "b" / "drill-t1-home-proof")                                  # an artefact a leg to run needs is gone: its producer runs again
    commit(root / "drishti-genui-sample", "fix2.py")
    (d / "drill" / "legs" / "p1b.sh").write_text((d / "drill" / "legs" / "p1b.sh").read_text() + "# p1b again\n")
    r = run("--with-extras", "--resume")
    assert r.returncode == 0 and ran.read_text().split() == ["homes", "p1b", "extras"], r.stdout + r.stderr


def test_a_leg_whose_producer_left_no_artefact_of_its_key_is_refused_and_a_key_that_cannot_be_computed_too(tmp_path):
    d, root, env, run, ran = chain_world(tmp_path)
    assert run("--to", "homes").returncode == 0
    (root / "drishti" / "lib" / "leg-keys" / "framework.key").write_text("another\n")
    r = run("--only", "homes")
    assert r.returncode == 1 and "NOT run" in r.stderr and "framework" in r.stderr, r.stdout + r.stderr
    (root / "drishti" / "stray.txt").write_text("x")
    r = run("--only", "framework")
    assert r.returncode == 1 and "its key cannot be computed" in r.stdout and "stray.txt" in r.stdout, r.stdout + r.stderr
    last = (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text().splitlines()[-1].split("\t")
    assert last[1:4] == ["framework", "-", "3"]


def test_a_leg_whose_inputs_move_while_it_runs_is_red(tmp_path):
    d, root, env, run, ran = chain_world(tmp_path)
    (d / "drill" / "legs" / "extras.sh").write_text(f'#!/usr/bin/env bash\necho more >> "{root}/drishti-genui-sample/f.txt"\n')
    r = run("--only", "extras")
    assert r.returncode == 1 and "inputs moved while it ran" in r.stdout, r.stdout + r.stderr


def test_a_leg_s_recipe_says_what_it_gets_and_what_its_files_set(monkeypatch):
    L.reset()
    env = {"DRILL_FW_HOME_PROOF": "/x/home-proof", "DRISHTI_TOKEN_SECRET": "do-not-print-me"}
    out = "\n".join(L.env_of("ai", env))
    assert "drill/legs/ai.sh:" in out and "H=$DRILL_FW_HOME_PROOF" in out and "drill/legs/lib.sh:" in out and "export DRISHTI_TOKEN_SECRET=" in out
    assert "env DRISHTI_TOKEN_SECRET sha256:" in out and "do-not-print-me" not in out
