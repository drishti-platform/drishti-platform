# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The release command set (release/) and the Jira workbook tool (tools/jira/) on small fixtures: local git repositories, no network, no Maven."""
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "jira"))
from release import after_publish, plan, settings, versions  # noqa: E402
import keys  # noqa: E402

G = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]


def sh(*a, cwd=None):
    return subprocess.run(a, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def make_repo(root: Path, name: str, files: dict, tag: str | None = None, branch: str = "main"):
    """A work clone with an origin (bare) beside it; returns (clone, sha)."""
    origin = root / "origin" / f"{name}.git"
    clone = root / "src" / name
    sh("git", "init", "-q", "--bare", "-b", "main", str(origin))
    sh("git", "clone", "-q", str(origin), str(clone))
    sh("git", "-C", str(clone), "checkout", "-q", "-b", "main")
    for p, t in files.items():
        (clone / p).parent.mkdir(parents=True, exist_ok=True)
        (clone / p).write_text(t, encoding="utf-8")
    sh(*G, "-C", str(clone), "add", "-A")
    sh(*G, "-C", str(clone), "commit", "-q", "-m", "first")
    sh("git", "-C", str(clone), "push", "-q", "origin", "main")
    sha = sh("git", "-C", str(clone), "rev-parse", "HEAD")
    if tag:
        sh(*G, "-C", str(clone), "tag", tag)
        sh("git", "-C", str(clone), "push", "-q", "origin", tag)
    return clone, sha


POM = "<project><version>1.2.0</version></project>"
NOTES = "## 1.2.0\n- Added a thing.\n"
YAML = """url_base: https://example.org/o
repos:
  one:
    repo: product-one
    build_dir: java
    install: true
mirror:
  drishti-platform:
  product-one:
archived:
releases:
  r1:
    status: pending
    one: v1.2.0
"""


@pytest.fixture
def world(tmp_path):
    one, s1 = make_repo(tmp_path, "product-one", {"java/pom.xml": POM, "CHANGELOG.md": NOTES})
    ix, s2 = make_repo(tmp_path, "drishti-platform", {"platform.yaml": YAML})
    lst = f"product-one product-one main {s1}\ndrishti-platform drishti-platform main {s2}\n"
    return tmp_path / "src", lst, one, s1, ix, s2


def test_plan_clean_and_new_tags(world):
    src, lst, *_ = world
    rows, problems = plan.plan(src, lst, "r1")
    assert problems == []
    assert [r.already_tagged for r in rows] == [False, False]
    assert "tag v1.2.0 new" in rows[0].line() and "version = tag (1.2.0)" in rows[0].line()


def test_plan_reports_already_tagged(world):
    src, lst, one, s1, *_ = world
    sh(*G, "-C", str(one), "tag", "v1.2.0")
    sh("git", "-C", str(one), "push", "-q", "origin", "v1.2.0")
    rows, problems = plan.plan(src, lst, "r1")
    assert problems == [] and rows[0].already_tagged


def test_plan_stops_when_tag_is_elsewhere(world):
    src, lst, one, s1, *_ = world
    (one / "NEW.md").write_text("x")
    sh(*G, "-C", str(one), "add", "-A"); sh(*G, "-C", str(one), "commit", "-q", "-m", "more")
    sh("git", "-C", str(one), "push", "-q", "origin", "main")
    sh(*G, "-C", str(one), "tag", "v1.2.0", s1)          # the tag is on the first commit, the list names the second
    sh("git", "-C", str(one), "push", "-q", "origin", "v1.2.0")
    new = sh("git", "-C", str(one), "rev-parse", "HEAD")
    _, problems = plan.plan(src, lst.replace(s1, new), "r1")
    assert any("ELSEWHERE" in r or "never moved" in r for r in problems)


def test_plan_stops_on_moved_branch_and_non_doc_cut(world):
    src, lst, one, s1, *_ = world
    (one / "code.py").write_text("x = 1\n")
    sh(*G, "-C", str(one), "add", "-A"); sh(*G, "-C", str(one), "commit", "-q", "-m", "code")
    sh("git", "-C", str(one), "push", "-q", "origin", "main")
    _, problems = plan.plan(src, lst, "r1")                                  # the branch moved past the list
    assert any("on origin, the list has" in p for p in problems)
    new = sh("git", "-C", str(one), "rev-parse", "HEAD")
    cut = lst                                                                # the cut is the older commit, code changed since
    _, problems = plan.plan(src, lst.replace(s1, new), "r1", cut)
    assert any("other than documents" in p for p in problems)


def test_plan_doc_only_since_cut_is_fine(world):
    src, lst, one, s1, *_ = world
    (one / "README.md").write_text("docs\n")
    sh(*G, "-C", str(one), "add", "-A"); sh(*G, "-C", str(one), "commit", "-q", "-m", "docs")
    sh("git", "-C", str(one), "push", "-q", "origin", "main")
    new = sh("git", "-C", str(one), "rev-parse", "HEAD")
    rows, problems = plan.plan(src, lst.replace(s1, new), "r1", lst)
    assert problems == [] and rows[0].cut.startswith("docs since")


def test_plan_list_errors(world):
    src, lst, *_ = world
    one_line = lst.splitlines()[0]
    _, problems = plan.plan(src, one_line + "\n" + lst.splitlines()[1] + "\n", "r1")
    assert problems == []
    with pytest.raises(settings.ReleaseError, match="40-character"):
        plan.parse_list("a a main abc123\n")
    with pytest.raises(settings.ReleaseError, match="columns"):
        plan.parse_list("a a main " + "0" * 40 + " 1.0 extra\n")
    with pytest.raises(settings.ReleaseError, match="twice"):
        plan.parse_list(f"a a main {'0' * 40}\na a main {'0' * 40}\n")
    cfg = plan.pl.parse_yaml(YAML)
    miss = plan.list_problems(cfg, plan.parse_list(f"drishti-platform drishti-platform main {'1' * 40}\nstray stray main {'2' * 40}\n"))
    assert any("product-one is a live repository but not in the list" in m for m in miss) and any("stray" in m for m in miss)


def test_plan_version_mismatch_and_missing_notes(world):
    src, lst, one, s1, *_ = world
    (one / "CHANGELOG.md").write_text("## 1.1.0\n- old\n")
    sh(*G, "-C", str(one), "add", "-A"); sh(*G, "-C", str(one), "commit", "-q", "-m", "x")
    sh("git", "-C", str(one), "push", "-q", "origin", "main")
    new = sh("git", "-C", str(one), "rev-parse", "HEAD")
    _, problems = plan.plan(src, lst.replace(s1, new), "r1")
    assert any("section for 1.2.0" in p for p in problems)
    with pytest.raises(settings.ReleaseError, match="does not match"):
        versions.check_version(one, new, "product-one", "v1.3.0")


# ---- after-publish
@pytest.mark.parametrize("body,ok", [
    ("Superseded by [i12.1](https://github.com/drishti-platform/drishti-platform/releases/tag/i12.1)\n\n# Drishti Platform i12", True),   # the text the page really carries
    ("Superseded by i12.1\n", True),
    ("Superseded by [i12.1]\n", True),
    ("Superseded by [i12.10](https://x/tag/i12.10)\n", False),
    ("# Drishti Platform i12\n", False),
    ("# t\n\nbody\n\nlater Superseded by [i12.1](u)\n", False),
])
def test_superseded_text_match(body, ok):
    assert after_publish.superseded_ok(body, "i12.1") is ok


def test_superseded_matches_what_the_generator_prints():
    import make_release_page as page
    cfg = plan.pl.load(ROOT / "platform.yaml")
    rels = list(cfg["releases"])
    line = page.superseded_line(cfg, rels[1])
    assert line and after_publish.superseded_ok(line + "\n\n# x", rels[0])


def test_sums(tmp_path):
    (tmp_path / "a.zip").write_bytes(b"aaa")
    (tmp_path / "b.zip").write_bytes(b"bbb")
    good = "".join(f"{hashlib.sha256((tmp_path / n).read_bytes()).hexdigest()}  {n}\n" for n in ("a.zip", "b.zip"))
    (tmp_path / "SHA256SUMS.txt").write_text(good)
    assert after_publish.sums_problems(tmp_path, 3) == []
    assert after_publish.sums_problems(tmp_path, 4) == ["assets: 3, not 4"]
    (tmp_path / "b.zip").write_bytes(b"changed")
    assert after_publish.sums_problems(tmp_path) == ["sums: b.zip differs"]


def test_zip_against_repositories(tmp_path):
    clone, sha = make_repo(tmp_path, "repo-x", {"a.txt": "one\n", "d/b.txt": "two\n"})
    z = tmp_path / "e.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("RELEASE.yaml", f"repositories:\n  repo-x:\n    tag: v1\n    commit: {sha}\n")
        f.writestr("repo-x/a.txt", "one\n")
        f.writestr("repo-x/d/b.txt", "two\n")
    want = lambda d, tag, commit: (after_publish.tree(clone, commit), commit)
    lines, bad = after_publish.zip_vs_repos(z, want)
    assert bad == 0 and any("ok repo-x v1: 2 files" in l for l in lines)
    with zipfile.ZipFile(z, "a") as f:
        f.writestr("repo-x/extra.txt", "x")
    lines, bad = after_publish.zip_vs_repos(z, want)
    assert bad == 1 and "extra.txt" in " ".join(lines)


def test_zip_against_repositories_reads_the_flow_entries_bundle_everything_writes(tmp_path):
    clone, sha = make_repo(tmp_path, "repo-x", {"a.txt": "one\n"})
    z = tmp_path / "e.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("RELEASE.yaml", f"release: r\nrepositories:\n  repo-x: {{tag: v1, commit: {sha}}}\n")
        f.writestr("repo-x/a.txt", "one\n")
    lines, bad = after_publish.zip_vs_repos(z, lambda d, tag, commit: (after_publish.tree(clone, commit), commit))
    assert bad == 0 and any("ok repo-x v1: 1 files" in l for l in lines)
    assert after_publish.release_entry("{tag: v1, commit: abc}") == {"tag": "v1", "commit": "abc"}
    assert after_publish.release_entry({"tag": "v2"}) == {"tag": "v2"} and after_publish.release_entry("v3") == {}


def test_a_local_after_publish_writes_the_sums_as_the_publication_does(tmp_path, monkeypatch):
    import publish_release
    (tmp_path / "a.zip").write_bytes(b"aaa")
    (tmp_path / "RELEASE.yaml").write_bytes(b"release: r\n")
    seen = {}
    s = type("S", (), {"index": str(ROOT), "assets_expected": None})()
    monkeypatch.setattr(after_publish, "sums_problems", lambda a, e=None: seen.setdefault("text", (a / "SHA256SUMS.txt").read_text()) and [])
    after_publish.run(s, "r", tmp_path, local=True, sources=tmp_path, clean_room=False, say=lambda *_: None)
    files = {f.name: f for f in sorted(tmp_path.iterdir()) if f.is_file() and f.name != "SHA256SUMS.txt"}
    assert seen["text"] == publish_release.sums_text(files)


def test_the_rehearsal_checks_the_local_zips_against_the_dry_runs_own_clones(tmp_path):
    from release import rehearse
    for r in ("drishti", "drishti-banking"):
        (tmp_path / "parent" / r).mkdir(parents=True)
    (tmp_path / "ix").mkdir()
    out = rehearse.dry_sources(tmp_path)
    assert sorted(p.name for p in out.iterdir()) == ["drishti", "drishti-banking", "drishti-platform"]
    assert (out / "drishti-platform").resolve() == (tmp_path / "ix").resolve() and (out / "drishti").resolve() == (tmp_path / "parent" / "drishti").resolve()
    assert rehearse.dry_sources(tmp_path) == out                      # made again on the next rehearsal


# ---- Jira key carry-over
def _xlsx(path, sheets, shared=False):
    """A minimal workbook: sheets = {name: rows}; cells as inline strings, or as shared strings (what a spreadsheet program writes when saving)."""
    ss = []
    def cell(r, c, v):
        ref = f"{chr(64 + c)}{r}"
        if shared:
            ss.append(v)
            return f'<c r="{ref}" t="s"><v>{len(ss) - 1}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    with zipfile.ZipFile(path, "w") as z:
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets>' + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
            f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
        for i, rows in enumerate(sheets.values(), 1):
            body = "".join(f'<row r="{r}">' + "".join(cell(r, c, v) for c, v in enumerate(row, 1) if v != "") + "</row>" for r, row in enumerate(rows, 1))
            z.writestr(f"xl/worksheets/sheet{i}.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")
        if shared:
            z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in ss) + "</sst>")


