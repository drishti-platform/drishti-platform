# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The commit-time guards (guards/) and quick.py, each against a small fixture set written under tmp_path: one that passes and one that fails
(a failing fixture per guard is the plan's rule: a guard that cannot fail proves nothing). Pure Python: no Maven, no server, no network."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "guards"))
sys.path.insert(0, str(ROOT))
import guard_lib as gl  # noqa: E402
import pack_sha  # noqa: E402
import pins  # noqa: E402
import quick  # noqa: E402
import sutra_levels  # noqa: E402
import names_not_used  # noqa: E402
import vendor_refs  # noqa: E402


def write(base: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return base


def frag(level: str, name: str = "table", version: int = 1) -> str:
    return f"rachana: {level}\nfragment: {name}\nversion: {version}\npanels: []\n"


def sutra(level: str, use: str = "core/table@1") -> str:
    return f"rachana: {level}\nsutra: demo\nversion: 1\npanels:\n  - {{ use: {use} }}\n"


# ------------------------------------------------------------------------------------------------------------ the mini YAML
def test_the_mini_reader_agrees_with_pyyaml_on_the_tables_of_this_repository():
    yaml = pytest.importorskip("yaml")
    for f in (ROOT / "pins.yaml",):
        assert gl.load_table(f) == yaml.safe_load(f.read_text(encoding="utf-8")), f.name


def test_the_mini_reader_reads_lists_of_maps_flow_lists_and_quotes():
    got = gl.parse_mini_yaml('repo: x\nlist:\n  - name: a\n    run: "python3 -m x \\"q\\" \\\\S+"  # c\n    paths: [a/**, "b c"]\n  - name: b\n    run: y\nempty: []\n')
    assert got == {"repo": "x", "list": [{"name": "a", "run": 'python3 -m x "q" \\S+', "paths": ["a/**", "b c"]}, {"name": "b", "run": "y"}], "empty": []}


# ------------------------------------------------------------------------------------------------------------ sutra-levels
LIB = "drishti-rachana/libraries/core/fragments/table.v1.fragment.yaml"


def levels(tmp_path, files):
    write(tmp_path, files)
    return sutra_levels.check(gl.RepoSet(tmp_path))


def test_sutra_levels_passes_when_the_sutra_is_at_or_above_its_fragments(tmp_path):
    findings, _ = levels(tmp_path, {LIB: frag("1.6"), "drishti-banking/s/a.sutra.yaml": sutra("1.7"), "drishti-banking/s/b.sutra.yaml": sutra("1.6")})
    assert findings == []


def test_sutra_levels_fails_for_a_fragment_written_for_a_higher_level(tmp_path):
    findings, _ = levels(tmp_path, {LIB: frag("1.7"), "drishti-banking/s/a.sutra.yaml": sutra("1.6")})
    assert [(f.repo, f.path) for f in findings] == [("drishti-banking", "s/a.sutra.yaml")]
    assert "RCH-2008" in findings[0].message and "1.7" in findings[0].message


def test_sutra_levels_fails_below_1_4_when_the_levels_differ(tmp_path):
    findings, _ = levels(tmp_path, {LIB: frag("1.2"), "drishti-banking/s/a.sutra.yaml": sutra("1.3")})
    assert len(findings) == 1 and "below 1.4" in findings[0].message


def test_sutra_levels_reads_a_fragment_that_uses_a_fragment_and_a_bare_ui_kit_name(tmp_path):
    findings, _ = levels(tmp_path, {"drishti/config/ui-kit/fragments/key.v1.fragment.yaml": frag("1.5", "key"),
                                    "drishti/config/ui-kit/fragments/card.v1.fragment.yaml": "rachana: 1.3\nfragment: card\nversion: 1\npanels:\n  - { use: key@1 }\n"})
    assert [f.path for f in findings] == ["config/ui-kit/fragments/card.v1.fragment.yaml"]


def test_sutra_levels_does_not_read_frozen_copies_and_notes_an_unknown_fragment(tmp_path):
    findings, notes = levels(tmp_path, {LIB: frag("1.7"), "drishti-rachana/compat/old/a.sutra.yaml": sutra("1.2"), "drishti-banking/a.sutra.yaml": sutra("1.7", "nowhere/x@1")})
    assert findings == [] and any("nowhere/x@1" in n for n in notes)


def test_sutra_levels_reads_a_git_ref_without_a_checkout(tmp_path):
    repo = write(tmp_path / "drishti-banking", {"s/a.sutra.yaml": sutra("1.6")})
    lib = write(tmp_path / "drishti-rachana", {"libraries/core/fragments/table.v1.fragment.yaml": frag("1.7")})
    for r in (repo, lib):
        for cmd in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], ["branch", "-M", "main"]):
            subprocess.run(["git", "-C", str(r), *cmd], check=True, capture_output=True)
    rs = gl.RepoSet(tmp_path, ref="main")
    try:
        findings, _ = sutra_levels.check(rs)
    finally:
        rs.close()
    assert len(findings) == 1 and findings[0].repo == "drishti-banking"


