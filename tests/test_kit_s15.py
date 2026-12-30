# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The release kit's must-haves before the first rehearsal: a publication that goes on after the index was tagged (K1), a draft GitHub lists late (K2).
Local git repositories and a fake GitHub only: nothing leaves the machine."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import publish_release as pr  # noqa: E402
from release import plan  # noqa: E402
from test_kit_harden_s14 import FakeGitHub, kit, publish  # noqa: E402,F401  (the fake GitHub and its fixture)
from test_release_one_place import world  # noqa: E402,F401  (the fake platform.yaml the fake GitHub's fixture reads)
from test_release_tools import G, NOTES, POM, YAML, make_repo, sh  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture
def repos(tmp_path):
    """A product and the index, each a clone with a bare origin (release/plan.py reads them)."""
    one, s1 = make_repo(tmp_path, "product-one", {"java/pom.xml": POM, "CHANGELOG.md": NOTES})
    ix, s2 = make_repo(tmp_path, "drishti-platform", {"platform.yaml": YAML})
    return tmp_path / "src", f"product-one product-one main {s1}\ndrishti-platform drishti-platform main {s2}\n", one, s1, ix, s2


def index_commit(ix: Path, s2: str, subject: str) -> str:
    """What the release script makes on the listed index commit: the regenerated tables, its subject, the index tag; then main and the tag pushed."""
    (ix / "COMPATIBILITY.md").write_text("regenerated\n")
    sh(*G, "-C", str(ix), "add", "-A")
    sh(*G, "-C", str(ix), "commit", "-q", "-m", subject)
    sh(*G, "-C", str(ix), "tag", "-a", "r1", "-m", "r1")
    sh("git", "-C", str(ix), "push", "-q", "origin", "main", "r1")
    own = sh("git", "-C", str(ix), "rev-parse", "HEAD")
    assert sh("git", "-C", str(ix), "rev-parse", "HEAD^1") == s2
    return own


def test_k1_the_plan_goes_on_when_the_index_tag_sits_on_the_releases_own_index_commit(repos):
    src, lst, one, s1, ix, s2 = repos
    own = index_commit(ix, s2, plan.INDEX_SUBJECT.format(release="r1"))
    rows, problems = plan.plan(src, lst, "r1")
    assert problems == [], problems
    row = next(r for r in rows if r.dir == "drishti-platform")
    assert row.already_tagged and own[:10] in row.tag and "goes on" in row.tag and "index commit" in row.head and row.main == "ff"


def test_k1_an_index_tag_on_any_other_commit_still_stops(repos):
    src, lst, one, s1, ix, s2 = repos
    index_commit(ix, s2, "Index: something else")
    _, problems = plan.plan(src, lst, "r1")
    assert any("ELSEWHERE" in p or "never moved" in p for p in problems), problems


def test_k1_the_release_script_and_the_plan_name_the_same_index_commit():
    text = (ROOT / "drill" / "release-i12.sh").read_text(encoding="utf-8")
    subject = re.search(r'IX_SUBJECT="([^"]+)"', text).group(1)
    assert subject.replace("$IX_TAG", "{release}") == plan.INDEX_SUBJECT
    assert '-m "$IX_SUBJECT"' in text and "IX_DONE" in text.split("# ---------------------------------------------------------------- 2.")[1]
    step3 = text.split("# ---------------------------------------------------------------- 3.")[1].split("# ---------------------------------------------------------------- 4.")[0]
    assert 'diff --quiet "$IX_DONE"' in step3                       # going on never tags a second, different index commit


class LaggingGitHub(FakeGitHub):
    """GitHub whose release list shows a new draft only after a number of looks (the S14 publication)."""

    def __init__(self, hidden_looks: int):
        super().__init__()
        self.hidden_looks, self.new_ids = hidden_looks, set()

    def run(self, argv):
        before = {r["id"] for r in self.releases}
        rc = super().run(argv)
        self.new_ids |= {r["id"] for r in self.releases} - before
        return rc

    def get(self, path):
        got = super().get(path)
        if path.endswith("releases?per_page=100") and self.new_ids and self.hidden_looks > 0:
            self.hidden_looks -= 1
            return [r for r in got if r["id"] not in self.new_ids]
        return got


def test_k2_a_draft_listed_late_is_found_by_looking_again(kit):
    cfg, _, assets, work = kit
    gh = LaggingGitHub(hidden_looks=3)
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0, out
    assert len(gh.index()) == 1 and not gh.index()[0]["draft"] and "not listed yet" in out
    assert gh.sleeps[:2] == list(pr.LISTING[:2])


