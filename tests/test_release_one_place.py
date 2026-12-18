# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""One place per release: every live repository is pinned by the newest row, the everything zip and the release page are built from the
row, the publisher is a dry run that refuses destructive commands, the checker fails on a bad release. Offline (fake local repositories)."""
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bundle_everything  # noqa: E402
import check_release  # noqa: E402
import make_release_page as page  # noqa: E402
import platform_lib as pl  # noqa: E402
import publish_release  # noqa: E402

YAML = """
url_base: https://github.com/drishti-platform
repos:
  core:
    repo: r-core
    title: Core
    what: "the core"
    build_dir: "-"
    install: false
  old:
    repo: r-old
    build_dir: "-"
    install: false
    since: r1
    until: r1
extras:
  app:
    repo: r-app
    kind: application
    app: demo.app
    title: Demo App
    what: "an app"
  pub:
    repo: r-pub
    kind: publication
    title: Pubs
    what: "decks"
mirror:
  idx: the index
  r-core: the core
  r-old: retired
  r-app: the app
  r-pub: decks
releases:
  r2:
    status: released
    date: 2026-01-02
    note: "second"
    core: v2.0.0
    app: v1.0.0
    pub: r2
  r1:
    status: released
    date: 2026-01-01
    core: v1.0.0
applications:
  demo.app:
    repo: r-app
    title: Demo App
    distribution: d.yaml
    releases:
      1.0.0:
        status: released
        framework: r2
        module: v1.0.0