# ------------------------------------------------------------------------------------------------------------ pins
def table(*sites, extra=""):
    body = "".join(f"      - repo: {r}\n        kind: {k}\n" + "".join(f"        {a}: {b}\n" for a, b in kw.items()) for r, k, kw in sites)
    return gl.parse_mini_yaml("products:\n  lake:\n    platform_key: lake\n    sites:\n" + body + extra)


POM = "<project><properties><drishti.lake.version>{v}</drishti.lake.version></properties></project>"
SITES = [("drishti", "pom", {"file": "pom.xml", "key": "drishti.lake.version"}), ("drishti", "keyvalue", {"file": "lib/lake-wheel.pin", "key": "version"})]


def test_pins_pass_when_every_site_agrees(tmp_path):
    write(tmp_path, {"drishti/pom.xml": POM.format(v="0.9.6"), "drishti/lib/lake-wheel.pin": "# c\nversion=0.9.6\n"})
    assert pins.check(table(*SITES), gl.RepoSet(tmp_path))[0] == []


def test_pins_fail_when_a_site_is_stale(tmp_path):
    write(tmp_path, {"drishti/pom.xml": POM.format(v="0.9.6"), "drishti/lib/lake-wheel.pin": "version=0.9.5\n"})
    findings, _ = pins.check(table(*SITES), gl.RepoSet(tmp_path))
    assert len(findings) == 1 and "0.9.5" in findings[0].message and findings[0].path == "lib/lake-wheel.pin"


def test_pins_fail_for_a_commit_id_and_a_dev_label_at_a_release_and_for_a_missing_site(tmp_path):
    write(tmp_path, {"drishti/pom.xml": POM.format(v="3f9a2c1b"), "drishti/lib/lake-wheel.pin": "version=3f9a2c1b\n"})
    assert any("commit id" in f.message for f in pins.check(table(*SITES), gl.RepoSet(tmp_path))[0])
    write(tmp_path, {"drishti/pom.xml": POM.format(v="0.9.6-dev"), "drishti/lib/lake-wheel.pin": "version=0.9.6-dev\n"})
    assert pins.check(table(*SITES), gl.RepoSet(tmp_path))[0] == []
    assert any("development label" in f.message for f in pins.check(table(*SITES), gl.RepoSet(tmp_path), release="x")[0])
    (tmp_path / "drishti/lib/lake-wheel.pin").write_text("nothing\n")
    assert any("pin site unreadable" in f.message for f in pins.check(table(*SITES), gl.RepoSet(tmp_path))[0])


