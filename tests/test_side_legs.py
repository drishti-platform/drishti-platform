# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The clean room and the upgrade proof as legs from minute 0 (release process R1): drill/room.py, legs/cleanroom.sh, legs/upgrade.sh and their place in the kit.
Stand-ins for the release tool, heavy.sh and the legs: no Maven, no JVM, no server, no slot of the machine."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import evidence  # noqa: E402
import legkeys as L  # noqa: E402
import room  # noqa: E402
import run_id  # noqa: E402
import stages  # noqa: E402
import upgrade_ports  # noqa: E402


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def repo(d: Path) -> str:
    d.mkdir(parents=True)
    git(d, "init", "-q")
    git(d, "commit", "-q", "--allow-empty", "-m", "x")
    return git(d, "rev-parse", "HEAD")


def put(f: Path, text: str) -> Path:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    f.chmod(0o755)
    return f


def key_env(tmp_path, **more):
    L.reset()
    return {"PATH": os.environ["PATH"], "DRILL_ROOT": str(tmp_path / "root"), "DRILL_RELEASE": "t1", "DRILL_BENCH_ROOT": str(tmp_path / "b"), "DRILL_TOOLS_PRINT": "tool x",
            "DRILL_ROOM_DIR": str(tmp_path / "b" / "room"), "DRILL_STACK_SNAPSHOT": str(tmp_path / "b" / "snap"), **more}


def test_the_clean_room_builds_on_no_leg_and_the_upgrade_proof_on_the_clean_room():
    assert L.upstream("cleanroom") == [] and L.upstream("upgrade") == ["cleanroom"]
    assert not L.closure("cleanroom")[1] and not L.closure("upgrade")[1]
    assert {"drill/room.py"} <= set(L.closure("cleanroom")[0])
    assert {"drill/upgrade_proof.sh", "drill/upgrade_checks.py", "drill/upgrade_var_page.py"} <= set(L.closure("upgrade")[0])
    assert set(stages.SIDE_READS) == set(run_id.SIDE_LEGS) and "drishti-platform" in stages.SIDE_READS["cleanroom"]


def test_a_new_stack_snapshot_moves_the_upgrade_proofs_key_alone_and_the_branch_names_move_none(tmp_path):
    put(tmp_path / "b" / "snap" / "ID", "one\n")
    before = {x: L.key_of(x, key_env(tmp_path))[0] for x in ("cleanroom", "upgrade")}
    same = key_env(tmp_path, DRILL_LIST_BRANCH="s15/cut", DRILL_ROOM_RELEASE="s15")
    assert {x: L.key_of(x, same)[0] for x in before} == before
    put(tmp_path / "b" / "snap" / "ID", "two\n")
    after = {x: L.key_of(x, key_env(tmp_path))[0] for x in before}
    assert after["cleanroom"] == before["cleanroom"] and after["upgrade"] != before["upgrade"]
    L.reset()