"""


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def world(tmp_path):
    (tmp_path / "platform.yaml").write_text(YAML, encoding="utf-8")
    parent = tmp_path / "parent"
    for repo, tag, files in (("r-core", "v2.0.0", {"a.txt": "a", "docs/G.pdf": "pdf"}), ("r-app", "v1.0.0", {"b.txt": "b"}), ("r-pub", "r2", {"decks/D.pptx": "x", "articles/x.md": "m"})):
        d = parent / repo
        d.mkdir(parents=True)
        git(d, "init", "-q")
        for name, text in files.items():
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text)
        git(d, "add", "-A")
        git(d, "commit", "-qm", "c")
        git(d, "tag", tag)
    return pl.load(tmp_path / "platform.yaml"), parent


def test_newest_row_of_the_real_platform_pins_every_live_repository():
    cfg = pl.load()
    newest = pl.resolve_release(cfg, "latest")
    items = pl.pinned(cfg, newest)
    live = [r for r in cfg["mirror"] if r != next(iter(cfg["mirror"])) and r not in {s["repo"] for s in cfg["repos"].values() if "until" in s}]
    assert set(live) <= {p["repo"] for p in items}                           # (a repository with until: that a row still pins, such as Risk, is pinned too)
    assert len(items) == len({p["repo"] for p in items}) >= 16
    row = cfg["releases"][newest]
    for p in items:
        if p["kind"] == "application":                                       # the application's own pins equal the row's, never a second version
            rel = next(r for r in cfg["applications"][p["app"]]["releases"].values() if r["module"] == p["ref"])
            for key, tag in rel.get("requires", {}).items():
                assert row[key] == tag, (p["repo"], key)
        assert not pl.is_commit(p["ref"]), p["repo"]


def test_a_row_that_misses_a_live_repository_fails(world):
    cfg, _ = world
    with pytest.raises(pl.PlatformError, match="r-app, r-pub"):
        pl.pinned(cfg, "r1")


def test_everything_zip_has_every_repository_and_the_release_files(world, tmp_path):
    cfg, parent = world
    target = bundle_everything.build(cfg, "r2", parent, tmp_path / "out")
    with zipfile.ZipFile(target) as z:
        names = z.namelist()
        assert {"r-core/a.txt", "r-app/b.txt", "r-pub/decks/D.pptx", "RELEASE.yaml", "RELEASE_PAGE.md", "DOCS.md", "SHA-256SUMS", "build_all.py"} <= set(names)
        assert "r-core/docs/G.pdf" in z.read("DOCS.md").decode() and "r-pub/articles/x.md" in z.read("DOCS.md").decode()
        assert "r-app: {tag: v1.0.0, commit: " in z.read("RELEASE.yaml").decode()
        assert z.read("RELEASE_PAGE.md").decode().startswith("# Drishti Platform r2")


def test_everything_zip_refuses_a_missing_clone_and_a_too_big_zip(world, tmp_path):
    cfg, parent = world
    with pytest.raises(pl.PlatformError, match="not found"):
        bundle_everything.build(cfg, "r2", parent / "nowhere", tmp_path / "out")
    with pytest.raises(pl.PlatformError, match="cap"):
        bundle_everything.build(cfg, "r2", parent, tmp_path / "out2", cap=10)
    assert not list((tmp_path / "out2").glob("*.zip"))                        # nothing is left behind, nothing trimmed


def test_release_page_lists_every_product_and_document(world):
    cfg, parent = world
    text = page.page(cfg, "r2", page.local_docs(parent, pl.pinned(cfg, "r2")), {"drishti-everything-r2-source.zip": 536_000_000})
    assert text.startswith("# Drishti Platform r2 — released 2026-01-02")
    for repo in ("r-core", "r-app", "r-pub"):
        assert repo in text
    assert "536 MB" in text and "/r-core/blob/v2.0.0/docs/G.pdf" in text and "Demo App 1.0.0 was built on framework r2" in text
    assert text == page.page(cfg, "r2", page.local_docs(parent, pl.pinned(cfg, "r2")), {"drishti-everything-r2-source.zip": 536_000_000})   # deterministic


def test_publisher_is_a_dry_run_and_refuses_destructive_commands(world, monkeypatch, capsys):
    cfg, _ = world
    calls = []
    monkeypatch.setattr(publish_release, "gh_get", lambda path: calls.append(path))     # every GitHub read answers "not found"
    monkeypatch.setattr(publish_release.page, "remote_docs", lambda items: {})
    monkeypatch.setattr(publish_release.subprocess, "run", lambda *a, **k: pytest.fail("a dry run runs no command"))
    monkeypatch.setattr(publish_release.pl, "load", lambda: cfg)
    assert publish_release.main(["--release", "r2"]) == 0
    out = capsys.readouterr().out
    assert "dry run: nothing changed" in out and "gh release create r2" in out and "--latest" in out and "--verify-tag" in out
    assert out.index("annotated tag r2") < out.index("gh release create")            # the tags first, the index release last
    for bad in (["gh", "release", "delete", "x"], ["git", "push", "--force"], ["gh", "release", "upload", "x", "--clobber"]):
        with pytest.raises(pl.PlatformError):
            publish_release.refuse_unsafe(bad)


def test_publisher_execute_needs_the_assets_folder(world, monkeypatch):
    cfg, _ = world
    monkeypatch.setattr(publish_release, "gh_get", lambda path: None)
    monkeypatch.setattr(publish_release.page, "remote_docs", lambda items: {})
    monkeypatch.setattr(publish_release.pl, "load", lambda: cfg)
    assert publish_release.main(["--release", "r2", "--execute"]) == 2             # refused before any command runs


def test_checker_fails_a_release_that_is_not_on_github(world, monkeypatch):
    cfg, _ = world
    monkeypatch.setattr(check_release, "gh_get", lambda path: None)
    r = check_release.check(cfg, "r2", listing=False)
    assert r.fails and "no GitHub release" in r.fails[0]


def test_checker_names_what_is_missing(world, monkeypatch):
    cfg, _ = world
    rel = {"name": "Platform r2", "draft": False, "prerelease": False, "assets": [], "body": "# Drishti Platform r2\nsee https://github.com/drishti-platform/r-core/releases/tag/v2.0.0"}
    monkeypatch.setattr(check_release, "gh_get", lambda path: rel if path.endswith("/releases/tags/r2") else {"tag_name": "r2", "body": "", "name": "x"} if path.endswith("latest") else None)
    r = check_release.check(cfg, "r2", listing=False)
    text = "\n".join(r.fails)
    assert "title is 'Platform r2'" in text and "asset missing: drishti-everything-r2-source.zip" in text and "SHA256SUMS.txt" in text
    assert "section '## Download'" in text and "link does not resolve" in text and "tag r2 does not exist" in text


def test_one_compatibility_table_holds_frameworks_and_applications_and_the_profile_block(world, tmp_path):
    import make_compatibility as mc
    cfg, _ = world
    head, r2, r1 = mc.table(cfg).splitlines()[0], *[l for l in mc.table(cfg).splitlines() if l.startswith(("| r2", "| r1"))]
    assert head == "| Platform release | core | old | Demo App | Pubs | Status |"
    assert "| 2.0.0 (`v2.0.0`) | n/a | 1.0.0 (`v1.0.0`) | `r2` |" in r2 and "| n/a | n/a | n/a |" in r1
    prof = tmp_path / "profile.md"
    prof.write_text("hello\n" + mc.BEGIN.format("profile") + "\nx\n" + mc.END.format("profile") + "\nbye\n", encoding="utf-8")
    assert mc.profile(cfg).startswith("**Latest platform release: [r2]") and "| [Demo App](https://github.com/drishti-platform/r-app) | 1.0.0 | an app |" in mc.profile(cfg)
    new = mc.splice(prof.read_text(encoding="utf-8"), "profile", mc.profile(cfg))
    assert new.startswith("hello\n") and new.endswith("bye\n") and "Demo App" in new


def test_the_previous_release_page_gets_one_generated_superseded_line(world, monkeypatch, capsys):
    cfg, _ = world
    line = page.superseded_line(cfg, "r1")
    assert line == "Superseded by [r2](https://github.com/drishti-platform/drishti-platform/releases/tag/r2)" and page.superseded_line(cfg, "r2") is None
    once = page.with_superseded("# Old page\nbody", line)
    assert once.splitlines()[0] == line and once.endswith("# Old page\nbody") and page.with_superseded(once, line) == once
    assert page.with_superseded("Superseded by [r0](x)\n\nbody", line) == line + "\n\nbody"
    monkeypatch.setattr(publish_release, "gh_get", lambda path: {"body": "# Old page"} if path.endswith("releases/tags/r1") else None)
    monkeypatch.setattr(publish_release.page, "remote_docs", lambda items: {})
    monkeypatch.setattr(publish_release.subprocess, "run", lambda *a, **k: pytest.fail("a dry run runs no command"))
    monkeypatch.setattr(publish_release.pl, "load", lambda: cfg)
    steps = publish_release.plan(cfg, "r2", None)
    edit = next(s for s in steps if "previous index release r1" in s["what"])
    assert edit["write"] and edit["argv"][:4] == ["gh", "release", "edit", "r1"] and "--title" not in edit["argv"] and edit["body"].startswith(line)


def test_release_page_documents_are_one_row_each(world):
    cfg, parent = world
    text = page.page(cfg, "r2", page.local_docs(parent, pl.pinned(cfg, "r2")))
    assert "| Document | Product | Link (at the tag) |" in text
    assert "| Start here (Linux) | platform | [START_HERE_LINUX.pdf]" in text
    assert "| G | Core | [docs/G.pdf](https://github.com/drishti-platform/r-core/blob/v2.0.0/docs/G.pdf) |" in text
    assert "| D | Pubs | [decks/D.pptx]" in text and page.doc_title("docs/Deployment_And-QA.pdf") == "Deployment And QA"