def test_pins_hold_a_release_to_the_row_of_platform_yaml_and_read_a_v_prefix(tmp_path):
    write(tmp_path, {"drishti/pom.xml": POM.format(v="0.9.6"), "drishti/lib/lake-wheel.pin": "version=0.9.6\n"})
    assert pins.check(table(*SITES), gl.RepoSet(tmp_path), "i11", {"lake": "v0.9.6"})[0] == []
    f, _ = pins.check(table(*SITES), gl.RepoSet(tmp_path), "i11", {"lake": "v0.9.5"})
    assert len(f) == 1 and f[0].repo == "drishti-platform"
    assert len(pins.check(table(*SITES), gl.RepoSet(tmp_path), "i11", {})[0]) == 1


def test_pins_read_the_frameworks_tag_as_its_revision(tmp_path):
    write(tmp_path, {"drishti/.mvn/maven.config": "-Drevision=2.9.11.i12\n"})
    t = table(("drishti", "regex", {"file": ".mvn/maven.config", "pattern": "-Drevision=(\\S+)"}))
    for tag, wrong in (("v2.9.11.i_12", 0), ("v2.9.11.i_12.1", 0), ("v2.9.11.i_11", 1), ("v2.9.11.i_121", 1)):
        assert len(pins.check(t, gl.RepoSet(tmp_path), "i12", {"lake": tag})[0]) == wrong, tag

def test_pins_dirname_and_json_and_pom_version_sites(tmp_path):
    write(tmp_path, {"drishti/vendor/drishti-elements/4.0.0/drishti-elements.json": '{"version": "4.0.1"}', "drishti-lake/java/pom.xml":
                     '<project xmlns="http://maven.apache.org/POM/4.0.0"><version>0.9.6</version></project>'})
    t = table(("drishti-lake", "pom-version", {"file": "java/pom.xml"}), ("drishti", "dirname", {"root": "vendor/drishti-elements/*"}),
              ("drishti", "json", {"file": "vendor/drishti-elements/*/drishti-elements.json", "key": "version"}))
    f, _ = pins.check(t, gl.RepoSet(tmp_path))
    assert [x.path for x in f] == ["vendor/drishti-elements/4.0.0", "vendor/drishti-elements/4.0.0/drishti-elements.json"]


# ------------------------------------------------------------------------------------------------------------ vendor-refs
PACK = "drishti/vendor/drishti-elements/4.0.0/"


def test_vendor_refs_pass_when_every_named_file_exists(tmp_path):
    write(tmp_path, {PACK + "css/a.css": "x", PACK + "elements/e/e.js": "x", "drishti/drishti-console/web/static/elements/own/own.js": "x",
                     "drishti/drishti-console/web/templates/p.html":
                         '<link href="/static/vendor/drishti-elements/4.0.0/css/a.css"><script src="{{ ELEMENTS_DIR }}/elements/e/e.js"></script>'
                         '<script src="{{ ELEMENTS_DIR }}/elements/own/own.js"></script>'})
    assert vendor_refs.check(gl.RepoSet(tmp_path)) == []


def test_vendor_refs_fail_for_a_removed_file_an_old_version_and_a_missing_template_file(tmp_path):
    write(tmp_path, {PACK + "css/a.css": "x", "drishti/drishti-console/web/templates/p.html":
                     '<link href="/static/vendor/drishti-elements/4.0.0/css/gone.css"><link href="/static/vendor/drishti-elements/3.5.0/css/a.css">'
                     '<script src="{{ ELEMENTS_DIR }}/elements/drishti-chart/geohelper.js"></script>'})
    msgs = [f.message for f in vendor_refs.check(gl.RepoSet(tmp_path))]
    assert len(msgs) == 3 and any("gone.css" in m for m in msgs) and any("3.5.0" in m for m in msgs) and any("geohelper.js" in m for m in msgs)


def test_vendor_refs_skip_changelogs_and_a_repository_with_no_vendored_pack(tmp_path):
    write(tmp_path, {PACK + "css/a.css": "x", "drishti/CHANGELOG.md": "drishti-elements/3.5.0/css/a.css", "drishti-banking/x.md": "drishti-elements/9.9.9/css/a.css"})
    assert vendor_refs.check(gl.RepoSet(tmp_path)) == []