def test_k2_a_draft_never_listed_is_named_and_a_rerun_finds_it(kit):
    cfg, _, assets, work = kit
    gh = LaggingGitHub(hidden_looks=99)
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "does not list it after" in out and gh.sleeps[-len(pr.LISTING):] == list(pr.LISTING)
    gh.hidden_looks = 0
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0, out
    assert len(gh.index()) == 1 and sum(c[2] == "create" for c in gh.commands if c[:2] == ["gh", "release"]) == 1


# ----------------------------------------------------------------------------------------------------------- K3: sealed caches never stop a clean-up
def sealed(top: Path) -> Path:
    """A tree as an engine's code cache leaves it under tests/it/target: folders 555, files 444."""
    d = top / "tests" / "it" / "target" / "engine-code" / "x"
    d.mkdir(parents=True)
    (d / "Code.class").write_text("x")
    for p in (d / "Code.class",):
        p.chmod(0o444)
    for p in (d, d.parent, d.parent.parent):
        p.chmod(0o555)
    return top


def test_k3_every_clean_up_of_the_kit_removes_a_sealed_cache(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "drill"))
    import platform_lib as pl
    import clean
    import fresh_start
    import room
    from release import after_publish
    pl.remove_tree(sealed(tmp_path / "a"))
    fresh_start.remove_tree(sealed(tmp_path / "b"))
    bench = tmp_path / "bench"
    room.empty(sealed(bench / "room"), bench)
    assert (bench / "room").is_dir() and not any((bench / "room").iterdir())
    assert clean.remove(sealed(bench / "c"), [bench]) >= 0 and not (bench / "c").exists()
    settings = type("S", (), {"work_dir": bench})()
    sealed(bench / "after-r1-tags"), sealed(bench / "clean-room-r1")
    said = []
    after_publish.clean_up(settings, "r1", said.append)
    assert not (bench / "after-r1-tags").exists() and not (bench / "clean-room-r1").exists() and len(said) == 2
    assert not any((tmp_path / n).exists() for n in ("a", "b"))
    link = tmp_path / "link"
    link.symlink_to(sealed(tmp_path / "kept"), target_is_directory=True)
    pl.remove_tree(link)
    assert not link.exists() and (tmp_path / "kept" / "tests").is_dir()                 # a link goes, what it points at stays
    pl.remove_tree(tmp_path / "kept")


def test_k3_no_clean_up_of_the_kit_removes_a_tree_without_making_it_writable():
    for f in ("release/rehearse.py", "release/after_publish.py", "drill/room.py", "drill/clean.py", "drill/rolling.py", "drill/hooks.py"):
        assert "shutil.rmtree(" not in (ROOT / f).read_text(encoding="utf-8"), f
    fs = (ROOT / "drill" / "fresh_start.py").read_text(encoding="utf-8")
    assert fs.count("shutil.rmtree(") == 1 and "def remove_tree" in fs                   # its own copy: it runs alone in its sandbox
    text = (ROOT / "drill" / "release-i12.sh").read_text(encoding="utf-8")
    assert 'chmod -R u+w "$OUT"; rm -rf "$OUT"' in text


# ----------------------------------------------------------------------------------------------------------- K4: the organisation page and ROADMAP.md
HAND_PAGE = """<p>logo</p>

**Drishti is a platform.** Intro.

### Current release: r1 (2026-01-01)

The [r1 release page](x) has every product.

### Get started

Clone it.

### Recent releases

| Release | Core |
|---|---|
| **[r1](x)** (2026-01-01) | 1.0.0 |

The applications run on the framework of their row.

### What's next

More.
"""


def origin_with_page(tmp_path: Path, text: str = HAND_PAGE) -> Path:
    """A stand-in for the .github repository: a bare origin whose main holds profile/README.md."""
    bare, seed = tmp_path / "origin" / "dot-github.git", tmp_path / "seed"
    sh("git", "init", "-q", "--bare", "-b", "main", str(bare))
    sh("git", "clone", "-q", str(bare), str(seed))
    (seed / "profile").mkdir()
    (seed / "profile" / "README.md").write_text(text, encoding="utf-8")
    sh(*G, "-C", str(seed), "add", "-A")
    sh(*G, "-C", str(seed), "commit", "-q", "-m", "page")
    sh("git", "-C", str(seed), "push", "-q", "origin", "HEAD:main")
    return bare


