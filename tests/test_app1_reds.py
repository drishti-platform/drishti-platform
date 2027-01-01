# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""Leg app1 goes on after red unit tests of the two named classes and after nothing else (drill/app1_reds.py)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill"))
import app1_reds  # noqa: E402

PACKAGE, CLASS, METHOD = "com.ash.drishtiplatform.banking.var", "VarPvStreamEngineRouteTest", "aRestartReplaysTheTopicAndAppliesNothingAgain"
JAVA, REPORTS = "modules/banking/java/service/src/test/java/" + PACKAGE.replace(".", "/"), "modules/banking/java/service/target/surefire-reports"
ASSERT = '<failure message="expected: &quot;nothing new&quot;" type="org.opentest4j.AssertionFailedError"/>'


def report(top: Path, cls: str, cases: dict[str, str]) -> Path:
    f = top / REPORTS / f"TEST-{PACKAGE}.{cls}.xml"
    f.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(f'<testcase name="{n}" classname="{PACKAGE}.{cls}">{x}</testcase>' for n, x in cases.items())
    f.write_text(f'<testsuite tests="{len(cases)}" failures="{body.count("<failure")}" errors="{body.count("<error")}">{body}</testsuite>')
    return f


@pytest.fixture
def app(tmp_path):
    """An application after its build: one test of a known class red, the others green, beside helpers and an abstract class that are no test."""
    src = tmp_path / JAVA
    src.mkdir(parents=True)
    for name, text in {"VarPvStreamTest": "class VarPvStreamTest {\n @Test void a() {} }", CLASS: f"class {CLASS} extends VarPvStreamTest {{ }}", "OtherTest": "class OtherTest { @Test void b() {} }",
                       "TestDataBook": "class TestDataBook { }", "ReaderTest": "abstract class ReaderTest { @Test void c() {} }"}.items():
        (src / f"{name}.java").write_text(text)
    it = tmp_path / "tests/it/src/test/java/x"
    it.mkdir(parents=True)
    (it / "GoldenTest.java").write_text("class GoldenTest { @Test void g() {} }")
    report(tmp_path, "VarPvStreamTest", {"a": ""})
    report(tmp_path, "OtherTest", {"b": ""})
    report(tmp_path, CLASS, {METHOD: ASSERT, "a": ""})
    return tmp_path


def run(app: Path) -> tuple[int, str]:
    out = app / "known.tsv"
    return app1_reds.main([str(app), str(out)]), out.read_text()


def test_a_red_of_a_named_class_goes_on_and_is_written_down(app, capsys):
    rc, known = run(app)
    said = capsys.readouterr().out
    assert rc == 0 and known.startswith(f"{PACKAGE}.{CLASS}.{METHOD}\t") and "3 of 3 test classes" in said and "KNOWN RED, accepted for i12, not green" in said


def test_every_red_of_both_named_classes_goes_on_each_by_name(app):
    error = '<error message="Cannot invoke describe()" type="java.lang.NullPointerException"/>'
    report(app, CLASS, {METHOD: ASSERT, "a": error})
    report(app, "VarPvStreamTest", {"a": ASSERT})
    rc, known = run(app)
    assert rc == 0 and [x.split("\t")[0].rsplit(".", 2)[1:] for x in known.splitlines()] == [[CLASS, METHOD], [CLASS, "a"], ["VarPvStreamTest", "a"]]
    assert "error java.lang.NullPointerException: Cannot invoke describe()" in known


def test_the_names_are_exactly_two():
    assert app1_reds.KNOWN == {f"{PACKAGE}.VarPvStreamTest", f"{PACKAGE}.{CLASS}"}


def test_no_red_at_all_goes_on_and_writes_nothing(app):
    report(app, CLASS, {METHOD: "", "a": ""})
    assert run(app) == (0, "")


@pytest.mark.parametrize("what", ["a red beside the known ones", "the same in another class", "an error in another class", "a name that only begins alike", "no report", "a broken report", "an empty report",
                                  "a class of the source left out", "a report without a source", "a skipped test", "a skipped test of a named class"])
def test_anything_else_stops(app, what):
    if what == "a red beside the known ones":
        report(app, "OtherTest", {"b": ASSERT})
    elif what == "the same in another class":
        report(app, CLASS, {METHOD: "", "a": ""})
        report(app, "OtherTest", {METHOD: ASSERT})
    elif what == "an error in another class":
        report(app, "OtherTest", {"b": '<error message="timed out" type="java.util.concurrent.TimeoutException"/>'})
    elif what == "a name that only begins alike":
        (app / JAVA / "VarPvStreamTestMoreTest.java").write_text("class VarPvStreamTestMoreTest { @Test void m() {} }")
        report(app, "VarPvStreamTestMoreTest", {"m": ASSERT})
    elif what == "a skipped test of a named class":
        report(app, CLASS, {METHOD: ASSERT, "a": "<skipped/>"})
    elif what == "no report":
        (app / REPORTS / f"TEST-{PACKAGE}.{CLASS}.xml").unlink()
    elif what == "a skipped test":
        report(app, "OtherTest", {"b": "<skipped/>"})
    elif what == "a broken report":
        (app / REPORTS / f"TEST-{PACKAGE}.OtherTest.xml").write_text("<testsuite><testcase")
    elif what == "an empty report":
        report(app, "OtherTest", {})
    elif what == "a class of the source left out":
        (app / JAVA / "NewTest.java").write_text("class NewTest { @ParameterizedTest void n() {} }")
    else:
        report(app, "GoneTest", {"g": ""})
    assert run(app) == (1, "")