# ------------------------------------------------------------------------------------------------------------ pack-sha
PACKS = ("packs:\n  elements:\n    manifest: drishti-elements.json\n    reference: drishti\n    sites:\n      - repo: drishti\n        root: vendor/drishti-elements/*\n"
         "        tree_sha256: \"{sha}\"\n      - repo: drishti-rupaka\n        root: standalone/vendor/drishti-elements/*\n")
MAN = '{"version": "4.0.0"}'


def copies(tmp_path, other="a"):
    write(tmp_path, {"drishti/vendor/drishti-elements/4.0.0/drishti-elements.json": MAN, "drishti/vendor/drishti-elements/4.0.0/css/a.css": "a",
                     "drishti-rupaka/standalone/vendor/drishti-elements/4.0.0/drishti-elements.json": MAN,
                     "drishti-rupaka/standalone/vendor/drishti-elements/4.0.0/css/a.css": other, "drishti-rupaka/standalone/vendor/drishti-elements/4.0.0/extra.js": "e"})
    return gl.RepoSet(tmp_path)


def test_pack_sha_passes_for_identical_shared_files_and_a_recorded_hash(tmp_path):
    rs = copies(tmp_path)
    sha = gl.tree_hash(rs.get("drishti"), "vendor/drishti-elements/4.0.0")[0]
    assert pack_sha.check(gl.parse_mini_yaml(PACKS.format(sha=sha)), rs)[0] == []


def test_pack_sha_fails_for_an_edited_copy_a_wrong_recorded_hash_and_a_manifest_that_disagrees(tmp_path):
    rs = copies(tmp_path, other="EDITED")
    f, _ = pack_sha.check(gl.parse_mini_yaml(PACKS.format(sha="0" * 64)), rs)
    assert sorted(x.message.split(":")[1].split()[0] for x in f) == ["1", "tree"] and {x.repo for x in f} == {"drishti", "drishti-rupaka"}
    (tmp_path / "drishti/vendor/drishti-elements/4.0.0/drishti-elements.json").write_text('{"version": "3.9.0"}')
    f, _ = pack_sha.check(gl.parse_mini_yaml(PACKS.format(sha="")), gl.RepoSet(tmp_path))
    assert any("manifest says 3.9.0" in x.message for x in f)


def test_pack_sha_compares_the_commits_the_copies_name(tmp_path):
    rs = copies(tmp_path)
    write(tmp_path, {"drishti/NOTE.md": "cut from commit f5080ae", "drishti-rupaka/NOTE.md": "cut from commit 208da8f"})
    t = PACKS.replace('"{sha}"\n', '"{sha}"\n        commit_file: NOTE.md\n        commit_pattern: "commit ([0-9a-f]{{7,40}})"\n', 1).replace(
        "root: standalone/vendor/drishti-elements/*\n", "root: standalone/vendor/drishti-elements/*\n        commit_file: NOTE.md\n        commit_pattern: \"commit ([0-9a-f]{{7,40}})\"\n").format(sha="")
    f, _ = pack_sha.check(gl.parse_mini_yaml(t), rs)
    assert len(f) == 1 and "208da8f" in f[0].message


# ------------------------------------------------------------------------------------------------------------ the scripts and quick.py
def run(*args, cwd=None, env=None):
    import os
    # a batch's jar must not make a test see "a jar exists"; the owner's settings folder is never read (a run in a unit that hides it has none): an empty stand-in
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=cwd, env={**{k: v for k, v in os.environ.items() if k != "DRISHTI_BATCH_JAR"}, "DRISHTI_METRICS": "/dev/null",
                                                                                                    "DRISHTI_OWNER_ENVS": str(ROOT / "tests" / "no-owner-envs"), **(env or {})})