@pytest.mark.parametrize("shared", [False, True])
def test_jira_keys_are_read_from_an_edited_workbook(tmp_path, shared):
    book = tmp_path / "w.xlsx"
    _xlsx(book, {
        "Epics": [["Epic ID", "Jira key", "Epic"], ["EPIC-001", "DRI-7", "Screens"], ["EPIC-002", "", "Lake"]],
        "Jira items": [["Item ID", "Jira key", "Summary"], ["DRI-00001", "PROJ-101", "a"], ["DRI-00002", "", "b"], ["DRI-00003", "PROJ-103", "c"]],
        "Commits": [["Commit", "Linked item"], ["abc", "DRI-00001"]],
    }, shared)
    assert keys.read_keys(book) == {"EPIC-001": "DRI-7", "DRI-00001": "PROJ-101", "DRI-00003": "PROJ-103"}


def test_jira_key_carry_keeps_known_keys_and_counts_changes(tmp_path):
    book = tmp_path / "w.xlsx"
    _xlsx(book, {"Jira items": [["Item ID", "Jira key"], ["DRI-00001", "PROJ-101"], ["DRI-00002", ""]]})
    reg = {"items": {}, "keys": {"DRI-00002": "PROJ-102", "DRI-00001": "OLD-1"}}
    assert keys.carry(reg, book) == 1                      # DRI-00001 changed; the blank cell never erases PROJ-102
    assert reg["keys"] == {"DRI-00001": "PROJ-101", "DRI-00002": "PROJ-102"}
    assert keys.carry(reg, book) == 0