def test_the_rehearsal_is_not_wrapped_and_only_its_clean_room_takes_a_slot(tmp_path):
    env = {"DRILL_RELEASE": "t1", "DRILL_ROOM_RELEASE": "s9", "DRILL_RELEASE_INI": "/r.ini", "DRISHTI_PYTHON": "py", "HOME": "/h", "DRILL_LIST_BRANCHES": "a=b", "XDG_CACHE_HOME": "/c"}
    lists, rehearse = room.commands(env, tmp_path)
    assert lists[:4] == ["py", "-m", "release", "lists"] and rehearse[:4] == ["py", "-m", "release", "rehearse"] and ["--branch", "a=b"] == lists[-2:]
    assert rehearse[rehearse.index("--heavy") + 1] == "env HEAVY_DURING_DRILL=1 HEAVY_TIMEOUT=150m /c/drishti-lanes/heavy.sh"
    assert "heavy.sh" not in " ".join(rehearse[:4])
    child = room.clean_env({**env, "MAVEN_OPTS": "-Dx", "PYTHONPATH": "/p", "HEAVY_SLOT_HELD": "1", "PATH": "/bin"})
    assert child == {"HOME": "/h", "PATH": "/bin", "XDG_CACHE_HOME": "/c", "HEAVY_DURING_DRILL": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def world(tmp_path):
    root, bench = tmp_path / "root", tmp_path / "b"
    sha = repo(root / "drishti")
    put(root / "drishti-platform" / "release" / "__init__.py", "")
    put(root / "drishti-platform" / "release" / "cli.py", "")
    put(root / "drishti-platform" / "release" / "__main__.py",
        "import sys, pathlib, os\na = sys.argv[1:]\n"
        "if a[0] == 'lists':\n    out = pathlib.Path(a[a.index('--out') + 1]); out.mkdir(parents=True)\n"
        f"    s = 'drishti drishti develop ' + pathlib.Path({str(tmp_path / 'sha')!r}).read_text() + '\\n'\n    (out / 'shas.txt').write_text(s); (out / 'cut.txt').write_text(s)\n"
        f"else:\n    pathlib.Path({str(tmp_path / 'ran')!r}).write_text(' '.join(a))\n")
    put(tmp_path / "sha", sha)
    ini = put(tmp_path / "release.ini", "[release]\nsources = /nope\n")
    env = {**os.environ, "DRILL_ROOT": str(root), "DRILL_BENCH_ROOT": str(bench), "DRILL_ROOM_DIR": str(bench / "room"), "DRILL_RELEASE": "t1", "DRILL_RELEASE_INI": str(ini),
           "DRISHTI_PYTHON": sys.executable}
    return env, sha


def test_the_leg_runs_the_rehearsal_on_the_commits_of_the_drills_clones_only(tmp_path):
    env, _ = world(tmp_path)
    old = put(tmp_path / "b" / "room" / "ro" / "f", "x")
    old.parent.chmod(0o500)                                                     # the last run's read-only files
    assert room.run(env) == 0 and (tmp_path / "ran").read_text().startswith("rehearse --release t1") and not old.exists()
    (tmp_path / "ran").unlink()
    put(tmp_path / "sha", "0" * 40)
    with pytest.raises(room.Stop, match="not the drill's commits"):
        room.run(env)
    assert not (tmp_path / "ran").exists()


def test_the_build_folder_outside_the_bench_scratch_is_not_removed(tmp_path):
    (tmp_path / "keep").mkdir()
    with pytest.raises(room.Stop, match="not inside"):
        room.empty(tmp_path / "keep", tmp_path / "b")
    assert (tmp_path / "keep").is_dir()


def test_check_names_what_the_side_legs_lack(tmp_path):
    rows = {n: ok for n, ok, _ in room.check({"HOME": str(tmp_path), "DRILL_RELEASE_INI": str(tmp_path / "no.ini"), "DRILL_STACK_SNAPSHOT": str(tmp_path / "no")})}
    assert rows and not any(rows.values())


def test_the_upgrade_leg_takes_a_slot_for_the_proof_and_refuses_without_a_build(tmp_path):
    heard = tmp_path / "heard"
    put(tmp_path / "cache" / "drishti-lanes" / "heavy.sh", f'#!/usr/bin/env bash\necho "$HEAVY_DURING_DRILL $HEAVY_TIMEOUT $BUILD $SNAPSHOT ${{@: -1}}" >> "{heard}"\n')
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"), "TMPDIR": str(tmp_path), "DRILL_BENCH_ROOT": str(tmp_path / "b"),
           "DRILL_ROOT": str(tmp_path / "root"), "DRILL_LOG_DIR": str(tmp_path / "logs"), "DRILL_STATE": str(tmp_path / "state"), "DRILL_ROOM_DIR": str(tmp_path / "room"),
           "DRILL_STACK_SNAPSHOT": str(tmp_path / "snap"), "DRILL_ROOM_RELEASE": "t1", "DRISHTI_PYTHON": sys.executable}
    leg = ["bash", str(ROOT / "drill" / "legs" / "upgrade.sh")]
    r = subprocess.run(leg, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "run leg cleanroom first" in r.stdout and not heard.exists()
    build = tmp_path / "room" / "clean-room-t1" / "home"
    put(build / "IdeaProjects" / "drishti-platform" / "drishti" / "lib" / "drishti-server-exec.jar", "")
    put(tmp_path / "snap" / "origin.env", "")
    r = subprocess.run(leg, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    said = heard.read_text().split()
    assert said[:4] == ["1", "65m", str(build), str(tmp_path / "snap")] and said[4].endswith("upgrade_proof.sh")


def test_a_snapshot_holds_the_stack_without_its_process_state(tmp_path):
    fw, envs, app, out = (tmp_path / x for x in ("fw", "envs", "app", "out"))
    repo(fw)
    put(fw / "data" / "tables" / "t", "x")
    put(fw / "data" / "logs" / "l", "x")
    put(fw / "config" / "site.yaml", "mine")
    put(app / "modules" / "banking-1.dmod", "x")
    for f in ("base.ini", "stack/stack.yaml", "stack/member.ini", "stack/stack.ini", "stack/secrets.env", "stack/nodes/a.yaml"):
        put(envs / f, "x")
    r = subprocess.run(["bash", str(ROOT / "drill" / "stack_snapshot.sh"), "--framework", str(fw), "--envs", str(envs), "--app", str(app), "--out", str(out)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    now = out / "current"
    assert (now / "ID").read_text().strip() == now.resolve().name and (now / "home" / "data" / "tables" / "t").is_file() and not (now / "home" / "data" / "logs").exists()
    assert (now / "home" / "config" / "site.yaml").is_file() and (now / "app" / "modules" / "banking-1.dmod").is_file() and f"OWN={fw}" in (now / "origin.env").read_text()
    assert (now.resolve().stat().st_mode & 0o077) == 0


def test_a_snapshot_is_never_written_inside_a_git_tree(tmp_path):
    fw, envs, app = (tmp_path / x for x in ("fw", "envs", "app"))
    repo(fw)
    envs.mkdir()
    app.mkdir()
    repo(tmp_path / "tree")
    for out in (tmp_path / "tree" / "deep" / "out", tmp_path / "tree" / ".git" / "out"):
        r = subprocess.run(["bash", str(ROOT / "drill" / "stack_snapshot.sh"), "--framework", str(fw), "--envs", str(envs), "--app", str(app), "--out", str(out)],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 3 and "inside a git tree" in r.stderr and not out.exists(), r.stdout + r.stderr


def test_the_copy_moves_its_ports_and_names_any_file_that_still_holds_one(tmp_path):
    put(tmp_path / "envs" / "stack" / "member.ini", "seed = http://127.0.0.1:18480\nport=18791\n")
    put(tmp_path / "home" / "config" / "a.yaml", "console: 17480\nsize: 118480\nv: 1.18480\n")
    put(tmp_path / "home" / "data" / "t.jsonl", '{"notional": 18480, "v": 18792.5}\n')
    put(tmp_path / "apps" / "banking" / "bin.dmod", "PK\0 http://h:18480")
    upgrade_ports.move(tmp_path)
    assert (tmp_path / "envs" / "stack" / "member.ini").read_text() == "seed = http://127.0.0.1:28480\nport=28791\n"
    assert (tmp_path / "home" / "config" / "a.yaml").read_text() == "console: 27480\nsize: 118480\nv: 1.18480\n"
    assert upgrade_ports.naming(tmp_path) == []
    put(tmp_path / "home" / "data" / "net.txt", "peer http://host:18792/x\n")
    put(tmp_path / "home" / "data" / "s.json", '{"serverPort": "18480"}\n')
    assert upgrade_ports.naming(tmp_path) == ["home/data/net.txt", "home/data/s.json"] and upgrade_ports.main([str(tmp_path)]) == 1


def proof_world(tmp_path):
    """A build, a snapshot and stand-ins for the interpreter and java: the real drill/upgrade_proof.sh, nothing started."""
    r = tmp_path / "build" / "IdeaProjects" / "drishti-platform"
    put(r / "drishti" / "lib" / "drishti-server-exec.jar", "")
    put(r / "drishti" / "config" / "distributions" / "kernel.yaml", "x: 1\n")
    put(r / "drishti-banking" / "modules" / "banking" / "java" / "banking-service" / "target" / "a.jar", "")
    (r / "drishti-modules" / "modules" / "sa_cva_py").mkdir(parents=True)
    snap = tmp_path / "snap"
    put(snap / "ID", "abc\n")
    put(snap / "origin.env", "OWN=/nowhere/fw\nENVDIR=/nowhere/envs\nAPPDIR=/nowhere/app\n")
    put(snap / "home" / "data" / "t.txt", "x\n")
    put(snap / "app" / "distribution" / "drishti.banking.yaml", "lenses:\n")
    put(snap / "app" / "modules" / "sa_cva_py-0.1.0.dmod", "PK")                # the installation has this sample: the upgrade keeps it
    for f in ("base.ini", "banking.ini", "stack-dist.ini", "stack/member.ini", "stack/stack.ini", "stack/nodes/n.yaml"):
        put(snap / "envs" / f, "a = 1\n")
    put(snap / "envs" / "stack" / "stack.yaml", "port: 18480\n")
    put(snap / "envs" / "stack" / "secrets.env", "DRISHTI_TOKEN_SECRET=topsecretvalue\n")
    seen = tmp_path / "seen"
    put(tmp_path / "py" / "python", f'#!/usr/bin/env bash\n[ "$1" != -B ] || exec "{sys.executable}" "$@"\necho "$* secret=${{DRISHTI_TOKEN_SECRET:-none}}" >> "{seen}"\n'
        'case "$*" in *upgrade_checks.py*) echo "PASS one"; echo "     a detail $DRISHTI_TOKEN_SECRET";; *var_page.py*) echo "PASS page";; *) echo "log $DRISHTI_TOKEN_SECRET";; esac\n')
    put(tmp_path / "jdk" / "bin" / "java", f'#!/usr/bin/env bash\necho "java $* secret=${{DRISHTI_TOKEN_SECRET:-none}}" >> "{seen}"\n')
    mem = put(tmp_path / "meminfo", f"MemAvailable: {64 * 1024 * 1024} kB\n")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMPDIR": str(tmp_path), "BUILD": str(tmp_path / "build"), "SNAPSHOT": str(snap), "OUT": str(tmp_path / "copy"),
           "EVIDENCE": str(tmp_path / "ev"), "DRISHTI_PYTHON": str(tmp_path / "py" / "python"), "DRILL_JAVA_HOME": str(tmp_path / "jdk"), "UPGRADE_MEMINFO": str(mem)}
    run = lambda **more: subprocess.run(["bash", str(ROOT / "drill" / "upgrade_proof.sh")], env={**env, **more}, capture_output=True, text=True, timeout=120)
    return snap, seen, mem, run


def test_the_proof_installs_no_sample_the_installation_did_not_have(tmp_path):
    snap, seen, _, run = proof_world(tmp_path)
    (snap / "app" / "modules" / "sa_cva_py-0.1.0.dmod").unlink()
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "module pack" not in seen.read_text()


def test_the_proof_keeps_the_copy_closed_and_the_secrets_out_of_the_builds_steps_and_of_its_own_log(tmp_path):
    _, seen, _, run = proof_world(tmp_path)
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    said = seen.read_text().splitlines()
    build = [x for x in said if " pack " in x or " install " in x]
    assert len(build) >= 4 and all(x.endswith("secret=none") for x in build), said
    assert all(x.endswith("secret=topsecretvalue") for x in said if " start cluster " in x or "upgrade_checks.py" in x), said
    assert "topsecretvalue" not in r.stdout + r.stderr and "PASS one" in r.stdout and "a detail" not in r.stdout
    assert [(tmp_path / x).stat().st_mode & 0o077 for x in ("copy", "ev", "copy/envs/stack/secrets.env")] == [0, 0, 0]
    assert (tmp_path / "copy" / "envs" / "stack" / "stack.yaml").read_text() == "port: 28480\n"


def test_the_proof_starts_nothing_while_the_copy_names_a_port_of_the_stack_or_memory_stays_short(tmp_path):
    snap, seen, mem, run = proof_world(tmp_path)
    put(snap / "home" / "data" / "peers.txt", "http://127.0.0.1:18791\n")
    r = run()
    assert r.returncode == 1 and "still names a port" in r.stdout and "start cluster" not in seen.read_text(), r.stdout + r.stderr
    mem.write_text("MemAvailable: 1 kB\n")
    r = run(UPGRADE_MEM_WAIT_S="1", UPGRADE_MEM_POLL_S="1")
    assert r.returncode == 1 and "waiting for 24 GB" in r.stdout and "after waiting" in r.stdout


def test_the_evidence_file_masks_what_looks_like_a_secret():
    bearer, jwt = "Authorization: Bearer abcdefghij.klm", "eyJ" + "a" * 10 + "." + "b" * 10 + "." + "c" * 5
    text = evidence.masked(f"DRISHTI_TOKEN_SECRET=hunter22 password: 'pw-1' \"apiKey\": \"zz9\"\n{bearer}\n{jwt}\n| framework | 0123abcd |")
    for gone in ("hunter22", "pw-1", "zz9", "abcdefghij.klm", jwt):
        assert gone not in text
    assert "| framework | 0123abcd |" in text and "DRISHTI_TOKEN_SECRET=***" in text


def test_the_disk_a_drill_needs_counts_the_side_legs_beside_the_waves():
    assert run_id.need_gb([*run_id.LEGS, *run_id.SIDE_LEGS]) == run_id.need_gb(list(run_id.LEGS)) + 40 == 195


def site_env(tmp_path, root):
    site = put(tmp_path / "site.env", f"DRILL_BENCH_ROOT={tmp_path}/b\nDRILL_LANES_ROOT={tmp_path}/lanes\nDRILL_PLATFORM_ROOT={tmp_path}/p\nDRISHTI_PYTHON={sys.executable}\n"
                                      f"DRILL_APP1_HOME={root}/drishti-banking\nDRILL_APP2_HOME={root}/drishti-genomics\nDRILL_APP2_ENGINE_BUILD=/x/t\nDRILL_API_VERSION=0.0.0\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DRILL_", "DRISHTI_", "HEAVY_"))}
    return {**env, "DRILL_SITE_ENV": str(site), "TMPDIR": str(tmp_path), "HOME": str(tmp_path), "DRILL_NO_INDEXER_MASK": "1", "DRILL_START_MIN_FREE_GB": "0",
            "DRILL_STOP_FREE_GB": "0", "DRILL_CLEAN": "0", "DRILL_PREFLIGHT": "0", "DRILL_JAVA_HOME": os.environ.get("DRILL_JAVA_HOME", "/usr/lib/jvm/java-25-openjdk-amd64"),
            **{f"DRILL_LEG_FREE_GB_{x}": "0" for x in (*run_id.LEGS, *run_id.SIDE_LEGS)}}


def test_the_chain_runs_a_side_leg_only_when_it_is_named(tmp_path):
    chain = ["bash", str(ROOT / "drill" / "chain.sh"), "--release", "t1", "--dry"]
    env = site_env(tmp_path, tmp_path / "root")
    r = subprocess.run(chain, capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0 and "leg cleanroom" not in r.stdout and "leg upgrade" not in r.stdout, r.stdout + r.stderr
    r = subprocess.run([*chain, "--only", "cleanroom"], capture_output=True, text=True, env=env, timeout=60)
    assert "leg cleanroom" in r.stdout and "leg libs" not in r.stdout, r.stdout + r.stderr


def test_parallel_starts_the_clean_room_beside_libs_and_the_upgrade_proof_after_it(tmp_path):
    kit = tmp_path / "idx"
    shutil.copytree(ROOT / "drill", kit / "drill", ignore=shutil.ignore_patterns("__pycache__"))
    put(kit / "quick.py", "import sys\n")
    shutil.copy(ROOT / "evidence_check.py", kit)
    ran = tmp_path / "ran"
    for leg in (*run_id.LEGS, *run_id.SIDE_LEGS):
        more = {"homes": 'mkdir -p "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"\n',
                "libs": f'for i in $(seq 100); do grep -q cleanroom "{ran}" && break; sleep 0.1; done; grep -q cleanroom "{ran}" || exit 1\n',   # beside libs, not after it
                "cleanroom": ('# makes: DRILL_ROOM_DIR\nmkdir -p "$DRILL_ROOM_DIR"\n'      # ends only after app2 started (wave 2 is not held), then takes a while
                              f'for i in $(seq 300); do grep -qx app2 "{ran}" && break; sleep 0.1; done; grep -qx app2 "{ran}" || exit 1\nsleep 2; echo cleanroom-end >> "{ran}"\n'),
                "upgrade": f': "$DRILL_ROOM_DIR"\nsleep 2; echo upgrade-end >> "{ran}"\n'}.get(leg, "")
        put(kit / "drill" / "legs" / f"{leg}.sh", f'#!/usr/bin/env bash\necho {leg} >> "{ran}"\n{more}')
    root = tmp_path / "lanes" / "drill-t1"
    repo(root / "drishti")
    env = {**site_env(tmp_path, root), "DRILL_SIDE_LEGS": "cleanroom upgrade"}
    r = subprocess.run(["bash", str(kit / "drill" / "parallel.sh"), "--release", "t1"], capture_output=True, text=True, env=env, timeout=120)
    order = ran.read_text().split()
    assert order.index("cleanroom") < order.index("upgrade") and "libs" in order and "framework" in order, r.stdout + r.stderr
    # the slot rule (owner 12-30): the third leg of wave 2 waits for the clean room and for the upgrade copy
    assert order.index("cleanroom-end") < order.index("upgrade-end") < order.index("stores"), order
    journal = (tmp_path / "b" / "logs" / "t1" / "drill" / "chain.journal.tsv").read_text()
    assert [x.split("\t")[3] for x in journal.splitlines() if x.split("\t")[1] in run_id.SIDE_LEGS] == ["0", "0"], journal


def test_the_port_check_reads_no_module_cache_audit_history_or_prose(tmp_path):
    """A copied stack's unpacked module files, audit history and guides name the old ports as text; a started copy reads none of them to reach a node."""
    for rel in ("home/data/cache/modules/banking/1.7.0-x/guides/VAR_GUIDE.md", "home/data/cache/modules/banking/1.7.0-x/packs/s/pnl.jsonl",
                "home/data/console/module-parts/banking/1.7.0-y/guides/G.md", "home/data/fstore/items/audit/2026-12-31/host-18480-0000.jsonl",
                "home/data/testdata/README.md", "home/data/stack/nodes/b/data/cache/modules/m/1.0.0-z/README.md"):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('see http://localhost:18480/ and "port": 18791\n')
    assert upgrade_ports.naming(tmp_path) == []
    y = tmp_path / "home/data/cache/modules/banking/1.7.0-x/module.yaml"       # a settings file there is still moved, and checked
    y.write_text("server.port=18480\n")
    upgrade_ports.move(tmp_path)
    assert "28480" in y.read_text() and upgrade_ports.naming(tmp_path) == []
    (tmp_path / "home/data/net.txt").write_text("peer http://host:18792/\n")
    assert upgrade_ports.naming(tmp_path) == ["home/data/net.txt"]


def test_a_leg_never_changes_what_other_legs_read():
    """The proof home and the shared lake cache have readers while legs run side by side: ai keeps its jar in a folder of its own, app1 clears its own cache only."""
    ai = (ROOT / "drill" / "legs" / "ai.sh").read_text(encoding="utf-8")
    assert "$H\"/lib" not in ai and "$H/lib" not in ai and "export DRISHTI_LIB_PATH=$ST/ai-ext" in ai
    app1 = (ROOT / "drill" / "legs" / "app1.sh").read_text(encoding="utf-8")
    calls = [x.split("#")[0] for x in app1.splitlines() if x.startswith("clean_building ")]
    assert calls and not any("$DRISHTI_LAKE_CACHE" in x for x in calls)