def test_each_guard_script_exits_1_with_a_finding_and_0_without(tmp_path):
    write(tmp_path, {LIB: frag("1.7"), "drishti-banking/a.sutra.yaml": sutra("1.6")})
    r = run(ROOT / "guards" / "sutra_levels.py", "--parent", tmp_path)
    assert r.returncode == 1 and "RCH-2008" in r.stdout
    write(tmp_path, {"drishti-banking/a.sutra.yaml": sutra("1.7")})
    assert run(ROOT / "guards" / "sutra_levels.py", "--parent", tmp_path).returncode == 0
    assert json.loads(run(ROOT / "guards" / "pack_sha.py", "--parent", tmp_path / "none", "--json").stdout)["findings"] == []


def git_repo(path: Path, files: dict[str, str]) -> Path:
    write(path, files)
    for cmd in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(path), *cmd], check=True, capture_output=True)
    return path


GATES = ('repo: demo\ngenerators:\n  - name: ok\n    run: python3 -c "pass"\n  - name: needs-jar\n    run: python3 -c "raise SystemExit(9)"\n    needs: jar\n'
         'commit:\n  - name: only-for-java\n    run: python3 -c "raise SystemExit(7)"\n    paths: ["**/*.java"]\n')
HDR = "# Copyright (c) 2026 Ashutosh Sinha\n"