def reader(bare: Path):
    """A stand-in for `gh api .../contents/profile/README.md`: the page on the origin's main."""
    import base64
    def get(path):
        if path.endswith("/contents/profile/README.md"):
            return {"content": base64.b64encode(sh("git", "-C", str(bare), "show", "main:profile/README.md").encode()).decode()}
        return None
    return get


def test_k4_the_page_writer_adopts_the_hand_page_and_keeps_everything_else(world):
    import make_compatibility as mc
    cfg, _ = world
    new = mc.write_profile(cfg, HAND_PAGE)
    assert new.count("platform:profile:begin") == 1 and new.count("platform:profile-releases:begin") == 1
    assert "### Current release: r2 (2026-01-02)" in new and "### Current release: r1" not in new
    table = new.split("### Recent releases")[1].split("platform:profile-releases:end")[0]
    assert "| **[r2](" in table and "| [r1](" in table and table.count("\n| ") == 3          # head + one row per release
    for kept in ("**Drishti is a platform.** Intro.", "### Get started\n\nClone it.", "The applications run on the framework of their row.", "### What's next\n\nMore.\n"):
        assert kept in new, kept
    assert mc.write_profile(cfg, new) == new                                                 # written once, the same after


def test_k4_the_recent_table_has_the_last_rows_one_per_release_and_a_dash_for_nothing(world):
    import make_compatibility as mc
    cfg, _ = world
    rows = dict(cfg["releases"])
    cfg["releases"] = {**{f"r{n}": {"status": "released", "date": f"2026-02-{n:02d}", "core": f"v2.{n}.0"} for n in range(12, 2, -1)}, **rows}
    assert "Demo App" not in mc.recent(cfg)                                                  # no shown row pins it: no column
    cfg["releases"]["r12"]["app"] = "v1.1.0"
    table = mc.recent(cfg)
    names = re.findall(r"^\| \**\[(r\d+)\]", table, re.M)
    assert names == [f"r{n}" for n in range(12, 4, -1)] and len(names) == mc.RECENT
    assert "| Release | Core | Demo App |" in table and "| 2.12.0 | 1.1.0 |" in table and "| 2.11.0 | — |" in table


def test_k4_publish_profile_dry_run_then_commit_push_and_a_rerun_that_does_nothing(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    bare, said = origin_with_page(tmp_path), []
    before = sh("git", "-C", str(bare), "rev-parse", "main")
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), get=reader(bare), say=said.append) == 0
    assert sh("git", "-C", str(bare), "rev-parse", "main") == before and "dry run" in said[-1]
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=lambda s: None, say=said.append) == 0
    log = sh("git", "-C", str(bare), "log", "-1", "--format=%an <%ae>|%s", "main")
    assert log == "ajsinha <ajsinha@gmail.com>|Organisation page: r2 is the current release"
    assert pp.live_profile_release(reader(bare)) == "r2" and "the live page names r2" in said[-1]
    after = sh("git", "-C", str(bare), "rev-parse", "main")
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=lambda s: None, say=said.append) == 0
    assert sh("git", "-C", str(bare), "rev-parse", "main") == after                          # nothing new to say: no commit


def test_k4_a_push_that_fails_is_retried_and_a_rerun_goes_on_with_the_same_commit(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    bare = origin_with_page(tmp_path)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    waits, said = [], []
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=waits.append, say=said.append) == 1
    assert waits == list(pp.DELAYS) and "FAILED" in said[-1]
    mine = sh("git", "-C", str(tmp_path / "w" / "dot-github"), "rev-parse", "HEAD")
    hook.unlink()
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=reader(bare), sleep=lambda s: None, say=said.append) == 0
    assert sh("git", "-C", str(bare), "rev-parse", "main") == mine                           # the commit of the first run, not a second one