#: the stand-in of tools/drill.py: which parts ran, with which MAVEN_ARGS; an install leaves the package where the leg looks
STUB = ("import os, sys\nparts = sys.argv[sys.argv.index('--parts') + 1]\n"
        "open(os.environ['RAN'], 'a').write(parts + ' ' + os.environ.get('MAVEN_ARGS', '-').strip() + '\\n')\n"
        "open(os.environ['RAN'] + '.homes', 'a').write(parts + ' ' + os.environ.get('DRISHTI_MODULES_HOME', '-') + '\\n')\n"
        "if 'install' in parts:\n    d = os.path.join(os.environ['DRISHTI_APP_HOME'], 'modules')\n    os.makedirs(d, exist_ok=True)\n    open(os.path.join(d, 'banking-1.dmod'), 'w').close()\n")


def leg_world(app, top):
    (app / "tools").mkdir()
    (app / "tools/drill.py").write_text(STUB)
    (app / "tests/console").mkdir(parents=True)
    (app / "tests/console/conftest.py").write_text("")
    (app / "tests/console/var_stack.py").write_text("def shared_cache_folder():\n    return 'lake'\n")
    fw = top / "drishti"
    (fw / "tools/drillkit").mkdir(parents=True)
    (fw / "tools/drillkit/lake_cache.py").write_text("print('h')\n")
    (top / "m2/com").mkdir(parents=True)
    (top / "load").write_text("0.1 0 0 1/1 1\n")
    env = {**os.environ, "RAN": str(top / "ran"), "DRILL_ROOT": str(top), "DRILL_LOG_DIR": str(top / "logs"), "DRILL_STATE": str(top / "state"), "DRILL_APP1_HOME": str(app), "DRILL_APP1_M2": str(top / "m2"),
           "DRILL_APP1_STATE": str(top / "app1"), "DRILL_RUPAKA_HOME": str(top), "DRILL_RUPAKA_M2": str(top), "DRILL_FW_HOME_APP1": str(top), "DRILL_FW_M2": str(top / "m2"), "DRILL_LOADAVG": str(top / "load"),
           "DRISHTI_LAKE_CACHE": str(top / "lakes"), "DRILL_APP1_LAKE_CACHE": str(top / "lakes1"), "DRISHTI_PYTHON": sys.executable, "DRILL_APP1_CONSOLE_TIMEOUT": "1m", "DRILL_BENCH_ROOT": str(top), "W": str(fw)}
    env.pop("MAVEN_ARGS", None)
    env["DRISHTI_MODULES_HOME"] = str(top / "domain-modules")
    return env


# R7: after pack and install, the Java side (start,goldens,it) and the UI side (its own install, then console,browser) run at once; the timing part last, alone
@pytest.mark.parametrize("second, rc, parts", [("", 0, ["preflight,build", "pack,install", "start,goldens,it", "install", "console,browser", "timing"]), (ASSERT, 1, ["preflight,build"])])
def test_the_leg_goes_on_only_after_the_check(app, tmp_path_factory, second, rc, parts):
    top = tmp_path_factory.mktemp("leg")
    report(app, "OtherTest", {"b": second})
    env = leg_world(app, top)
    r = subprocess.run(["bash", str(ROOT / "drill/legs/app1.sh")], env=env, capture_output=True, text=True, timeout=120)
    ran = [x.split(" ", 1) for x in (top / "ran").read_text().splitlines()]
    got = [x[0] for x in ran]
    assert r.returncode == rc and got[:2] == parts[:2] and sorted(got) == sorted(parts) and got[-1] == parts[-1], r.stdout + r.stderr
    if len(parts) > 2:
        assert got.index("install") < got.index("console,browser")                  # the UI side installs into its own home first
    assert ("app1 ENDS HERE" in r.stdout) == bool(second)                # without the installed package the lake, console and browser parts cannot run: it says so and stops
    assert [x[1] for x in ran] == ["-Dmaven.test.failure.ignore=true", *["-"] * (len(parts) - 1)]      # the goldens and the integration tests never run with it
    assert (top / "logs/proof-legs/app1-known-red.tsv").read_text().count("\n") == (0 if second else 1)
    if not second:                                                       # the UI side's tests see the application's installed modules, the rest what the drill set
        homes = dict(x.split(" ", 1) for x in (top / "ran.homes").read_text().splitlines())
        assert homes["console,browser"] == str(top / "app1/ui/app/modules") and homes["pack,install"] == env["DRISHTI_MODULES_HOME"] != homes["console,browser"]


def test_a_load_that_stays_up_after_the_ui_install_never_starts_the_console_side(app, tmp_path_factory):
    top = tmp_path_factory.mktemp("busy")
    env = leg_world(app, top)
    (app / "tools/drill.py").write_text(STUB + "if parts == 'install' and os.environ['DRISHTI_APP_HOME'].endswith('ui/app'):\n    open(os.environ['DRILL_LOADAVG'], 'w').write('9999.0 1 1 1/1 1\\n')\n")
    r = subprocess.run(["bash", str(ROOT / "drill/legs/app1.sh")], env={**env, "DRILL_APP1_LOAD_WAITS": "1"}, capture_output=True, text=True, timeout=120)
    ran = (top / "ran").read_text()
    assert r.returncode == 1 and "console,browser" not in ran and "the console side NOT started" in r.stdout, r.stdout + r.stderr