def test_quick_commit_runs_a_generator_skips_one_that_needs_the_jar_and_passes(tmp_path):
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": GATES, "a.txt": "x"})
    r = run(ROOT / "quick.py", "commit", "--repo", repo, "--parent", tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "skipped generator needs-jar" in r.stdout and "ok      generator ok" in r.stdout and "only-for-java" not in r.stdout


def test_quick_commit_fails_on_a_failing_generator_a_header_a_syntax_error_and_a_path_matched_entry(tmp_path):
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": GATES.replace('"pass"', '"raise SystemExit(1)"', 1), "a.txt": "x"})
    write(repo, {"new.py": "def (:\n", "x/B.java": "class B {}", "t/test_ok.py": HDR + "def test_a():\n    pass\n"})
    r = run(ROOT / "quick.py", "commit", "--repo", repo, "--parent", tmp_path)
    assert r.returncode == 1
    out = r.stdout
    assert "FAILED  generator ok" in out and "FAILED  licence header" in out and "FAILED  python parse" in out and "FAILED  commit only-for-java" in out
    assert "new.py" in out and "B.java" in out


def test_quick_commit_counts_a_guard_finding_against_this_repository_only(tmp_path):
    git_repo(tmp_path / "demo", {"tools/gates.yaml": "repo: demo\ncommit:\n  - name: guard-sutra-levels\n    run: guard sutra-levels\n"})
    write(tmp_path, {LIB: frag("1.7"), "drishti-banking/a.sutra.yaml": sutra("1.6")})
    r = run(ROOT / "quick.py", "commit", "--repo", tmp_path / "demo", "--parent", tmp_path)
    assert r.returncode == 0 and "1 in other repositories" in r.stdout
    assert run(ROOT / "quick.py", "commit", "--repo", tmp_path / "demo", "--parent", tmp_path, "--all-guards").returncode == 1


def test_quick_doctor_refuses_the_owners_envs_and_tmp_and_passes_a_lane_environment(tmp_path):
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": "repo: demo\n"})
    py = Path(sys.executable)
    bad = run(ROOT / "quick.py", "doctor", "--repo", repo, env={"TMPDIR": "/tmp", "DRISHTI_ENVS": str(Path.home() / "drishti-envs"), "DRISHTI_PYTHON": str(py)})
    assert bad.returncode == 1 and "REFUSED: TMPDIR=/tmp" in bad.stdout and "owner's ~/drishti-envs" in bad.stdout
    good = run(ROOT / "quick.py", "doctor", "--repo", repo, env={"TMPDIR": str(Path.home()), "DRISHTI_ENVS": str(tmp_path / "envs"), "DRISHTI_PYTHON": str(py)})
    assert good.returncode == 0, good.stdout
    batch = tmp_path / "B01"
    batch.mkdir()
    (batch / "BATCH.json").write_text(json.dumps({"repositories": {"demo": "abc1234"}}))
    refused = run(ROOT / "quick.py", "doctor", "--repo", repo, env={"TMPDIR": str(Path.home()), "DRISHTI_ENVS": str(tmp_path / "envs"), "DRISHTI_PYTHON": str(py), "BATCH": str(batch)})
    assert refused.returncode == 1 and "env.sh does not exist" in refused.stdout


def test_quick_list_prints_a_tier(tmp_path):
    repo = git_repo(tmp_path / "demo", {"tools/gates.yaml": GATES})
    r = run(ROOT / "quick.py", "list", "generators", "--repo", repo)
    assert r.returncode == 0 and r.stdout.splitlines()[0].startswith("ok\t")


def test_every_gates_yaml_of_the_checkout_parses_when_present():
    for f in ROOT.parent.glob("*/tools/gates.yaml"):
        g = gl.load_table(f)
        assert g["repo"] and all(isinstance(e, dict) and e["name"] and e["run"] for t in quick.TIERS for e in (g.get(t) or [])), f


def test_names_not_used_finds_a_dated_owner_note_in_a_document_and_spares_history_and_token_owners():
    when = "2026-01-31"
    files = {"docs/a.md": f"The rule (owner, {when}).\nAccepted {when} (owner)\nThe product owner chose it.\n".encode(),
             "docs/b.md": b"A token has an owner and a name (owner, name, scopes).\n",
             "CHANGELOG.md": f"- SIMM removed (owner decision {when}).\n".encode(),
             "docs/products/x/ROADMAP.md": b"owner decision\n",
             "src/A.java": b"// owner decision\n"}
    assert [p for p, _ in names_not_used.owner_notes(files)] == ["docs/a.md:1", "docs/a.md:2", "docs/a.md:3"]


def test_names_not_used_adds_the_index_list_to_a_repository_list_that_asks_for_it(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "names-not-used.txt").write_text("include: default\nZebraTool\n", encoding="utf-8")
    (tmp_path / "a.md").write_text("ZebraTool\n" + "Tab" + "leau\n", encoding="utf-8")
    found = names_not_used.check_tree("x", gl.FsTree(tmp_path, "x"))
    assert sorted(f.message.split(":")[0] for f in found) == ["'" + "Tab" + "leau'", "'ZebraTool'"]


def test_names_not_used_finds_a_planted_name_and_spares_vendor_released_history_and_lookalikes(tmp_path):
    """The repository's own list wins; a repository without one is read against the index's list."""
    write(tmp_path, {"drishti-a/config/names-not-used.txt": "Ab Cd\nallow: old/\n", "drishti-a/x.md": "the ab-cd grid", "drishti-a/y.js": "window.abCd;",
                     "drishti-a/vendor/z.js": "Ab Cd", "drishti-a/old/w.md": "Ab Cd", "drishti-a/k.md": "grab cdrom abcde",
                     "drishti-a/CHANGELOG.md": "## Unreleased\n\n- fine\n\n## 1.0.0 (2026-01-01)\n\n- Ab Cd\n", "drishti-a/abcd-dir/v.txt": "x"})
    repos = gl.RepoSet(None, {"drishti-a": str(tmp_path / "drishti-a")})
    try:
        findings, _ = names_not_used.check(repos)
    finally:
        repos.close()
    assert sorted(f.path.split(":")[0] for f in findings) == ["abcd-dir/v.txt", "x.md", "y.js"], [f.line() for f in findings]


def test_names_not_used_passes_on_this_index():
    tree = gl.FsTree(ROOT, "drishti-platform")
    assert names_not_used.check_tree("drishti-platform", tree) == []