def test_k4_a_live_page_that_names_another_release_fails_the_step(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    bare, waits, said = origin_with_page(tmp_path), [], []
    stale = lambda path: None                                                                # GitHub's copy cannot be read, or names nothing
    assert pp.publish(cfg, "r2", tmp_path / "w", url=str(bare), execute=True, get=stale, sleep=waits.append, say=said.append) == 1
    assert "names no release as the current release, not r2" in said[-1] and waits == list(pp.DELAYS)


def test_k4_the_real_repository_is_never_used_by_a_test_and_only_the_newest_row_is_published(world, tmp_path):
    import publish_profile as pp
    cfg, _ = world
    with pytest.raises(pp.pl.PlatformError, match="never used by a test"):
        pp.publish(cfg, "r2", tmp_path / "w")
    with pytest.raises(pp.pl.PlatformError, match="newest released row"):
        pp.publish(cfg, "r1", tmp_path / "w", url=str(tmp_path / "x"))


def test_k4_check_release_fails_while_the_live_page_or_the_roadmap_names_another_release(world, monkeypatch):
    import base64
    import check_release
    cfg, _ = world
    pages = {"profile": "### Current release: r1 (x)\n", "roadmap": "**Current release: [r2](u)** (d).\n"}
    def get(path):
        if path.endswith("/releases/tags/r2"):
            return {"name": "Drishti Platform r2", "body": "", "assets": []}
        if path.endswith("/releases/latest"):
            return {"tag_name": "r2"}
        key = "profile" if ".github/contents" in path else "roadmap" if "ROADMAP.md" in path else None
        return {"content": base64.b64encode(pages[key].encode()).decode()} if key else None
    monkeypatch.setattr(check_release, "gh_get", get)
    fails = "\n".join(check_release.check(cfg, "r2", listing=False).fails)
    assert "organisation page (.github profile/README.md) names r1" in fails and "ROADMAP.md" not in fails
    pages["profile"], pages["roadmap"] = "### Current release: r2 (x)\n", "**Current release: [r1](u)**\n"
    fails = "\n".join(check_release.check(cfg, "r2", listing=False).fails)
    assert "ROADMAP.md on main names r1" in fails and "organisation page" not in fails


def test_k4_the_publication_writes_the_organisation_page_before_its_check(kit):
    cfg, gh, assets, work = kit
    steps = pr.plan(cfg, "r2", assets, None)
    kinds = [s["kind"] for s in steps if s["kind"]]
    assert kinds.index("profile") == kinds.index("check") - 1
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 0 and gh.profiles == ["r2"] and "organisation page: the live page names r2" in out
    gh.profile_fails = True
    rc, out = publish(cfg, gh, assets, work)
    assert rc == 1 and "organisation page: FAILED" in out


def index_copy(tmp_path: Path) -> Path:
    """An index with its generated pages, from the fake platform.yaml."""
    from test_release_one_place import YAML as ONE_YAML
    import make_compatibility as mc
    ix = tmp_path / "root" / "drishti-platform"
    ix.mkdir(parents=True)
    for f in ("platform_lib.py", "make_compatibility.py"):
        (ix / f).write_text((ROOT / f).read_text(encoding="utf-8"), encoding="utf-8")
    (ix / "platform.yaml").write_text(ONE_YAML.replace("  r2:\n    status: released", "  r3:\n    status: pending\n    core: v3.0.0\n  r2:\n    status: released"), encoding="utf-8")
    block = lambda k: mc.BEGIN.format(k) + "\nx\n" + mc.END.format(k) + "\n"
    (ix / "COMPATIBILITY.md").write_text(block("table") + block("applications"), encoding="utf-8")
    (ix / "README.md").write_text(block("current"), encoding="utf-8")
    (ix / "ROADMAP.md").write_text("# Roadmap\n\n" + block("roadmap"), encoding="utf-8")
    sh(sys.executable, str(ix / "make_compatibility.py"), cwd=ix)
    return ix


def test_k4_gate0_names_a_stale_index_page_and_renders_the_organisation_page_for_the_release(tmp_path):
    import types
    sys.path.insert(0, str(ROOT / "drill"))
    import gate0
    ix = index_copy(tmp_path)
    c = types.SimpleNamespace(root=ix.parent, release="r3")
    assert all(ok for _, ok, _ in gate0.release_pages(c)), gate0.release_pages(c)
    assert "Current release: [r2]" in (ix / "ROADMAP.md").read_text()
    (ix / "ROADMAP.md").write_text((ix / "ROADMAP.md").read_text().replace("[r2]", "[r1]"))
    rows = dict((n, ok) for n, ok, _ in gate0.release_pages(c))
    assert rows == {"index pages current": False, "organisation page": True}
    rows = {n: (ok, why) for n, ok, why in gate0.release_pages(types.SimpleNamespace(root=ix.parent, release="r9"))}
    assert not rows["organisation page"][0] and "no release row r9" in rows["organisation page"][1]
