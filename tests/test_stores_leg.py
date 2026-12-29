# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The drill's stores leg (i12 storage T6b): after app1 in the chain, one store_stack run per store compared with the Delta reference, a red store makes the leg red."""
import re
import subprocess
from pathlib import Path

DRILL = Path(__file__).resolve().parent.parent / "drill"
LEG = DRILL / "legs" / "stores.sh"


def test_the_leg_follows_app1_and_is_in_the_chain_header():
    chain = (DRILL / "chain.sh").read_text()
    legs = re.search(r"^LEGS=\((.*)\)", chain, re.M).group(1).split()
    assert legs[legs.index("app1") + 1] == "stores" and "stores" in legs
    assert "#   stores " in chain


def test_the_leg_is_valid_shell():
    assert subprocess.run(["bash", "-n", str(LEG)]).returncode == 0


def test_the_leg_compares_every_store_with_the_delta_reference_and_runs_the_contract():
    s = LEG.read_text()
    assert "DRILL_STORES:-iceberg,files,postgres,aerospike" in s
    assert 'one delta --no-pytest' in s                                   # the reference: checksums only
    assert '--compare "$SS/delta"' in s
    assert "|| true" not in s and "RED=1" in s                            # a red store is a red leg, the other stores still run
    assert "store_stack.py run --store" in s


def test_the_clean_up_knows_the_leg_and_the_preflight_asks_for_docker():
    assert '"stores":' in (DRILL / "clean.py").read_text()
    ready = (DRILL / "drill_ready.py").read_text()
    assert "def docker_row" in ready and 'c.check("0", "docker usable' in ready


def test_store_files_leaves_the_log_of_a_failed_lake_build_in_the_runs_files_run(tmp_path):
    s = LEG.read_text()
    block = s[s.index('  if [ "$s" = files ]; then'):]
    block = block[:block.index("\n  fi\n") + 5]
    old = tmp_path / "logs" / "files-run"
    old.mkdir(parents=True)
    (old / "stale.BUILD-failed.log").write_text("an older run\n")
    built = tmp_path / "state" / "files" / "cache"
    built.mkdir(parents=True)
    (built / "abc.BUILD-failed.log").write_text("lake_cache: exit 1\n")
    env = {"PATH": "/usr/bin:/bin", "SS": str(tmp_path / "state"), "DRILL_LOG_DIR": str(tmp_path / "logs"), "s": "files"}
    assert subprocess.run(["bash", "-c", block], env=env).returncode == 0
    assert sorted(p.name for p in old.iterdir()) == ["abc.BUILD-failed.log"]       # this run's log only
