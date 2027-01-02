# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The sample modules are no part of a release: the Banking leg runs without them, the nightly sample part runs with them, and the upgrade keeps
whatever an installation already had."""
from pathlib import Path

DRILL = Path(__file__).resolve().parents[1] / "drill"


def text(name: str) -> str:
    return (DRILL / name).read_text(encoding="utf-8")


def test_the_release_leg_leaves_the_samples_out():
    leg = text("legs/app1.sh")
    assert "export PYTEST_ADDOPTS='-m \"not sample\"'" in leg
    assert 'export MAVEN_ARGS="${MAVEN_ARGS--o} -Ddrishti.samples=false"' in leg
    assert leg.index("-Ddrishti.samples=false") < leg.index("--parts preflight,build")


def test_the_nightly_sample_part_runs_the_sample_parts_with_the_default():
    run = text("samples.sh")
    assert "--parts preflight,build,pack,install,sample,sample-it" in run
    assert "drishti.samples" not in run and "not sample" not in run and "unset PYTEST_ADDOPTS MAVEN_ARGS" in run


def test_the_upgrade_keeps_the_samples_an_installation_had_and_checks_both_states():
    proof, checks = text("upgrade_proof.sh"), text("upgrade_checks.py")
    assert 'compgen -G "$P/old-modules/*/$m-*.dmod"' in proof
    assert '"sa_ccr_py" in packed' in checks and "python tools/drishti.py module add sa_ccr_py" in checks