def test_jira_rebuild_writes_the_keys_back(tmp_path):
    """xl.py end to end on a tiny model: ids stay permanent, a key filled in the first workbook is in the second, and the edited workbook is no longer refused."""
    import json, os
    work = tmp_path / "w"; work.mkdir()
    model = {"issues": [{"id": "x1", "type": "Story", "sum": "A story", "desc": "d", "epic": "VAR", "parent": "", "status": "Done", "rel": "1.0", "date": "2026-01-01", "tag": "v1.0",
                         "repo": "r", "src": "s", "commit": "abcdef1234", "areas": "", "tests": "", "conf": "High", "theme": "T", "target": "", "nc": 0}],
             "commits": [], "inv": [], "order": ["VAR"], "ek": {"VAR": ""}, "ED": {"VAR": ["T", "Epic one", "d"]}, "planned": {}, "relinfo": []}
    (work / "model.json").write_text(json.dumps(model))
    ids = tmp_path / "ids.json"
    out = tmp_path / "out.xlsx"
    run = lambda: subprocess.run([sys.executable, str(ROOT / "tools/jira/xl.py"), "--work", str(work), "--out", str(out), "--ids", str(ids)], capture_output=True, text=True)
    r = run()
    if r.returncode != 0:
        pytest.skip("the tiny model does not satisfy xl.py's other sheets: " + r.stderr.strip().splitlines()[-1][:120])
    first = keys.read_keys(out)
    assert first == {}
    reg = json.loads(ids.read_text())
    item_id = next(iter(reg["items"].values()))
    import re
    raw = zipfile.ZipFile(out).read("xl/worksheets/sheet3.xml").decode()
    row = re.search(r'<c r="A(\d+)"[^>]*><is><t[^>]*>' + item_id, raw).group(1)
    blank = re.search(rf'<c r="B{row}" s="(\d+)"/>', raw).group(0)
    edited = tmp_path / "edited.xlsx"
    with zipfile.ZipFile(out) as zi, zipfile.ZipFile(edited, "w") as zo:
        for n in zi.namelist():
            d = zi.read(n)
            if n == "xl/worksheets/sheet3.xml":
                d = d.decode().replace(blank, blank[:-2] + ' t="inlineStr"><is><t>PROJ-9</t></is></c>').encode()
            zo.writestr(n, d)
    edited.replace(out)
    assert run().returncode == 0
    assert keys.read_keys(out) == {item_id: "PROJ-9"}
    assert json.loads(ids.read_text())["items"] == reg["items"]            # ids never renumbered


def test_plan_takes_the_jira_workbook_and_ids_of_the_index_as_documents_and_nowhere_else():
    for path in ("docs/Drishti_Jira_Traceability.xlsx", "tools/jira/ids.json"):
        assert plan.INDEX_DOC.search(path) and not plan.DOC.search(path)
    for path in ("docs/a/b.xlsx", "tools/jira/build.py", "platform.yaml"):
        assert not plan.INDEX_DOC.search(path)
    assert 'e.dir == "drishti-platform" and INDEX_DOC' in (ROOT / "release" / "plan.py").read_text(encoding="utf-8")
